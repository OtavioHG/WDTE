"""Train and calibrate the WDTE detector from the labelled corpus.

Usage:
    python scripts/train_model.py            # calibrate, write wdte/model.json, report
    python scripts/train_model.py --dry-run  # report only

Methodology
-----------
Fit on the `dev` split. Select blending weight and the two decision thresholds on
`dev` only. Report final metrics on the untouched `eval` split, per source group,
so the trade-off is visible instead of hidden behind a single number.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from wdte import classifier, training  # noqa: E402

CORPUS = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "corpus.jsonl"


def load():
    rows = [json.loads(line) for line in CORPUS.open(encoding="utf-8")]
    for row in rows:
        row["text"] = f"{row['title']}\n{row['body']}"
    return rows


def metrics(pairs):
    tp = sum(1 for gold, pred in pairs if gold == "problem" and pred == "problem")
    fp = sum(1 for gold, pred in pairs if gold == "other" and pred == "problem")
    fn = sum(1 for gold, pred in pairs if gold == "problem" and pred == "other")
    tn = sum(1 for gold, pred in pairs if gold == "other" and pred == "other")
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"tp": tp, "fp": fp, "fn": fn, "tn": tn,
            "precision": round(precision, 3), "recall": round(recall, 3), "f1": round(f1, 3)}


def build(payload, config):
    """Assemble a classifier over an in-memory payload (no disk model)."""
    clf = classifier.HybridClassifier.__new__(classifier.HybridClassifier)
    clf.lexicon = classifier.LexiconAnalyzer()
    clf.config = dict(config)
    clf.meta = {}
    clf.model = _nb(payload)
    return clf


def _nb(payload):
    from collections import Counter

    from wdte.nlp import NaiveBayes
    nb = NaiveBayes()
    nb.counts = {label: Counter(block) for label, block in payload["counts"].items()}
    nb.docs = payload["docs"]
    nb.prior = Counter(payload["prior"])
    nb.vocab = set(payload["vocab"])
    return nb


def evaluate(clf, rows):
    pairs, per_group = [], {}
    for row in rows:
        positive, _ = clf.decide(row["title"], row["body"])
        pred = "problem" if positive else "other"
        pairs.append((row["label"], pred))
        per_group.setdefault(row["group"], []).append((row["label"], pred))
    return metrics(pairs), {g: metrics(p) for g, p in sorted(per_group.items())}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--recall-floor", type=float, default=0.0,
                    help="reject operating points below this dev recall")
    ap.add_argument("--w-model", type=float, default=None,
                    help="pin the blending weight instead of searching it")
    ap.add_argument("--t-doc", type=float, default=None, help="pin the document threshold")
    ap.add_argument("--t-sent", type=float, default=None, help="pin the sentence threshold")
    ap.add_argument("--allow-config-change", action="store_true",
                    help="permite alterar o ponto de operação congelado (exige justificativa)")
    ap.add_argument("--note", default="", help="justificativa gravada no histórico do modelo")
    args = ap.parse_args()

    rows = load()
    dev = [r for r in rows if r["split"] == "dev"]
    ev = [r for r in rows if r["split"] == "eval"]
    print(f"corpus={len(rows)} dev={len(dev)} eval={len(ev)}")

    payload = classifier.train([(r["text"], r["label"]) for r in dev])
    print(f"vocabulary kept: {len(payload['vocab'])} features")

    pinned = args.w_model is not None and args.t_doc is not None and args.t_sent is not None
    best = None
    ws = (args.w_model,) if pinned else (0.4, 0.5, 0.6, 0.7, 0.8)
    tdocs = (args.t_doc,) if pinned else [x / 100 for x in range(35, 91, 5)]
    tsents = (args.t_sent,) if pinned else [x / 100 for x in range(30, 91, 5)]
    for w_model in ws:
        clf = build(payload, {"w_model": w_model, "w_lexicon": round(1 - w_model, 2)})
        scored = [(row["label"], clf.score(row["title"], row["body"])) for row in dev]
        for t_doc in tdocs:
            for t_sent in tsents:
                pairs = []
                for gold, sc in scored:
                    doc, sent = sc["document"], sc["sentence"]
                    hit = (doc["combined"] >= t_doc and doc["excerpt"]) or \
                          (sent is not None and sent["combined"] >= t_sent)
                    pairs.append((gold, "problem" if hit else "other"))
                m = metrics(pairs)
                if m["recall"] < args.recall_floor:
                    continue
                key = (m["f1"], m["recall"], m["precision"])
                if best is None or key > best[0]:
                    best = (key, w_model, t_doc, t_sent, m)
    if best is None:
        print("FAIL: no operating point satisfied the constraints")
        return 1

    _, w_model, t_doc, t_sent, dev_metrics = best
    config = {"w_model": w_model, "w_lexicon": round(1 - w_model, 2),
              "t_doc": round(t_doc, 2), "t_sent": round(t_sent, 2)}
    clf = build(payload, config)
    ev_metrics, ev_groups = evaluate(clf, ev)

    payload["config"] = config
    payload["meta"] = {"trained_on": "dev split", "dev_size": len(dev),
                       "eval_size": len(ev), "dev_metrics": dev_metrics,
                       "eval_metrics": ev_metrics, "eval_by_group": ev_groups,
                       "recall_floor": args.recall_floor, "version": "3.0"}

    print(f"\nconfig: {config}")
    print(f"DEV  {_fmt(dev_metrics)}")
    print(f"EVAL {_fmt(ev_metrics)}   <- held out, never used for calibration")
    print("\nper group on eval:")
    for group, m in ev_groups.items():
        print(f"  {group:7} {_fmt(m)}")

    if not args.dry_run:
        try:
            record = training.save_model(payload, note=args.note or "calibração padrão",
                                         allow_config_change=args.allow_config_change)
        except RuntimeError as exc:
            print(f"\nNÃO GRAVADO: {exc}")
            return 2
        size = classifier.MODEL_PATH.stat().st_size / 1024
        print(f"\nwrote {classifier.MODEL_PATH} ({size:.0f} KiB) sha256={record['sha256'][:16]}")
        print(f"versão arquivada em {training.VERSIONS}")
    return 0


def _fmt(m):
    return (f"P={m['precision']:.3f} R={m['recall']:.3f} F1={m['f1']:.3f} "
            f"(tp={m['tp']} fp={m['fp']} fn={m['fn']} tn={m['tn']})")


if __name__ == "__main__":
    sys.exit(main())
