"""Operator authentication.

The dashboard binds to 127.0.0.1 by default and, in that mode, relies on the
Host/Origin/Sec-Fetch checks already in `api.py`. The moment the bind moves off
loopback — or `WDTE_REQUIRE_AUTH=1` is set — a bearer token is mandatory.

The token is generated once, stored next to the database with mode 0600, and is
never logged. `wdte auth-token` prints it for the operator; it is not exposed by
the HTTP API.
"""
import hmac
import os
import secrets
from pathlib import Path

from .db import db_path

LOOPBACK = {"127.0.0.1", "::1", "localhost"}


def token_path() -> Path:
    return db_path().with_name(db_path().name + ".token")


def ensure_token() -> str:
    path = token_path()
    if path.is_file():
        value = path.read_text().strip()
        if len(value) >= 32:
            return value
    value = secrets.token_urlsafe(32)
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, "w") as handle:
        handle.write(value)
    return value


def required(bind_host: str | None = None) -> bool:
    if os.getenv("WDTE_REQUIRE_AUTH") == "1":
        return True
    host = bind_host if bind_host is not None else os.getenv("WDTE_BIND", "127.0.0.1")
    return host not in LOOPBACK


def verify(header: str | None) -> bool:
    """Constant-time comparison of a `Bearer <token>` header."""
    if not header:
        return False
    scheme, _, value = header.partition(" ")
    if scheme.lower() != "bearer" or not value:
        return False
    try:
        expected = token_path().read_text().strip()
    except OSError:
        return False
    if not expected:
        return False
    return hmac.compare_digest(value.strip().encode(), expected.encode())
