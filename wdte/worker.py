import logging
import threading
import time
from datetime import datetime, timezone
from zoneinfo import ZoneInfoNotFoundError

from . import service, telegram
from .collect import collect
from .db import audit, connection, now
from .intelligence import analyze, get_profile, rebuild
from .network import NetworkError
from . import jobs
from .storage import lock

LOG = logging.getLogger("wdte")


def _heartbeat(value):
    with connection(write=True) as db:
        db.execute("UPDATE jobs SET heartbeat=? WHERE name='worker'", (value,))


def _refresh_heartbeat(stop):
    while not stop.wait(20):
        try:
            _heartbeat(now())
        except Exception:
            LOG.exception("worker.heartbeat_failed")


def cycle(once=False):
    with lock(exclusive=True, tag="worker"):
        stop = threading.Event()
        _heartbeat(now())
        heartbeat = threading.Thread(target=_refresh_heartbeat, args=(stop,), daemon=True)
        heartbeat.start()
        try:
            _run(once)
        finally:
            stop.set()
            heartbeat.join()
            _heartbeat(None)
        return service.settings()


def _run(once):
    jobs.register_defaults()
    while True:
        config = service.settings()
        if once or not config["worker_paused"]:
            _tick(config, once)
        if once:
            return
        time.sleep(20)


def _tick(config, once):
    drained = jobs.run_next(6, respect_pause=not once)
    if not once and service.settings()["worker_paused"]:
        return
    last = datetime.fromisoformat(config["last_run"]) if config["last_run"] else None
    due = not last or (datetime.now(timezone.utc) - last).total_seconds() >= 60 * config["interval_minutes"]
    if once or due:
        status = "OK"
        try:
            results = collect()
            for _ in range(20):
                if not analyze()["scanned"]:
                    break
            with connection(write=True) as db:
                profile = get_profile(db)
                for row in db.execute("""SELECT t.opportunity_id FROM trends t JOIN problem_clusters c
                                      ON c.id=t.opportunity_id WHERE c.origin<>'MOCK'
                                      AND (t.current_count>0 OR t.previous_count>0)"""):
                    rebuild(db, row[0], profile)
            if not results or any(row["status"] != "LIVE" for row in results):
                status = "DEGRADED"
            if any(item["status"] == "FAILED" for item in drained):
                status = "DEGRADED"
        except Exception:
            LOG.exception("worker.collection_failed")
            status = "DEGRADED"
        with connection(write=True) as db:
            db.execute("UPDATE jobs SET last_run=?,status=? WHERE name='worker'", (now(), status))
            audit(db, "info" if status == "OK" else "warning", "worker_cycle", status=status)
    if config["telegram_enabled"]:
        try:
            if not telegram.configured():
                raise ValueError("Telegram ativado sem configuração válida.")
            telegram.poll()
            telegram.events(config)
        except (NetworkError, ZoneInfoNotFoundError, ValueError) as exc:
            LOG.warning("worker.telegram: %s", exc)
