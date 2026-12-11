"""Operational probes and an isolated acceptance run."""
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
from contextlib import closing
from itertools import zip_longest
from pathlib import Path

from .collect import github_headers
from .db import db_path
from .network import NetworkError, get_json
from .storage import verify


def database_integrity():
    verify(db_path())
    return "ok"


def connectivity():
    endpoints = {
        "github": "https://api.github.com/rate_limit",
        "hackernews": "https://hacker-news.firebaseio.com/v0/askstories.json",
        "stackoverflow": "https://api.stackexchange.com/2.3/info?site=stackoverflow",
    }
    results = {}
    for source, endpoint in endpoints.items():
        start = time.monotonic()
        headers = github_headers() if source == "github" else None
        try:
            data = get_json(endpoint, headers=headers, retries=0, timeout=5)
            if source == "github":
                quotas = data["resources"]
                detail = {"quota": {name: {key: quotas[name][key] for key in ("limit", "remaining", "reset")}
                                    for name in ("core", "search")}}
            elif source == "hackernews":
                if not isinstance(data, list) or not data or not all(type(item) is int for item in data):
                    raise ValueError("Esperava IDs públicos do Hacker News.")
                detail = {"ids": len(data)}
            else:
                if not data.get("items"):
                    raise ValueError("Esperava metadados do Stack Overflow.")
                detail = {"quota_remaining": data.get("quota_remaining"), "backoff": data.get("backoff")}
            result = {"status": "PASS", "http_status": 200, **detail}
        except NetworkError as exc:
            result = {"status": "BLOCKED" if exc.reason in {"DNS", "PERMISSION"} or
                      exc.status in {"BLOCKED", "RATE_LIMITED", "AUTH_REQUIRED"} else "DEGRADED",
                      "source_status": exc.status, "http_status": exc.http_status,
                      "reason": exc.reason, "retry_at": exc.retry_at, "message": str(exc)}
        except (ValueError, KeyError, TypeError, AttributeError):
            result = {"status": "FAIL", "message": "Resposta incompatível com o contrato da API."}
        if headers is not None:
            result["auth"] = "token" if "Authorization" in headers else "anonymous"
        results[source] = {**result, "endpoint": endpoint, "latency_ms": round((time.monotonic() - start) * 1000)}
    return results


def _invoke(path, *args):
    process = subprocess.run([sys.executable, "-m", "wdte", *args],
                             env={**os.environ, "WDTE_DB": str(path), "WDTE_AI_SEND_DOCUMENTS": "0"},
                             capture_output=True, text=True, timeout=900)
    return process.returncode, process.stdout


def _live_count(path):
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        return db.execute("SELECT count(*) FROM raw_documents WHERE origin='LIVE'").fetchone()[0]


def homologate(*, live=False):
    source = db_path()
    verify(source)
    report = {"database": {"status": "PASS", "integrity": "ok"}}
    with tempfile.TemporaryDirectory(prefix="wdte-homologate-") as work:
        snapshot = Path(work) / "backup.sqlite"
        restored = Path(work) / "restored.sqlite"
        backup_exit, _ = _invoke(source, "backup", str(snapshot))
        restore_exit = _invoke(restored, "restore", str(snapshot))[0] if backup_exit == 0 else None
        if restore_exit != 0:
            report["restore"] = {"status": "FAIL", "backup_exit": backup_exit, "restore_exit": restore_exit}
            return report
        verify(restored)
        with (closing(sqlite3.connect(snapshot.as_uri() + "?mode=ro", uri=True)) as left,
              closing(sqlite3.connect(restored.as_uri() + "?mode=ro", uri=True)) as right):
            identical = all(a == b for a, b in zip_longest(left.iterdump(), right.iterdump()))
        report["restore"] = {"status": "PASS" if identical else "FAIL", "logical_match": identical}
        before = _live_count(restored)
        report["live_collection"] = {"status": "SKIPPED", "before": before}
        if live:
            exit_code, content = _invoke(restored, "collect")
            runs = json.loads(content) if content.strip() else []
            after = _live_count(restored)
            if after > before and runs and all(row["status"] == "LIVE" for row in runs):
                state = "PASS"
            elif runs and all(row.get("reason") in {"DNS", "PERMISSION"} or row["status"] in {
                    "BLOCKED", "AUTH_REQUIRED", "RATE_LIMITED"} for row in runs):
                state = "BLOCKED"
            elif not runs:
                state = "NOT_CONFIGURED" if exit_code == 3 else "FAIL"
            else:
                state = "DEGRADED"
            report["live_collection"] = {"status": state, "before": before, "after": after, "runs": runs}
        first_exit, first = _invoke(restored, "analyze", "--all")
        second_exit, second = _invoke(restored, "analyze", "--all")
        rank_exit, rank = _invoke(restored, "rank", "--origin", "LIVE")
        if first_exit or second_exit or rank_exit:
            report["pipeline"] = {"status": "FAIL", "exit_codes": [first_exit, second_exit, rank_exit]}
            return report
        first, second, rank = json.loads(first), json.loads(second), json.loads(rank)
        with closing(sqlite3.connect(restored.as_uri() + "?mode=ro", uri=True)) as db:
            missing = db.execute("""SELECT count(*) FROM opportunities o JOIN problem_clusters c ON c.id=o.id
                WHERE c.origin='LIVE' AND NOT EXISTS (
                    SELECT 1 FROM evidence e JOIN raw_documents d ON d.id=e.document_id
                    WHERE e.opportunity_id=o.id AND d.origin='LIVE' AND d.url<>'')""").fetchone()[0]
        verify(restored)
        state = "FAIL" if missing or second["scanned"] else "PASS" if rank["total"] else "DEGRADED"
        report["pipeline"] = {"status": state, "analysis": first, "reprocessed": second["scanned"],
                              "live_opportunities": rank["total"], "missing_evidence": missing, "integrity": "ok"}
        classifier_exit, output = _invoke(restored, "eval", "--split", "holdout")
        if output.strip():
            evaluation = json.loads(output)
            report["holdout"] = {"status": "PASS" if classifier_exit == 0 and evaluation["thresholds_met"]
                                 else "FAIL", "documents": evaluation["documents"], **evaluation["overall"]}
        else:
            report["holdout"] = {"status": "FAIL", "exit_code": classifier_exit}
    return report
