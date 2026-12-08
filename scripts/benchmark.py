"""Local synthetic throughput benchmark with an isolated SQLite database."""
import argparse
import json
import os
import platform
import resource
import tempfile
import time
from pathlib import Path

from wdte.collect import import_records
from wdte.db import init, now
from wdte.intelligence import analyze
from wdte.service import query_page

TOPICS = ("backup restore files", "invoice spreadsheet reconcile", "subscription calendar",
          "video comment export", "developer build logs", "automation integration",
          "customer support inbox", "database schema migration", "desktop naming conventions",
          "freelancer payment reminders")


def measured(task):
    started = time.perf_counter()
    result = task()
    return result, round((time.perf_counter() - started) * 1000, 2)


def benchmark(count):
    with tempfile.TemporaryDirectory(prefix="wdte-bench-") as directory:
        path = Path(directory) / "benchmark.sqlite"
        os.environ.update(WDTE_DB=str(path), WDTE_MODE="economico", WDTE_BATCH="100",
                          WDTE_AI_URL="", WDTE_AI_MODEL="")
        _, initialization = measured(init)
        published = now()
        records = [
            {"id": str(i), "title": f"Workflow {TOPICS[i % len(TOPICS)]} {i}",
             "body": f"I would pay for a tool to automate {TOPICS[i % len(TOPICS)]} every week; scenario {i}.",
             "url": f"https://example.invalid/benchmark/{i}", "published_at": published}
            for i in range(count)
        ]
        ingestion, ingest_ms = measured(lambda: import_records(records, source="demo", mock=True))

        def analyze_all():
            total = batches = 0
            while scanned := analyze()["scanned"]:
                total += scanned
                batches += 1
            return total, batches

        (scanned, batches), analysis_ms = measured(analyze_all)
        for _ in range(5):
            query_page("opportunities")
        queries = sorted(measured(lambda: query_page("opportunities"))[1] for _ in range(30))
        assert ingestion["inserted"] == scanned == count
        return {
            "fixture": "MOCK", "python": platform.python_version(), "logical_cpu": os.cpu_count(),
            "documents": count, "batch_size": 100, "batches": batches,
            "initialization_ms": initialization, "ingestion_ms": ingest_ms, "analysis_ms": analysis_ms,
            "opportunities": query_page("opportunities")["total"], "ranking_p50_ms": queries[14],
            "ranking_p95_ms": queries[28], "peak_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
            "sqlite_bytes": path.stat().st_size,
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--documents", type=int, choices=[100, 1000, 5000], default=5000)
    print(json.dumps(benchmark(parser.parse_args().documents), indent=2))
