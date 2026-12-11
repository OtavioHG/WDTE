import json
import math
import re
from datetime import datetime, timedelta, timezone

from .collect import clean, evidence_url, ready, unavailable_status
from .db import SETTINGS, audit, connection, dump, now
from .intelligence import WEIGHTS, get_profile, rebuild
from .scoring import REVIEWABLE
from .network import feed_url
from .storage import LockBusy, lock

ORIGINS = {"LIVE", "IMPORT", "MOCK"}
JSON_FIELDS = {"detail", "settings", "config"}
LISTS = {
    "problems": ("problems p JOIN raw_documents d ON d.id=p.document_id", "p.*,d.title,d.url,d.origin,d.language,d.source_id",
                 "p.document_id DESC", ("p.excerpt", "d.title"), "d.origin"),
    "trends": ("trends t JOIN opportunities o ON o.id=t.opportunity_id JOIN problem_clusters c ON c.id=o.id",
               "t.*,o.title,c.origin", "(t.current_count-t.previous_count) DESC,o.id DESC", ("o.title",), "c.origin"),
    "runs": ("collection_runs r JOIN sources s ON s.id=r.source_id", "r.*,s.label", "r.id DESC",
             ("s.label", "r.status", "r.message"), None),
    "logs": ("audit_logs", "*", "id DESC", ("level", "event", "detail"), None),
    "reports": ("reports", "id,period,created_at", "id DESC", ("period",), None),
    "competitors": ("competitors k JOIN opportunities o ON o.id=k.opportunity_id JOIN problem_clusters c ON c.id=o.id",
                    "k.*,o.title,c.origin", "k.id DESC", ("k.name", "k.notes", "o.title"), "c.origin"),
}


def serial(row):
    return {name: json.loads(value) if name in JSON_FIELDS and isinstance(value, str) else value
            for name, value in dict(row).items()}


def query_page(kind, *, q="", page=1, size=20, origin="", minimum=0, favorite=False, selected=False,
               days=None, provisional=None):
    if origin and origin not in ORIGINS | {"REAL"}:
        raise ValueError("Origem inválida.")
    if not 1 <= page <= 100000 or not 1 <= size <= 100 or not 0 <= minimum <= 100 or len(q) > 180:
        raise ValueError("Filtros ou paginação inválidos.")
    if kind == "opportunities":
        table, fields, order = ("opportunities o JOIN problem_clusters c ON c.id=o.id LEFT JOIN favorites f ON f.opportunity_id=o.id",
                                "o.*,c.origin,(f.opportunity_id IS NOT NULL) AS favorite", "o.score DESC,o.id DESC")
        search, origin_field = ("o.title", "o.detail"), "c.origin"
    else:
        table, fields, order, search, origin_field = LISTS[kind]
    where, values = [], []
    if q.strip():
        where.append("(" + " OR ".join(f"instr(lower({field}),lower(?))>0" for field in search) + ")")
        values.extend([q.strip()] * len(search))
    if origin == "REAL" and origin_field:
        where.append(f"{origin_field} IN ('LIVE','IMPORT')")
    elif origin and origin_field:
        where.append(f"{origin_field}=?")
        values.append(origin)
    if kind == "opportunities":
        where.append("o.score>=?")
        values.append(minimum)
        if favorite:
            where.append("f.opportunity_id IS NOT NULL")
        if selected:
            where.append("o.selected=1")
        if provisional is True:
            where.append("o.provisional=1")
        elif provisional is False:
            where.append("o.provisional=0")
        if days:
            where.append("""EXISTS(SELECT 1 FROM evidence e JOIN raw_documents d ON d.id=e.document_id
                         WHERE e.opportunity_id=o.id AND d.collected_at>=?)""")
            values.append((datetime.now(timezone.utc) - timedelta(days=days)).isoformat())
    predicate = " WHERE " + " AND ".join(where) if where else ""
    with connection() as db:
        count = db.execute(f"SELECT count(*) FROM {table}{predicate}", values).fetchone()[0]
        rows = db.execute(f"SELECT {fields} FROM {table}{predicate} ORDER BY {order} LIMIT ? OFFSET ?",
                          (*values, size, (page - 1) * size))
        return {"items": [serial(row) for row in rows], "total": count, "page": page, "size": size}


