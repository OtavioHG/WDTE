"""Benchmark: throughput, clustering quality, dedup and ranking on synthetic data.

Why this file was rewritten
---------------------------
The previous generator built every document from one sentence template
("I would pay for a tool to automate {topic} every week; scenario {i}"). The shared
boilerplate dominated the hashed term vector, so **all 45 cross-family pairs scored
0.585-0.640 cosine against a merge threshold of 0.42** - every distinct problem
collapsed into one cluster. The benchmark was measuring the template, not the engine.

The generator below gives each synthetic family its own vocabulary and several
phrasings, and injects exact duplicates and noise. It also *reports* the similarity
window (max cross-family vs min within-family) so the fixture cannot silently become
invalid again.

Run:
    python scripts/benchmark.py --documents 1000 5000 10000 50000
"""
import argparse
import json
import os
import platform
import random
import resource
import shutil
import statistics
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from wdte.collect import ingest
from wdte.db import connection, init, now
from wdte.intelligence import VECTOR, _vector, analyze
from wdte.nlp import cosine
from wdte.service import query_page

# Each family has its own nouns and its own pain clauses. No vocabulary is shared
# between families, so a merge is a genuine clustering decision rather than a
# template artifact.
FAMILIES = [
    ("contas a pagar",
     ["fatura", "nota fiscal", "duplicata", "fornecedor", "boleto", "vencimento", "conciliação", "pagamento"],
     ["a fatura do fornecedor é conferida contra o boleto e a nota fiscal",
      "a duplicata aparece quando o pagamento vence no mesmo dia da conciliação"]),
    ("backup",
     ["backup", "restauração", "snapshot", "arquivo morto", "integridade", "recuperação", "cópia", "fita"],
     ["testamos a restauração da cópia e conferimos a integridade do snapshot",
      "o arquivo morto em fita nunca teve recuperação ensaiada"]),
    ("vídeo",
     ["vídeo", "legenda", "transcrição", "corte", "episódio", "timeline", "codec", "renderização"],
     ["sincronizamos a legenda com o corte de cada episódio à mão",
      "a transcrição do vídeo atrasa a renderização do episódio"]),
    ("build",
     ["build", "compilação", "artefato", "pipeline", "cache", "dependência", "binário", "toolchain"],
     ["procuramos o artefato quebrado na compilação toda madrugada",
      "o cache de dependência invalida o binário do pipeline"]),
    ("suporte",
     ["ticket", "atendimento", "acordo de nível", "fila", "agente", "escalonamento", "resposta", "plantão"],
     ["o agente reescreve a resposta do ticket e perde o escalonamento",
      "a fila de atendimento estoura o acordo de nível no plantão"]),
    ("banco de dados",
     ["migração", "schema", "coluna", "índice", "tabela", "rollback", "constraint", "lock"],
     ["a migração altera a coluna da tabela sem rollback do índice",
      "o lock da tabela travou a migração do schema em produção"]),
    ("agenda",
     ["reunião", "fuso horário", "disponibilidade", "calendário", "convite", "sala", "participante", "horário"],
     ["marcamos a reunião por convite e erramos o fuso horário",
      "a sala não bate com a disponibilidade do participante"]),
    ("recrutamento",
     ["candidato", "currículo", "entrevista", "vaga", "triagem", "contratação", "headcount", "feedback"],
     ["a triagem do currículo é feita por planilha antes da entrevista",
      "o feedback da entrevista some antes da contratação"]),
    ("conformidade",
     ["auditoria", "evidência", "controle", "política", "certificação", "risco", "mitigação", "amostragem"],
     ["juntamos a evidência da auditoria por amostragem manual",
      "a mitigação do risco não tem controle nem certificação"]),
    ("marketing",
     ["campanha", "anúncio", "atribuição", "custo por aquisição", "criativo", "público", "funil", "conversão"],
     ["a atribuição do anúncio não fecha com o custo por aquisição",
      "o criativo da campanha segmenta o público errado no funil"]),
    ("dados",
     ["dataset", "rótulo", "linhagem", "catálogo", "extração", "tabela", "qualidade", "estrato"],
     ["o rótulo do dataset é revisado sem checar o estrato",
      "a linhagem da extração até a tabela do catálogo se perde"]),
    ("jurídico",
     ["contrato", "cláusula", "aditivo", "parecer", "litígio", "prazo", "procuração", "assinatura"],
     ["comparamos a cláusula do contrato com o aditivo à mão",
      "o prazo do litígio vence antes do parecer da procuração"]),
]

DEMAND = [
    "Eu pagaria por uma ferramenta que resolvesse isso.",
    "I would pay for a tool that handled this for us.",
    "Não existe uma ferramenta para isso hoje.",
    "Gostaria de saber se alguém já resolveu isso de outro jeito.",
]

