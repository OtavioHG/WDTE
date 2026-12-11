import fcntl
import os
import sqlite3
import tempfile
from contextlib import closing, contextmanager
from pathlib import Path

from .db import SCHEMA_VERSION, db_path

REQUIRED = {"sources", "raw_documents", "opportunities", "audit_logs", "user_profiles"}


class LockBusy(ValueError):
    pass


@contextmanager
def lock(*, exclusive=False, tag="access"):
    path = db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(path.with_name(path.name + f".{tag}.lock"), os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, "rb") as file:
        try:
            fcntl.flock(file, (fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH) | fcntl.LOCK_NB)
        except BlockingIOError:
            raise LockBusy(f"Operação WDTE já em andamento ({tag}).") from None
        yield


def verify(path):
    uri = Path(path).resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("Falha na integridade SQLite.")
        if db.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError("Back-up contém referências inválidas.")
        names = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if db.execute("PRAGMA user_version").fetchone()[0] not in range(1, SCHEMA_VERSION + 1) or not REQUIRED <= names:
            raise ValueError("Banco WDTE incompatível.")


def copy_database(source, destination, *, overwrite=False):
    source, destination = Path(source).resolve(), Path(destination).resolve()
    if source == destination:
        raise ValueError("Origem e destino devem ser diferentes.")
    if not source.is_file():
        raise ValueError("Banco de origem inexistente.")
    if destination.exists() and not overwrite:
        raise ValueError("Destino existe.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=destination.parent, prefix=".wdte-", delete=False) as file:
        temporary = Path(file.name)
    try:
        with (closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as src,
              closing(sqlite3.connect(temporary)) as dst):
            src.backup(dst)
            dst.execute("PRAGMA journal_mode=DELETE")
        verify(temporary)
        if overwrite:
            if destination.exists():
                with closing(sqlite3.connect(destination, isolation_level=None)) as existing:
                    busy, *_ = existing.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
                    if busy:
                        raise ValueError("O destino apresenta conexões SQLite ativas.")
                    existing.execute("PRAGMA journal_mode=DELETE")
            os.replace(temporary, destination)
        else:
            os.link(temporary, destination)
        return str(destination)
    finally:
        temporary.unlink(missing_ok=True)