def opportunity(key, evidence_page=1):
    if not 1 <= evidence_page <= 100000:
        raise ValueError("Página de evidências inválida.")
    with connection() as db:
        row = db.execute("""SELECT o.*,c.origin,(f.opportunity_id IS NOT NULL) AS favorite FROM opportunities o
                            JOIN problem_clusters c ON c.id=o.id LEFT JOIN favorites f ON f.opportunity_id=o.id
                            WHERE o.id=?""", (key,)).fetchone()
        if not row:
            raise LookupError("Oportunidade inexistente.")
        result = serial(row)
        result["evidence"] = [dict(r) for r in db.execute("""SELECT d.id,d.source_id,d.url,d.origin,d.title,d.published_at,
                           d.collected_at,d.language,p.excerpt,p.kind,p.detector,p.detector_model FROM evidence e
                           JOIN raw_documents d ON d.id=e.document_id JOIN problems p ON p.document_id=d.id
                           WHERE e.opportunity_id=? ORDER BY d.id LIMIT 50 OFFSET ?""", (key, (evidence_page - 1) * 50))]
        result["competitors"] = [serial(r) for r in db.execute(
            "SELECT * FROM competitors WHERE opportunity_id=? ORDER BY id DESC LIMIT 100", (key,))]
        return result


def set_flag(key, field, value):
    if not isinstance(value, bool):
        raise ValueError("value deve ser booleano.")
    with connection(write=True) as db:
        if not db.execute("SELECT 1 FROM opportunities WHERE id=?", (key,)).fetchone():
            raise LookupError("Oportunidade inexistente.")
        if field == "favorite":
            if value:
                db.execute("INSERT OR IGNORE INTO favorites VALUES(?,?)", (key, now()))
            else:
                db.execute("DELETE FROM favorites WHERE opportunity_id=?", (key,))
        elif field == "selected":
            db.execute("UPDATE opportunities SET selected=? WHERE id=?", (value, key))
        else:
            raise ValueError("Campo desconhecido.")
        audit(db, "info", "opportunity_flag", key=key, field=field, value=value)
    return {"id": key, field: value}


def text_value(data, key, maximum, required=False):
    value = data.get(key, "")
    if not isinstance(value, str) or len(value) > maximum or (required and not clean(value, maximum)):
        raise ValueError(f"Campo inválido: {key}.")
    return clean(value, maximum)


def competitor(key, data):
    """Register a competitor. Price and features are only ever what the operator
    observed at `url`; nothing is inferred or estimated."""
    name = text_value(data, "name", 120, True)
    url = evidence_url(data.get("url"))
    price = text_value(data, "price", 180)
    notes = text_value(data, "notes", 2000, True)
    features = text_value(data, "features", 1200)
    observed = text_value(data, "observed_at", 40) or now()
    with connection(write=True) as db:
        if not db.execute("SELECT 1 FROM opportunities WHERE id=?", (key,)).fetchone():
            raise LookupError("Oportunidade inexistente.")
        db.execute("""INSERT INTO competitors(opportunity_id,name,url,price,notes,created_at,
                      features,observed_at,source) VALUES(?,?,?,?,?,?,?,?,'manual')
                      ON CONFLICT(opportunity_id,name,url) DO UPDATE SET price=excluded.price,
                      notes=excluded.notes,features=excluded.features,
                      observed_at=excluded.observed_at,created_at=excluded.created_at""",
                   (key, name, url, price, notes, now(), features, observed))
        rebuild(db, key, get_profile(db))
        audit(db, "info", "competitor_saved", opportunity=key)
    return opportunity(key)


