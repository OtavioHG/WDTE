"""Persistent task queue so collection and analysis never block an HTTP request.

Collection used to run inside the request handler. Measured: 5.7 s for three
sources against a 12 s socket timeout, so adding sources would silently break the
dashboard. Jobs are now enqueued and drained by the worker (or by a drain call).

The queue is deliberately simple: one handler per kind, one RUNNING row per kind
(enforced by a partial unique index), stale recovery after two hours.
"""
import json
import logging
import sqlite3
from datetime import datetime, timedelta, timezone

from .db import audit, connection, dump, now

STALE_AFTER = timedelta(hours=2)
HANDLERS = {}


def handler(kind):
    def register(function):
        HANDLERS[kind] = function
        return function
    return register


def enqueue(kind, payload=None):
    if kind not in HANDLERS and kind not in _KNOWN:
        raise ValueError("Tipo de tarefa desconhecido.")
    with connection(write=True) as db:
        key = db.execute("""INSERT INTO task_queue(kind,payload,status,created_at)
                            VALUES(?,?,'PENDING',?)""", (kind, dump(payload or {}), now())).lastrowid
        audit(db, "info", "task_enqueued", task=key, kind=kind)
    return key


_KNOWN = {"collect", "analyze", "rebuild", "notify"}


def _recover(db):
    expiry = (datetime.now(timezone.utc) - STALE_AFTER).isoformat()
    db.execute("""UPDATE task_queue SET status='FAILED', finished_at=?,
                  error='Execução abandonada' WHERE status='RUNNING' AND started_at<?""",
               (now(), expiry))


def run_next(limit_tasks=4):
    """Process up to `limit_tasks` pending jobs. Returns a per-task report."""
    processed = []
    with connection(write=True) as db:
        _recover(db)
    for _ in range(limit_tasks):
        with connection(write=True) as db:
            row = db.execute("""SELECT * FROM task_queue WHERE status='PENDING'
                                ORDER BY id LIMIT 1""").fetchone()
            if not row:
                break
            try:
                db.execute("""UPDATE task_queue SET status='RUNNING',started_at=?,
                              attempts=attempts+1 WHERE id=? AND status='PENDING'""",
                           (now(), row["id"]))
            except sqlite3.IntegrityError:
                break  # another worker already took this kind
        kind, payload = row["kind"], json.loads(row["payload"] or "{}")
        function = HANDLERS.get(kind)
        status, result, error = "DONE", "", ""
        try:
            if function is None:
                raise ValueError(f"Sem handler para {kind}.")
            result = function(payload)
        except Exception as exc:  # noqa: BLE001 - a failed job must not kill the queue
            logging.getLogger("wdte").exception("task.failed %s", kind)
            status, error = "FAILED", str(exc)[:500]
        with connection(write=True) as db:
            db.execute("""UPDATE task_queue SET status=?,finished_at=?,result=?,error=?
                          WHERE id=?""", (status, now(), dump(result) if result else "", error, row["id"]))
            audit(db, "info" if status == "DONE" else "warning", "task_finished",
                  task=row["id"], kind=kind, status=status)
        processed.append({"id": row["id"], "kind": kind, "status": status, "error": error})
    return processed


def pending_count():
    with connection() as db:
        return db.execute("SELECT count(*) FROM task_queue WHERE status IN ('PENDING','RUNNING')").fetchone()[0]


def list_tasks(limit=50):
    with connection() as db:
        return [dict(r) for r in db.execute(
            "SELECT id,kind,status,created_at,started_at,finished_at,attempts,error "
            "FROM task_queue ORDER BY id DESC LIMIT ?", (limit,))]


# Default handlers are registered by wdte.cli at import time to avoid a cycle.
def register_defaults():
    from .collect import collect
    from .intelligence import analyze, get_profile, rebuild
    from .db import connection as connect

    @handler("collect")
    def _collect(payload):
        return collect(payload.get("source"))

    @handler("analyze")
    def _analyze(payload):
        totals = {"scanned": 0, "problems": 0, "opportunities": 0}
        for _ in range(int(payload.get("batches", 25))):
            batch = analyze()
            if not batch["scanned"]:
                break
            for key in totals:
                totals[key] += batch[key]
        return totals

    @handler("rebuild")
    def _rebuild(payload):
        with connect(write=True) as db:
            profile = get_profile(db)
            for row in db.execute("SELECT t.opportunity_id FROM trends t JOIN problem_clusters c "
                                  "ON c.id=t.opportunity_id WHERE c.origin<>'MOCK'"):
                rebuild(db, row[0], profile)
        return {"rebuilt": True}

    @handler("notify")
    def _notify(payload):
        from . import telegram
        if not telegram.configured():
            raise ValueError("Telegram não configurado.")
        telegram.poll()
        telegram.events(telegram.settings_snapshot())
        return {"notified": True}