NOISE = [
    "Python 3.15.1 is out. Three certified security releases are available for download.",
    "The conference registration is now open and the schedule has been published.",
    "We are happy to announce that the project has reached one thousand stars.",
    "Notas da reunião de quinta: revisamos o orçamento e combinamos o próximo passo.",
    "Documentation is now available in German, Persian and Russian.",
    "Anúncio: o time de plataforma mudou o horário da daily para as dez horas.",
]


def _family_doc(family, variant, rng):
    name, nouns, pains = family
    noun = rng.choice(nouns)
    other = rng.choice([n for n in nouns if n != noun])
    pain = pains[variant % len(pains)]
    clauses = [
        f"{pain} e ninguém percebe até o fechamento",
        f"todo mundo copia {noun} para outra aba porque não confia no {other}",
        f"o {other} e o {noun} vivem fora de sincronia no mesmo mês",
        f"quando o {noun} muda, o {other} precisa ser refeito à mão",
    ]
    rng.shuffle(clauses)
    return (f"{noun.capitalize()} e {other}: controle manual",
            f"{clauses[0]}. {clauses[1]}. {DEMAND[(variant + len(name)) % len(DEMAND)]}")


def similarity_window():
    """Max cosine across families vs min cosine inside a family.

    If `separated` is false the fixture is invalid: no threshold could tell the
    families apart, and any clustering result would be meaningless.
    """
    documents = [(family, *_family_doc(family, variant, random.Random(variant)))
                 for family in FAMILIES for variant in range(4)]
    VECTOR.fit([f"{title} {body}" for _, title, body in documents])
    sample = [(name, _vector(f"{title} {body}")) for name, title, body in documents]
    cross, within = [], []
    for index, (left_name, left) in enumerate(sample):
        for right_name, right in sample[index + 1:]:
            (within if left_name == right_name else cross).append(cosine(left, right))
    return {"max_cross_family": round(max(cross), 3),
            "min_within_family": round(min(within), 3),
            "median_cross": round(statistics.median(cross), 3),
            "separated": max(cross) < min(within)}


def build(count, seed=20261210):
    """Return (records, truth) where truth maps external id -> family or None."""
    rng = random.Random(seed)
    records, truth = [], {}
    while len(records) < count:
        bucket = rng.random()
        if bucket < 0.18:  # noise: must never become an opportunity
            title, body, family = "Atualização do projeto", rng.choice(NOISE), None
        elif bucket < 0.30 and records:  # exact duplicate of an earlier document
            source = rng.choice(records)
            title, body, family = source["title"], source["body"], truth[source["id"]]
        else:
            choice = rng.choice(FAMILIES)
            title, body = _family_doc(choice, rng.randrange(0, 6), rng)
            family = choice[0]
        identifier = f"s{len(records)}"
        records.append({
            "id": identifier,
            "url": f"https://bench.invalid/{identifier}",
            "title": title,
            "body": body,
            "published_at": (datetime.now(timezone.utc)
                             - timedelta(days=rng.randrange(0, 120))).isoformat(),
        })
        truth[identifier] = family
    return records, truth


def spearman(a, b):
    def ranks(values):
        order = sorted(range(len(values)), key=lambda i: values[i])
        result = [0.0] * len(values)
        for position, index in enumerate(order):
            result[index] = position + 1
        return result
    n = len(a)
    if n < 3:
        return None
    ra, rb = ranks(a), ranks(b)
    mean = (n + 1) / 2
    numerator = sum((x - mean) * (y - mean) for x, y in zip(ra, rb))
    denominator = (sum((x - mean) ** 2 for x in ra) * sum((y - mean) ** 2 for y in rb)) ** 0.5
    return numerator / denominator if denominator else None