def assess(key, data):
    criterion = data.get("criterion")
    if criterion not in REVIEWABLE:
        raise ValueError("Critério de revisão inválido. Use: " + ", ".join(REVIEWABLE))
    points = bounded_int(data.get("points"), 0, WEIGHTS[criterion], "points")
    reason = text_value(data, "reason", 500, True)
    url = evidence_url(data.get("url"))
    with connection(write=True) as db:
        if not db.execute("SELECT 1 FROM opportunities WHERE id=?", (key,)).fetchone():
            raise LookupError("Oportunidade inexistente.")
        db.execute("""INSERT INTO assessments VALUES(?,?,?,?,?,?) ON CONFLICT(opportunity_id,criterion)
                      DO UPDATE SET points=excluded.points,reason=excluded.reason,
                      url=excluded.url,reviewed_at=excluded.reviewed_at""",
                   (key, criterion, points, reason, url, now()))
        rebuild(db, key, get_profile(db))
        audit(db, "info", "assessment_saved", opportunity=key, criterion=criterion, points=points)
    return opportunity(key)


def string_list(data, field):
    values = data.get(field, [])
    if not isinstance(values, list) or len(values) > 50:
        raise ValueError(f"Lista inválida: {field}.")
    return sorted({text_value({field: value}, field, 80, True) for value in values})


def bounded_int(value, low, high, field):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{field} deve ser um inteiro entre {low} e {high}.")
    return value


def profile(data=None):
    if data is None:
        with connection() as db:
            return get_profile(db)
    budget = data.get("budget")
    if type(budget) not in (int, float) or not 0 <= budget <= 10_000_000 or not math.isfinite(budget):
        raise ValueError("Orçamento inválido.")
    hours = bounded_int(data.get("hours"), 0, 168, "Horas por semana")
    experience = data.get("experience")
    difficulty = data.get("difficulty")
    if experience not in ("iniciante", "intermediário", "avançado") or difficulty not in ("baixa", "média", "alta"):
        raise ValueError("Experiência ou dificuldade inválida.")
    fields = {"budget": budget, "hours": hours, "experience": experience, "difficulty": difficulty,
              "interests": string_list(data, "interests"), "technologies": string_list(data, "technologies")}
    skills = string_list(data, "skills")
    with connection(write=True) as db:
        previous = get_profile(db)
        for field in ("learning", "preferences"):
            fields[field] = string_list(data, field) if field in data else previous[field]
        for field in ("computing_resources", "financial_goals"):
            fields[field] = text_value(data, field, 500) if field in data else previous[field]
        db.execute("UPDATE user_profiles SET settings=? WHERE id=1", (dump(fields),))
        db.execute("DELETE FROM skills")
        db.executemany("INSERT INTO skills VALUES(?)", [(item,) for item in skills])
        fields["skills"] = skills
        for row in db.execute("SELECT id FROM problem_clusters"):
            rebuild(db, row["id"], fields)
        audit(db, "info", "profile_updated", skills=len(skills))
    return fields


def settings(data=None):
    from .telegram import configured as telegram_configured

    with connection(write=data is not None) as db:
        row = db.execute("SELECT * FROM jobs WHERE name='worker'").fetchone()
        configured = {**SETTINGS, **json.loads(row["settings"])}
        configured.setdefault("score_weights", WEIGHTS)
        if data is not None:
            for field, low, high in (("interval_minutes", 5, 10080), ("min_score", 0, 100),
                                     ("daily_hour", 0, 23), ("weekly_day", 0, 6)):
                configured[field] = bounded_int(data.get(field, configured[field]), low, high, field)
            for field in ("telegram_enabled", "worker_paused"):
                value = data.get(field, configured[field])
                if type(value) is not bool:
                    raise ValueError(f"{field} deve ser booleano.")
                configured[field] = value
            weights = data.get("score_weights", configured["score_weights"])
            if (not isinstance(weights, dict) or weights.keys() != WEIGHTS.keys()
                    or any(type(value) is not int or not 0 <= value <= 100 for value in weights.values())
                    or sum(weights.values()) != 100):
                raise ValueError("Informe todos os pesos como inteiros entre 0 e 100 somando 100.")
            rebuild_scores = weights != configured["score_weights"]
            configured["score_weights"] = weights
            db.execute("UPDATE jobs SET settings=? WHERE name='worker'", (dump(configured),))
            if rebuild_scores:
                operator = get_profile(db)
                for group in db.execute("SELECT id FROM problem_clusters"):
                    rebuild(db, group["id"], operator)
            audit(db, "info", "settings_updated")
        heartbeat = row["heartbeat"]
        active = False
        if heartbeat and datetime.now(timezone.utc) - datetime.fromisoformat(heartbeat) < timedelta(seconds=75):
            try:
                with lock(tag="worker"):
                    pass
            except LockBusy:
                active = True
        next_run = datetime.now(timezone.utc)
        if row["last_run"]:
            next_run = datetime.fromisoformat(row["last_run"]) + timedelta(minutes=configured["interval_minutes"])
        return {**configured, "last_run": row["last_run"], "worker_status": row["status"],
                "worker_active": active, "worker_heartbeat": heartbeat,
                "telegram_configured": telegram_configured(),
                "next_run": next_run.isoformat() if active and not configured["worker_paused"] else None}


