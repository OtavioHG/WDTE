import json
import logging
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

SCHEMA_VERSION = 8

SOURCES = {
    "hackernews": ("Hacker News", "hackernews"), "github": ("GitHub Issues", "github"),
    "github-discussions": ("GitHub Discussions", "github-discussions"),
    "reddit": ("Reddit", "reddit"), "producthunt": ("Product Hunt", "producthunt"),
    "stackoverflow": ("Stack Overflow", "stackoverflow"), "rss": ("RSS / Atom", "feed"),
    "forums": ("Fóruns especializados", "feed"), "custom": ("Fontes personalizadas", "feed"),
    "indiehackers": ("Indie Hackers", "manual"), "reclameaqui": ("Reclame Aqui", "manual"),
    "g2": ("G2", "manual"), "capterra": ("Capterra", "manual"),
    "voicepit": ("Voicepit", "manual"), "problemo": ("Problemo", "manual"),
    "trustpilot": ("Trustpilot", "trustpilot"),
    "import": ("Importação CSV / JSON", "manual"), "demo": ("Demonstração", "mock"),
}
PROFILE = {"interests": [], "budget": 0, "hours": 5, "experience": "iniciante",
           "difficulty": "baixa", "technologies": [], "learning": [], "preferences": [],
           "computing_resources": "", "financial_goals": ""}
SETTINGS = {"interval_minutes": 60, "min_score": 45, "daily_hour": 8, "weekly_day": 0,
            "telegram_enabled": False, "worker_paused": False}


def now():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def dump(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def db_path():
    return Path(os.getenv("WDTE_DB", "data/wdte.sqlite")).expanduser().resolve()


def load_env():
    path = Path(".env")
    if not path.is_file():
        return
    for line in path.read_text().splitlines():
        key, sep, value = line.strip().partition("=")
        if sep and key.isidentifier() and (key.startswith("WDTE_") or key in {
            "GITHUB_TOKEN", "REDDIT_ACCESS_TOKEN", "PRODUCT_HUNT_TOKEN", "STACKEXCHANGE_KEY",
            "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "AI_API_KEY", "TRUSTPILOT_API_KEY",
            "NEXUS_BASE_URL", "NEXUS_API_KEY", "NEXUS_MODEL"
        }):
            os.environ.setdefault(key, value.strip().strip("\"'"))


@contextmanager
def connection(path=None, *, write=False):
    path = db_path() if path is None else Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=20, isolation_level=None)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


def init():
    path = db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=20, isolation_level=None)
    try:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("BEGIN IMMEDIATE")
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version > SCHEMA_VERSION:
            raise ValueError(f"Versão do banco incompatível: {version}")
        for target in range(version + 1, SCHEMA_VERSION + 1):
            migration = Path(__file__).with_name(f"{target:03}.sql").read_text()
            # Strip line comments before splitting: a semicolon inside a comment
            # used to truncate the statement mid-sentence (migration 004).
            code = "\n".join(line.split("--", 1)[0] for line in migration.splitlines())
            for statement in code.split(";"):
                if statement.strip():
                    db.execute(statement)
            db.execute(f"PRAGMA user_version={target}")
        db.executemany("INSERT OR IGNORE INTO sources(id,label,kind,status) VALUES(?,?,?,?)",
                       [(key, label, kind, "MOCK" if kind == "mock" else "NOT_CONFIGURED")
                        for key, (label, kind) in SOURCES.items()])
        if version < 7:
            db.executemany("UPDATE sources SET config=? WHERE id=? AND config='{}' AND checked_at IS NULL", [
                (dump({"query": '"feature request"', "labels": ["enhancement"], "min_reactions": 3}), "github"),
                (dump({"query": "manual workaround"}), "stackoverflow"),
            ])
        db.execute("INSERT OR IGNORE INTO user_profiles VALUES(1,?)", (dump(PROFILE),))
        db.execute("INSERT OR IGNORE INTO jobs(name,settings) VALUES('worker',?)", (dump(SETTINGS),))
        db.commit()
        path.chmod(0o600)
    finally:
        db.close()


def audit(db, level, event, **detail):
    entry = {"timestamp": now(), "level": level, "event": event, **detail}
    db.execute("INSERT INTO audit_logs(happened_at,level,event,detail) VALUES(?,?,?,?)",
               (entry["timestamp"], level, event, dump(detail)))
    logging.getLogger("wdte").log(getattr(logging, level.upper()), dump(entry))