def run(count):
    directory = Path(tempfile.mkdtemp(prefix="wdte-bench-"))
    path = directory / "benchmark.sqlite"
    os.environ.update(WDTE_DB=str(path), WDTE_MODE="economico", WDTE_BATCH="100",
                      WDTE_AI_BASE_URL="", WDTE_AI_URL="", WDTE_AI_MODEL="",
                      NEXUS_BASE_URL="", NEXUS_MODEL="", WDTE_DISABLE_MODEL="0")

    started = time.perf_counter()
    init()
    initialization_ms = (time.perf_counter() - started) * 1000

    records, truth = build(count)
    sources = ["hackernews", "github", "stackoverflow", "rss"]
    with connection(write=True) as db:
        run_id = db.execute("""INSERT INTO collection_runs(source_id,started_at,status,channel)
                               VALUES('hackernews',?,'DONE','benchmark')""", (now(),)).lastrowid

    started = time.perf_counter()
    per_source = {}
    for index, source in enumerate(sources):
        chunk = [record for position, record in enumerate(records) if position % len(sources) == index]
        with connection(write=True) as db:
            per_source[source] = ingest(db, source, run_id, chunk, "MOCK")
    ingestion_ms = (time.perf_counter() - started) * 1000

    started = time.perf_counter()
    batches = scanned = 0
    while True:
        result = analyze()
        if not result["scanned"]:
            break
        scanned += result["scanned"]
        batches += 1
    analysis_ms = (time.perf_counter() - started) * 1000

    for _ in range(5):
        query_page("opportunities")
    ranking = []
    for _ in range(30):
        mark = time.perf_counter()
        query_page("opportunities")
        ranking.append((time.perf_counter() - mark) * 1000)
    ranking.sort()

    with connection() as db:
        documents = db.execute("SELECT count(*) FROM raw_documents").fetchone()[0]
        problems = db.execute("SELECT count(*) FROM problems").fetchone()[0]
        clusters = db.execute("SELECT count(*) FROM problem_clusters").fetchone()[0]
        opportunity_rows = db.execute("SELECT id,score FROM opportunities").fetchall()
        assignments = db.execute("""SELECT p.cluster_id, d.external_id FROM problems p
                                    JOIN raw_documents d ON d.id=p.document_id""").fetchall()

    grouped = {}
    for cluster_id, external_id in assignments:
        grouped.setdefault(cluster_id, []).append(truth.get(external_id))
    clustered = sum(len(v) for v in grouped.values())
    pure = sum(max((v.count(f) for f in set(v)), default=0) for v in grouped.values())
    single_family = sum(1 for v in grouped.values() if len({f for f in v if f}) == 1)
    recovered = len({f for v in grouped.values() for f in v if f})

    detected = {external_id for _, external_id in assignments}
    tp = sum(1 for i, f in truth.items() if f and i in detected)
    fn = sum(1 for i, f in truth.items() if f and i not in detected)
    fp = sum(1 for i, f in truth.items() if not f and i in detected)
    tn = sum(1 for i, f in truth.items() if not f and i not in detected)
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0

    sizes = [len(v) for v in grouped.values()]
    scores = [row[1] for row in opportunity_rows]
    correlation = spearman(sizes, scores) if len(sizes) == len(scores) else None

    result = {
        "documents": count,
        "families_defined": len(FAMILIES),
        "similarity_window": similarity_window(),
        "throughput": {
            "initialization_ms": round(initialization_ms, 1),
            "ingestion_ms": round(ingestion_ms, 1),
            "analysis_ms": round(analysis_ms, 1),
            "analysis_batches": batches,
            "documents_per_second": round(count / (analysis_ms / 1000), 1) if analysis_ms else None,
            "ranking_p50_ms": round(statistics.median(ranking), 3),
            "ranking_p95_ms": round(ranking[int(len(ranking) * 0.95)], 3),
            "peak_rss_mib": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1),
            "database_mib": round(path.stat().st_size / 1024 / 1024, 2),
        },
        "ingest": {"documents": documents, "inserted_per_source": per_source},
        "detection": {"precision": round(precision, 3), "recall": round(recall, 3),
                      "f1": round(2 * precision * recall / (precision + recall), 3)
                      if precision + recall else 0.0,
                      "tp": tp, "fp": fp, "fn": fn, "tn": tn},
        "dedup": {"documents": documents, "scanned": scanned, "problems": problems,
                  "suppressed_as_duplicate": documents - scanned},
        "clustering": {"clusters": clusters, "problems_clustered": clustered,
                       "purity": round(pure / clustered, 3) if clustered else None,
                       "single_family_clusters": single_family,
                       "families_recovered": recovered,
                       "largest_cluster": max(sizes) if sizes else 0},
        "ranking": {"opportunities": len(opportunity_rows),
                    "spearman_size_vs_score": round(correlation, 3) if correlation else None,
                    "max_score": max(scores) if scores else 0,
                    "median_score": statistics.median(scores) if scores else 0},
        "environment": {"python": platform.python_version(), "logical_cpu": os.cpu_count()},
    }
    shutil.rmtree(directory, ignore_errors=True)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--documents", type=int, nargs="+", default=[1000])
    parser.add_argument("--output", help="arquivo JSON de saída")
    args = parser.parse_args()

    results = []
    for count in args.documents:
        started = time.perf_counter()
        result = run(count)
        result["wall_seconds"] = round(time.perf_counter() - started, 1)
        results.append(result)
        print(json.dumps(result, ensure_ascii=False, indent=2), flush=True)
    if args.output:
        Path(args.output).write_text(json.dumps(results, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