def sources():
    with connection() as db:
        rows = [dict(row) for row in db.execute("""SELECT s.id,s.label,s.status,s.kind,s.config,s.checkpoint,s.checked_at,s.message,
                (SELECT r.finished_at FROM collection_runs r WHERE r.source_id=s.id AND r.status='LIVE'
                 ORDER BY r.id DESC LIMIT 1) AS last_success
                FROM sources s ORDER BY s.label""")]
    for row in rows:
        row["config"] = json.loads(row["config"])
        resume = json.loads(row.pop("checkpoint")).get("not_before")
        row["retry_at"] = resume
        row["configured"] = ready(row["kind"], row["config"])
        if not row["configured"]:
            row["status"] = unavailable_status(row["kind"], row["config"])
        elif resume and resume > datetime.now(timezone.utc).timestamp():
            row["status"] = "RATE_LIMITED"
        elif row["status"] == "LIVE":
            row["status"] = "OPERATIONAL"
        elif row["status"] == "NOT_CONFIGURED":
            row["status"] = "DEGRADED"
            row["message"] = "Configuração pronta. Aguardando primeira coleta comprovada."
    return rows


def configure_source(key, data):
    if not re.fullmatch(r"[a-z-]{2,45}", key):
        raise ValueError("Fonte inválida.")
    with lock(exclusive=True, tag=f"source-{key}"), connection(write=True) as db:
        row = db.execute("SELECT kind,checkpoint FROM sources WHERE id=?", (key,)).fetchone()
        if not row:
            raise LookupError("Fonte inexistente.")
        db.execute("""UPDATE collection_runs SET status='DEGRADED',finished_at=?,message='Execução interrompida'
                      WHERE source_id=? AND status='RUNNING'""", (now(), key))
        if row["kind"] in {"feed", "manual"} and key != "import":
            url = data.get("url", "")
            if not isinstance(url, str):
                raise ValueError("URL deve ser texto.")
            if url:
                feed_url(url)
            config = {"url": url} if url else {}
            kind = "feed" if url or key in {"rss", "custom", "forums"} else "manual"
        elif row["kind"] == "stackoverflow":
            query = text_value(data, "query", 160)
            config = {"query": query} if query else {}
            kind = row["kind"]
        elif row["kind"] == "trustpilot":
            unit = text_value(data, "business_unit_id", 40)
            config = {"business_unit_id": unit} if unit else {}
            kind = row["kind"]
        elif row["kind"] == "github":
            query = text_value(data, "query", 200)
            labels = [l for l in string_list(data, "labels") if len(l) <= 50][:6]
            raw_reactions = data.get("min_reactions", 0) or 0
            reactions = bounded_int(int(raw_reactions), 0, 10000, "min_reactions")
            repos = [r for r in string_list(data, "repos") if "/" in r][:8]
            config = {}
            if query:
                config["query"] = query
            if labels:
                config["labels"] = labels
            if reactions:
                config["min_reactions"] = reactions
            if repos:
                config["repos"] = repos
            kind = row["kind"]
        else:
            raise ValueError("Configure este conector pelas variáveis do ambiente.")
        resume = json.loads(row["checkpoint"]).get("not_before")
        checkpoint = {"not_before": resume} if resume and resume > datetime.now(timezone.utc).timestamp() else {}
        db.execute("""UPDATE sources SET config=?,checkpoint=?,kind=?,status='NOT_CONFIGURED',
                      checked_at=NULL,message='' WHERE id=?""", (dump(config), dump(checkpoint), kind, key))
        audit(db, "info", "source_configured", source=key)
    return {"id": key, "config": config}


