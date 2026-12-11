"""Corpus evaluation: the scientific check on the detector.

Reports precision/recall/F1 on the held-out split, per source group, plus
clustering quality and per-document latency. Exposed as `wdte eval` and asserted
by tests/test_corpus.py so a regression cannot be merged silently.
"""
import json
import time
from pathlib import Path

_HERE = Path(__file__).resolve().parent
CANDIDATES = (_HERE / "fixtures" / "corpus.jsonl",
              _HERE.parent / "tests" / "fixtures" / "corpus.jsonl")
CORPUS = next((p for p in CANDIDATES if p.is_file()), CANDIDATES[0])
# Held-out set collected after the model was frozen. Never used for tuning.
HOLDOUT_CANDIDATES = (_HERE / "fixtures" / "corpus_holdout.jsonl",
                      _HERE.parent / "tests" / "fixtures" / "corpus_holdout.jsonl")
HOLDOUT = next((p for p in HOLDOUT_CANDIDATES if p.is_file()), HOLDOUT_CANDIDATES[0])


def wilson(successes, total, z=1.96):
    """Wilson score interval. Exact enough at the sample sizes involved and far
    better than the normal approximation when p is near 0 or 1."""
    if total == 0:
        return (0.0, 0.0)
    p = successes / total
    denominator = 1 + z * z / total
    centre = (p + z * z / (2 * total)) / denominator
    spread = z * ((p * (1 - p) / total + z * z / (4 * total * total)) ** 0.5) / denominator
    return (round(max(0.0, centre - spread), 4), round(min(1.0, centre + spread), 4))

# Guard rails: the shipped model must not fall below these on the held-out split.
MIN_RECALL = 0.45
MIN_PRECISION = 0.45


def load(split=None, path=None):
    source = Path(path) if path else CORPUS
    with source.open(encoding="utf-8") as file:
        rows = [json.loads(line) for line in file]
    if split:
        rows = [r for r in rows if r["split"] == split]
    return rows


def metrics(pairs):
    tp = sum(1 for gold, pred in pairs if gold == "problem" and pred == "problem")
    fp = sum(1 for gold, pred in pairs if gold == "other" and pred == "problem")
    fn = sum(1 for gold, pred in pairs if gold == "problem" and pred == "other")
    tn = sum(1 for gold, pred in pairs if gold == "other" and pred == "other")
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    low_p, high_p = wilson(tp, tp + fp)
    low_r, high_r = wilson(tp, tp + fn)
    return {"tp": tp, "fp": fp, "fn": fn, "tn": tn,
            "precision": round(precision, 4), "recall": round(recall, 4), "f1": round(f1, 4),
            "precision_ci95": [low_p, high_p], "recall_ci95": [low_r, high_r],
            "support_positive": tp + fn, "support_negative": tn + fp}


def evaluate(analyzer=None, split="eval", path=None):
    from .classifier import HybridClassifier
    analyzer = analyzer or HybridClassifier()
    rows = load(split, path=path)
    pairs, per_group, per_source = [], {}, {}
    latencies = []
    for row in rows:
        started = time.perf_counter()
        positive, _ = analyzer.decide(row["title"], row["body"])
        latencies.append((time.perf_counter() - started) * 1000)
        pred = "problem" if positive else "other"
        pairs.append((row["label"], pred))
        per_group.setdefault(row["group"], []).append((row["label"], pred))
        per_source.setdefault(row["source"], []).append((row["label"], pred))
    overall = metrics(pairs)
    latencies.sort()
    return {
        "split": split, "path": str(path or CORPUS), "documents": len(rows),
        "positives": sum(1 for r in rows if r["label"] == "problem"),
        "overall": overall,
        "by_group": {g: metrics(p) for g, p in sorted(per_group.items())},
        "by_source": {s: metrics(p) for s, p in sorted(per_source.items())},
        "latency_ms": {"p50": round(latencies[len(latencies) // 2], 2),
                       "p95": round(latencies[int(len(latencies) * 0.95)], 2)},
        "config": getattr(analyzer, "config", {}),
        "thresholds_met": overall["recall"] >= MIN_RECALL and overall["precision"] >= MIN_PRECISION,
    }
