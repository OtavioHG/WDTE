"""Safe persistence of the trained detector.

`model.json` is the single artifact that decides what the product sees, so it is
written with the same care as the database:

* an exclusive ``flock`` serialises concurrent trainers (five parallel calibration
  runs once raced on this file);
* the payload is written to a temporary file, fsynced, then ``os.replace``d, so a
  reader never observes a half-written model;
* every accepted version is copied to ``.wdte-artifacts/models/`` together with a
  digest and the metrics it was accepted with, which makes a rollback a file copy;
* a history line is appended to ``.wdte-artifacts/model_history.jsonl``.

Thresholds are treated as a reviewed decision, not a search result: changing them
requires ``allow_config_change`` and is recorded in the history.
"""
import fcntl
import hashlib
import json
import os
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODEL = Path(__file__).with_name("model.json")
ARTIFACTS = ROOT / ".wdte-artifacts"
HISTORY = ARTIFACTS / "model_history.jsonl"
VERSIONS = ARTIFACTS / "models"
KEEP_VERSIONS = 20

# Frozen operating point. Do not edit without a documented review; the corpus test
# only guards floors, it does not authorise drift in the operating point.
FROZEN = {"w_model": 0.8, "w_lexicon": 0.2, "t_doc": 0.7, "t_sent": 0.6}


@contextmanager
def _lock(path=None, exclusive=True):
    path = Path(path) if path else MODEL
    lock_path = path.with_name(path.name + ".lock")
    descriptor = os.open(lock_path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, "rb") as handle:
        try:
            fcntl.flock(handle, (fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH) | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError(
                "Outro processo está gravando o modelo. Encerre-o antes de treinar "
                "novamente.") from None
        yield


def digest(payload):
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


def current_config(path=None):
    path = Path(path) if path else MODEL
    try:
        return json.loads(path.read_text()).get("config", {})
    except (OSError, ValueError):
        return {}


def _atomic_write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(dir=path.parent, prefix=".model-")
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def save_model(payload, *, note="", allow_config_change=False, path=None):
    """Persist the model atomically under lock. Returns metadata about the write.

    `path` is resolved at call time: a module-level default would bind the import
    time value and silently ignore monkeypatching (which is exactly how a test
    once wrote over the production model).
    """
    path = Path(path) if path else MODEL
    config = payload.get("config", {})
    with _lock(path):
        previous = current_config(path)
        drifted = {k: (previous.get(k), config.get(k)) for k in FROZEN
                   if previous.get(k) is not None and previous.get(k) != config.get(k)}
        if drifted and not allow_config_change:
            raise RuntimeError(
                "Ponto de operação congelado. Divergências: "
                + ", ".join(f"{k}: {old} -> {new}" for k, (old, new) in drifted.items())
                + ". Use --allow-config-change com justificativa registrada.")

        sha = digest(payload)
        text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        _atomic_write(path, text)

        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        VERSIONS.mkdir(parents=True, exist_ok=True)
        (VERSIONS / f"{stamp}-{sha[:12]}.json").write_text(text, encoding="utf-8")
        _prune(VERSIONS)

        record = {"saved_at": stamp, "sha256": sha, "config": config,
                  "bytes": len(text.encode()), "note": note,
                  "drifted": bool(drifted),
                  "metrics": payload.get("meta", {}).get("eval_metrics", {})}
        HISTORY.parent.mkdir(parents=True, exist_ok=True)
        with HISTORY.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
        return record


def _prune(directory, keep=KEEP_VERSIONS):
    files = sorted(directory.glob("*.json"))
    for stale in files[:-keep]:
        stale.unlink(missing_ok=True)


def history(limit=20):
    try:
        lines = HISTORY.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    return [json.loads(line) for line in lines[-limit:]][::-1]


def rollback(sha_prefix, path=None):
    """Restore a previous model by digest prefix. Returns the restored path."""
    path = Path(path) if path else MODEL
    matches = list(VERSIONS.glob(f"*-{sha_prefix}*.json"))
    if len(matches) != 1:
        raise ValueError(f"Esperava exatamente uma versão para {sha_prefix!r}, "
                         f"encontrei {len(matches)}.")
    payload = json.loads(matches[0].read_text())
    with _lock(path):
        _atomic_write(path, json.dumps(payload, ensure_ascii=False, separators=(",", ":")))
    return str(path)