def overview():
    connectors = {}
    for source in sources():
        status = source["status"]
        connectors[status] = connectors.get(status, 0) + 1
    with connection() as db:
        counts = {row["origin"]: dict(row) for row in db.execute("""SELECT origin,count(*) AS documents,
                  sum(EXISTS(SELECT 1 FROM problems p WHERE p.document_id=d.id)) AS problems
                  FROM raw_documents d GROUP BY origin""")}
        buckets = [dict(row) for row in db.execute("""SELECT c.origin,o.priority,count(*) AS total
                   FROM opportunities o JOIN problem_clusters c ON c.id=o.id GROUP BY c.origin,o.priority""")]
        pending = db.execute("""SELECT count(*) FROM raw_documents d LEFT JOIN analysis_state a ON a.document_id=d.id
                                WHERE a.document_id IS NULL""").fetchone()[0]
        return {"origins": counts, "buckets": buckets, "connectors": connectors, "pending": pending,
                "updated_at": now()}


def report(period="weekly"):
    if period not in ("daily", "weekly"):
        raise ValueError("Use daily ou weekly.")
    days = 1 if period == "daily" else 7
    body = [f"# WDTE — Relatório {'diário' if period == 'daily' else 'semanal'}", f"Gerado em UTC: {now()}",
            "O período considera o momento em que a evidência entrou no banco.", ""]
    for origin in ("LIVE", "IMPORT", "MOCK"):
        body.extend([f"## {origin}", ""])
        matches = query_page("opportunities", size=20, days=days, origin=origin)["items"]
        if not matches:
            body.append("Sem oportunidades na seleção do período.")
        for row in matches:
            body.append(f"- {row['title']} · score {row['score']}/100 · confiança {row['confidence']}% · #{row['id']}")
        body.append("")
    content = "\n".join(body)
    with connection(write=True) as db:
        key = db.execute("INSERT INTO reports(period,created_at,body) VALUES(?,?,?)",
                         (period, now(), content)).lastrowid
    return {"id": key, "period": period, "body": content}


def get_report(key):
    with connection() as db:
        row = db.execute("SELECT * FROM reports WHERE id=?", (key,)).fetchone()
        if not row:
            raise LookupError("Relatório inexistente.")
        return dict(row)


def export_plan(key):
    row = opportunity(key)
    d = row["detail"]
    lines = [f"# {row['title']}", "", f"Origem: {row['origin']} · Score: {row['score']}/100 · "
             f"Confiança: {row['confidence']}%", "", "## Problema observado", d["problem"], "",
             "## Público-alvo", d["audience"], "", "## Hipótese de solução", d["solution"], d["differentials"],
             d["business_model"], "", "## Implementação", f"Tecnologias: {', '.join(d['technologies'])}",
             f"Dificuldade {d['difficulty']} · {d['effort_hours']} h (hipótese)", ""]
    for title, items in (("Plano de MVP", d["mvp"]), ("Validação", d["validation"]), ("Riscos", d["risks"]),
                         ("Alternativas registradas", [f"{e['name']} · {e['url']}" for e in row["competitors"]]),
                         ("Evidências (até 50)", [f"{e['title']} · {e['url']}" for e in row["evidence"]])):
        lines.extend([f"## {title}", *[f"- {line}" for line in items], ""])
    lines.extend(["## Composição do score", *[
        f"- {criterion}: {value['points']}/{value['max']} · {value['reason']}"
        + (f" · {value['url']}" if value.get("url") else "")
        for criterion, value in d["score_breakdown"].items()
    ], ""])
    return "\n".join(lines)
