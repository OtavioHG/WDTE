import logging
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


def cycle(once=False):
    with lock(exclusive=True, tag="worker"):
        while True:
            config = service.settings()
            last = datetime.fromisoformat(config["last_run"]) if config["last_run"] else None
            if once or not last or (datetime.now(timezone.utc) - last).total_seconds() >= 60 * config["interval_minutes"]:
                status = "OK"
                try:
                    jobs.register_defaults()
                    drained = jobs.run_next(6)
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
                    if any(row["status"] in {"BLOCKED", "DEGRADED"} for row in results):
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
            if once:
                return service.settings()
            time.sleep(20)
