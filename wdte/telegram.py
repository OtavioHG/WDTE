import os
import re
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from . import service
from .db import audit, connection, now
from .network import NetworkError, get_json

HELP = ("/start · /help · /top · /today · /search termo · /status · /report · /favorites\n"
        "Os resultados do bot mostram evidências coletadas diretamente.")


def configured():
    token = os.getenv("TELEGRAM_BOT_TOKEN", "")
    chat = os.getenv("TELEGRAM_CHAT_ID", "")
    return bool(re.fullmatch(r"\d{5,}:[A-Za-z0-9_-]{15,}", token) and re.fullmatch(r"-?\d+", chat))


def api(method, payload):
    if not configured():
        raise ValueError("Configure TELEGRAM_BOT_TOKEN e TELEGRAM_CHAT_ID.")
    result = get_json(f"https://api.telegram.org/bot{os.environ['TELEGRAM_BOT_TOKEN']}/{method}",
                      payload=payload, retries=0)
    if not result.get("ok"):
        raise NetworkError("Telegram recusou a operação.")
    return result["result"]


def send(text):
    return api("sendMessage", {"chat_id": os.environ["TELEGRAM_CHAT_ID"], "text": text[:3900],
                               "link_preview_options": {"is_disabled": True}})


def format_rows(rows):
    return "\n".join(f"#{row['id']} • {row['score']}/100 • {row['title'][:145]}" for row in rows) or "Sem resultados."


def reply(text):
    command, _, query = text.strip().partition(" ")
    command = command.split("@")[0]
    if command in {"/start", "/help"}:
        return HELP
    if command == "/status":
        state = service.overview()
        return "Coletores\n" + "\n".join(f"{status}: {num}" for status, num in state["connectors"].items())
    if command in {"/top", "/today", "/favorites", "/search", "/report"}:
        if command == "/search" and not query.strip():
            return "Use /search seguido de um termo."
        days = {"/today": 1, "/report": 7}.get(command)
        rows = service.query_page("opportunities", origin="LIVE", size=10, days=days,
                                  favorite=command == "/favorites", q=query[:180] if command == "/search" else "")["items"]
        return format_rows(rows)
    return HELP


def settings_snapshot():
    return service.settings()


def daily_budget():
    return int(os.getenv("WDTE_TELEGRAM_DAILY_LIMIT", "24"))


def sent_today():
    start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
    with connection() as db:
        return db.execute("""SELECT count(*) FROM notifications WHERE status='SENT'
                             AND updated_at>=?""", (start,)).fetchone()[0]


def notify_once(key, text):
    """Deliver at most once per event_key.

    The row is written PENDING *before* the network call and confirmed with the
    provider's message_id afterwards. A crash between send and confirm leaves a
    PENDING row; the 180 s re-arm window prevents an immediate duplicate, and the
    stored message_id is the receipt used by `verify_delivery`.
    """
    with connection(write=True) as db:
        row = db.execute("SELECT status,updated_at,message FROM notifications WHERE event_key=?",
                         (key,)).fetchone()
        if row and row["status"] == "SENT":
            return False
        if row and row["status"] == "PENDING" and \
                (datetime.now(timezone.utc) - datetime.fromisoformat(row["updated_at"])).total_seconds() < 180:
            return False
        db.execute("""INSERT INTO notifications VALUES(?,'PENDING',?,'')
                      ON CONFLICT(event_key) DO UPDATE SET status='PENDING',
                      updated_at=excluded.updated_at,message=''""", (key, now()))
    if sent_today() >= daily_budget():
        with connection(write=True) as db:
            db.execute("UPDATE notifications SET status='THROTTLED',updated_at=? WHERE event_key=?",
                       (now(), key))
            audit(db, "warning", "telegram_throttled", key=key)
        return False
    status, message = "SENT", ""
    try:
        result = send(text)
        message = f"message_id={result.get('message_id')}" if isinstance(result, dict) else ""
    except NetworkError as exc:
        status, message = "FAILED", str(exc)
    with connection(write=True) as db:
        db.execute("UPDATE notifications SET status=?,updated_at=?,message=? WHERE event_key=?",
                   (status, now(), message, key))
        if status == "FAILED":
            audit(db, "warning", "telegram_delivery", status=status, message=message)
    return status == "SENT"


def deliveries(limit=50):
    with connection() as db:
        return [dict(r) for r in db.execute(
            "SELECT event_key,status,updated_at,message FROM notifications "
            "ORDER BY updated_at DESC LIMIT ?", (limit,))]


def poll():
    with connection() as db:
        row = db.execute("SELECT last_run FROM jobs WHERE name='telegram_offset'").fetchone()
    offset = int(row[0]) if row else 0
    updates = api("getUpdates", {"offset": offset, "limit": 15, "timeout": 0, "allowed_updates": ["message"]})
    for update in updates:
        message = update.get("message", {})
        text = message.get("text", "")
        if str(message.get("chat", {}).get("id")) == os.environ["TELEGRAM_CHAT_ID"] and text.startswith("/"):
            send(reply(text))
        offset = update["update_id"] + 1
        with connection(write=True) as db:
            db.execute("""INSERT INTO jobs(name,settings,last_run,status) VALUES('telegram_offset','{}',?,'OK')
                          ON CONFLICT(name) DO UPDATE SET last_run=excluded.last_run""", (str(offset),))


def events(config):
    clock = datetime.now(ZoneInfo(os.getenv("WDTE_TIMEZONE", "America/Sao_Paulo")))
    today = clock.date().isoformat()
    minimum = config["min_score"]
    opportunities = service.query_page("opportunities", origin="LIVE", size=20, days=2, minimum=minimum)["items"]
    for item in opportunities:
        notify_once(f"opportunity:{item['id']}", "Oportunidade relevante\n" + format_rows([item]))
    trends = service.query_page("trends", origin="LIVE", size=10)["items"]
    for item in trends:
        if item["current_count"] >= 3 and item["current_count"] >= 2 * max(1, item["previous_count"]):
            notify_once(f"trend:{item['opportunity_id']}:{clock:%Y-%W}",
                        f"Tendência observada: {item['title']} ({item['current_count']} / {item['previous_count']})")
    for source in service.sources():
        if source["status"] in {"BLOCKED", "DEGRADED"}:
            notify_once(f"failure:{source['id']}:{today}", f"Falha de coleta · {source['label']}\n{source['message']}")
    if clock.hour >= config["daily_hour"]:
        rows = service.query_page("opportunities", days=1, size=10, origin="LIVE", minimum=minimum)["items"]
        notify_once(f"daily:{today}", "Resumo diário WDTE\n" + format_rows(rows))
        if clock.weekday() == config["weekly_day"]:
            rows = service.query_page("opportunities", days=7, size=10, origin="LIVE", minimum=minimum)["items"]
            notify_once(f"weekly:{today}", "Relatório semanal WDTE\n" + format_rows(rows))
