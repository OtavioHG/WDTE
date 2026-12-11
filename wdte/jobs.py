"""Persistent task queue so collection and analysis never block an HTTP request.

Collection used to run inside the request handler. Measured: 5.7 s for three
sources against a 12 s socket timeout, so adding sources would silently break the
dashboard. Jobs are now enqueued and drained by the worker (or by a drain call).

One consumer owns the database queue at a time. The operating system releases
the consumer lock on exit so the next process can recover interrupted tasks.
"""
import json
import logging
from datetime import datetime, timedelta, timezone

from .db import audit, connection, dump, now
from .network import NetworkError
from .storage import LockBusy, lock

MAX_ATTEMPTS = 3
REPLAYABLE = {"collect", "analyze", "rebuild"}
HANDLERS = {}


def handler(kind):
    def register(function):
        HANDLERS[kind] = function
        return function
    return register


def enqueue(kind, payload=None):
    if kind not in HANDLERS and kind not in _KNOWN:
        raise ValueError("Tipo de tarefa desconhecido.")
    encoded = json.dumps(payload or {}, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    with connection(write=True) as db:
        existing = db.execute("""SELECT id FROM task_queue WHERE kind=? AND payload=?
                                 AND status IN ('PENDING','RUNNING') ORDER BY id LIMIT 1""",
                              (kind, encoded)).fetchone()
        if existing:
            return existing["id"]
        key = db.execute("""INSERT INTO task_queue(kind,payload,status,created_at)
                            VALUES(?,?,'PENDING',?)""", (kind, encoded, now())).lastrowid
        audit(db, "info", "task_enqueued", task=key, kind=kind)
    return key


_KNOWN = {"collect", "analyze", "rebuild", "notify"}


def cancel(key):
    with connection(write=True) as db:
        changed = db.execute("""UPDATE task_queue SET status='CANCELLED',finished_at=?
                               WHERE id=? AND status='PENDING'""", (now(), key)).rowcount
        if changed:
            audit(db, "info", "task_cancelled", task=key)
        return bool(changed)


def _after(seconds):
    return (datetime.now(timezone.utc) + timedelta(seconds=seconds)).isoformat()


def _recover(db):
    for row in db.execute("SELECT id,kind,attempts FROM task_queue WHERE status='RUNNING'").fetchall():
        retry = row["kind"] in REPLAYABLE and row["attempts"] < MAX_ATTEMPTS
        status = "PENDING" if retry else "FAILED"
        db.execute("""UPDATE task_queue SET status=?,finished_at=?,available_at=?,
                      error='Execução interrompida' WHERE id=?""",
                   (status, None if retry else now(), _after(30) if retry else None, row["id"]))
        audit(db, "warning", "task_recovered", task=row["id"], kind=row["kind"], status=status)


def run_next(limit_tasks=4, *, respect_pause=False):
    """Process ready tasks while holding the consumer lock."""
    if not 1 <= limit_tasks <= 20:
        raise ValueError("Limite de tarefas deve estar entre 1 e 20.")
    try:
        with lock(exclusive=True, tag="queue"):
            return _run_next(limit_tasks, respect_pause)
    except LockBusy:
        return []


def _run_next(limit_tasks, respect_pause):
    processed = []
    with connection(write=True) as db:
        _recover(db)
    for _ in range(limit_tasks):
        with connection(write=True) as db:
            if respect_pause and json.loads(db.execute(
                    "SELECT settings FROM jobs WHERE name='worker'").fetchone()[0]).get("worker_paused"):
                break
            row = db.execute("""SELECT * FROM task_queue WHERE status='PENDING'
                                AND (available_at IS NULL OR available_at<=?)
                                ORDER BY id LIMIT 1""", (now(),)).fetchone()
            if not row:
                break
            db.execute("""UPDATE task_queue SET status='RUNNING',started_at=?,
                          attempts=attempts+1 WHERE id=?""", (now(), row["id"]))
        kind = row["kind"]
        function = HANDLERS.get(kind)
        status, result, error = "DONE", None, ""
        retry = False
        retry_at = 0
        try:
            if function is None:
                raise ValueError(f"Sem handler para {kind}.")
            result = function(json.loads(row["payload"] or "{}"))
            if kind == "collect":
                failed = [run for run in result if run["status"] != "LIVE"]
                if failed or not result:
                    status, error = "FAILED", "Coleta incompleta. Consulte o histórico da fonte."
                retry = any(run["status"] in {"UNAVAILABLE", "RATE_LIMITED", "RUNNING"} for run in failed)
                retry_at = max((run.get("retry_at") or 0 for run in failed), default=0)
        except NetworkError as exc:
            status, error = "FAILED", str(exc)
            retry = exc.status in {"UNAVAILABLE", "RATE_LIMITED"}
            retry_at = exc.retry_at or 0
        except Exception as exc:
            logging.getLogger("wdte").exception("task.failed %s", kind)
            status, error = "FAILED", str(exc)[:500]
        scheduled = None
        if retry and kind in REPLAYABLE and row["attempts"] + 1 < MAX_ATTEMPTS:
            scheduled = max(_after(30 * 2 ** row["attempts"]),
                            datetime.fromtimestamp(retry_at, timezone.utc).isoformat())
            status = "PENDING"
        with connection(write=True) as db:
            db.execute("""UPDATE task_queue SET status=?,finished_at=?,result=?,error=?,available_at=?
                          WHERE id=?""", (status, None if scheduled else now(),
                                         dump(result) if result is not None else "", error, scheduled, row["id"]))
            audit(db, "info" if status == "DONE" else "warning",
                  "task_retry" if scheduled else "task_finished", task=row["id"], kind=kind, status=status)
        processed.append({"id": row["id"], "kind": kind, "status": status, "error": error,
                          "available_at": scheduled})
    return processed


def pending_count():
    with connection() as db:
        return db.execute("SELECT count(*) FROM task_queue WHERE status IN ('PENDING','RUNNING')").fetchone()[0]


def list_tasks(limit=50):
    with connection() as db:
        return [dict(r) for r in db.execute(
            "SELECT id,kind,status,created_at,started_at,finished_at,attempts,error,available_at "
            "FROM task_queue ORDER BY id DESC LIMIT ?", (max(1, min(200, limit)),))]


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
