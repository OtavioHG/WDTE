"""Robust client for OpenAI-compatible chat/embeddings gateways (e.g. NEXUS AI).

Responsibilities kept deliberately narrow: transport hardening, schema validation,
persistent cache, token accounting and a circuit breaker. Domain prommpting lives
in wdte.intelligence so this module stays testable without a model.

The system must keep working when the gateway is down: every failure raises
ProviderUnavailable and the caller falls back to the local engine.
"""
import hashlib
import json
import os
import re
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from .db import connection, dump, now
from .network import NetworkError, get_json

DEFAULT_TIMEOUT = 60
DEFAULT_MAX_TOKENS = 900
BREAKER_THRESHOLD = 3
BREAKER_COOLDOWN = 300  # seconds


class ProviderUnavailable(Exception):
    """Transport, auth or schema failure. Caller must fall back to local analysis."""


class SchemaError(ProviderUnavailable):
    pass


def _env(*names, default=""):
    """First non-empty environment variable among `names`."""
    for name in names:
        value = os.getenv(name, "").strip()
        if value:
            return value
    return default


def _base_url():
    base = _env("NEXUS_BASE_URL", "WDTE_AI_BASE_URL").rstrip("/")
    if base:
        return base
    url = _env("WDTE_AI_URL")
    if url:
        # Accept a full chat-completions URL and derive the base from it.
        for suffix in ("/chat/completions", "/completions"):
            if url.endswith(suffix):
                return url[: -len(suffix)]
        return url.rstrip("/")
    return ""


class Client:
    def __init__(self, *, discover_local=False):
        self.base = _base_url() or ("http://127.0.0.1:8787/v1" if discover_local else "")
        self.model = _env("NEXUS_MODEL", "WDTE_AI_MODEL") or ("nexus-local" if discover_local else "")
        self.last_model = None
        self.last_usage = None
        has_nexus_base = bool(_env("NEXUS_BASE_URL")) or (discover_local and not _base_url())
        self.key = _env("NEXUS_API_KEY") if has_nexus_base else _env("AI_API_KEY")
        self.remote_allowed = os.getenv("WDTE_AI_REMOTE_ALLOWED") == "1"
        self.timeout = int(os.getenv("WDTE_AI_TIMEOUT", DEFAULT_TIMEOUT) or DEFAULT_TIMEOUT)
        self.max_tokens = int(os.getenv("WDTE_AI_MAX_TOKENS", DEFAULT_MAX_TOKENS) or DEFAULT_MAX_TOKENS)
        self.local = self.base.startswith("http://127.0.0.1:")

    # --- configuration ----------------------------------------------------
    def configured(self):
        return bool(self.base and self.model)

    def validate(self):
        if not self.base and not self.model:
            return "disabled"
        if not self.base or not self.model:
            raise ValueError("Informe WDTE_AI_BASE_URL e WDTE_AI_MODEL juntos.")
        parsed = urlsplit(self.base)
        if parsed.username is not None or parsed.password is not None or parsed.query or parsed.fragment:
            raise ValueError("URL do gateway deve estar sem credencial, consulta ou fragmento.")
        if not 1 <= self.timeout <= 120:
            raise ValueError("WDTE_AI_TIMEOUT deve estar entre 1 e 120 segundos.")
        if not self.local and not self.remote_allowed:
            raise ValueError("Provedor externo exige WDTE_AI_REMOTE_ALLOWED=1.")
        return "ready"

    # --- circuit breaker --------------------------------------------------
    def _breaker_row(self):
        try:
            with connection() as db:
                return db.execute("SELECT * FROM ai_state WHERE id=1").fetchone()
        except Exception:
            return None

    def breaker_open(self):
        row = self._breaker_row()
        if not row:
            return False
        if row["failures"] < BREAKER_THRESHOLD:
            return False
        try:
            opened = datetime.fromisoformat(row["opened_at"])
        except (TypeError, ValueError):
            return False
        return (datetime.now(timezone.utc) - opened).total_seconds() < BREAKER_COOLDOWN

    def _record(self, ok, message=""):
        try:
            with connection(write=True) as db:
                db.execute("INSERT OR IGNORE INTO ai_state(id,failures,opened_at,last_error) VALUES(1,0,NULL,'')")
                if ok:
                    db.execute("UPDATE ai_state SET failures=0,opened_at=NULL,last_error='' WHERE id=1")
                else:
                    db.execute("""UPDATE ai_state SET failures=failures+1,
                                  opened_at=CASE WHEN failures+1>=? THEN ? ELSE opened_at END,
                                  last_error=? WHERE id=1""", (BREAKER_THRESHOLD, now(), message[:400]))
        except Exception:
            pass

    # --- transport --------------------------------------------------------
    def _post(self, path, payload):
        if not self.local and not self.remote_allowed:
            raise ProviderUnavailable("Provedor externo não autorizado por configuração.")
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if self.key:
            headers["Authorization"] = "Bearer " + self.key
        last = None
        deadline = time.monotonic() + self.timeout
        for attempt in range(3):
            try:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                return get_json(self.base + path, payload=payload, headers=headers,
                                retries=0, local=self.local, timeout=remaining)
            except (NetworkError, OSError, ValueError) as exc:
                last = exc
                if isinstance(exc, NetworkError) and exc.status in {"BLOCKED", "AUTH_REQUIRED", "RATE_LIMITED"}:
                    break
                delay = 0.6 * 2 ** attempt
                if attempt == 2 or time.monotonic() + delay >= deadline:
                    break
                time.sleep(delay)
        self._record(False, str(last))
        raise ProviderUnavailable(f"Gateway indisponível: {last}")

    # --- cache ------------------------------------------------------------
    @staticmethod
    def _key(model, payload):
        raw = json.dumps({"v": 2, "m": model, "p": payload}, sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(raw.encode()).hexdigest()

    def _cache_get(self, key):
        try:
            with connection() as db:
                row = db.execute("SELECT response FROM ai_cache WHERE key=?", (key,)).fetchone()
                return json.loads(row[0]) if row else None
        except Exception:
            return None

    def _cache_put(self, key, response):
        try:
            with connection(write=True) as db:
                db.execute("INSERT OR REPLACE INTO ai_cache VALUES(?,?,?)", (key, dump(response), now()))
                db.execute("""DELETE FROM ai_cache WHERE key NOT IN
                              (SELECT key FROM ai_cache ORDER BY created_at DESC LIMIT 20000)""")
        except Exception:
            pass

    def _account(self, model, usage, latency, ok, cached=False):
        try:
            with connection(write=True) as db:
                db.execute("""INSERT INTO ai_usage(model,prompt_tokens,completion_tokens,latency_ms,
                              ok,cached,happened_at) VALUES(?,?,?,?,?,?,?)""",
                           (model, int(usage.get("prompt_tokens", 0)), int(usage.get("completion_tokens", 0)),
                            int(latency * 1000), 1 if ok else 0, 1 if cached else 0, now()))
        except Exception:
            pass

    # --- public API -------------------------------------------------------
    def health(self):
        """GET /models. Returns a diagnostic dict; never raises for connectivity."""
        if not self.configured():
            return {"configured": False, "status": "NOT_CONFIGURED", "reachable": False,
                    "fallback": "deterministic"}
        info = {"base": self.base, "model": self.model, "local": self.local,
                "authorized": self.local or self.remote_allowed, "reachable": False,
                "configured": True, "fallback": "deterministic"}
        started = time.monotonic()
        try:
            self.validate()
            headers = {"Authorization": "Bearer " + self.key} if self.key else {}
            data = get_json(self.base + "/models", headers=headers, retries=0, local=self.local,
                            timeout=min(5, self.timeout))
            if not isinstance(data.get("data"), list):
                raise ValueError("Lista de modelos inválida.")
            entries = [m for m in data["data"] if isinstance(m, dict) and isinstance(m.get("id"), str)]
            ids = [m["id"] for m in entries]
            available = {m["id"] for m in entries if m.get("available") is not False}
            info.update(reachable=True, models=ids[:40], model_available=self.model in available,
                        status="MODEL_LIST_VERIFIED" if self.model in available else "DEGRADED",
                        breaker_open=self.breaker_open(),
                        free_alias_available="nexus-free" in available)
        except NetworkError as exc:
            info.update(error=str(exc), status=exc.status, http_status=exc.http_status, reason=exc.reason)
        except (ValueError, AttributeError, TypeError, KeyError):
            info.pop("base", None)
            info.update(error="Configuração inválida ou resposta de modelos incompatível.", status="DEGRADED")
        info.update(breaker_open=self.breaker_open(), latency_ms=round((time.monotonic() - started) * 1000))
        return info

    def chat_json(self, system, user, required, *, max_tokens=None, temperature=0.0,
                  retry_schema=True, use_cache=True):
        """Send a chat request and return a schema-validated dict."""
        self.last_model = None
        self.last_usage = None
        self.validate()
        if not self.configured():
            raise ProviderUnavailable("Gateway de IA não configurado.")
        if self.breaker_open():
            raise ProviderUnavailable("Circuit breaker aberto após falhas consecutivas.")
        payload = {
            "model": self.model,
            "temperature": temperature,
            "max_tokens": max_tokens or self.max_tokens,
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": user}],
        }
        key = self._key(self.model, payload)
        cached = self._cache_get(key) if use_cache else None
        if cached is not None:
            self.last_model = cached["model"]
            self._account(self.last_model or self.model, {}, 0.0, True, cached=True)
            return cached["decision"]

        started = time.monotonic()
        result = self._post("/chat/completions", payload)
        content = ""
        try:
            content = result["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            self._record(False, "resposta sem choices")
            raise ProviderUnavailable("Resposta do gateway em formato inesperado.") from None
        usage = _token_usage(result)
        try:
            parsed = json.loads(content)
            _validate(parsed, required)
        except (TypeError, ValueError, SchemaError) as exc:
            self._record(False, f"schema: {exc}")
            if retry_schema:
                payload["messages"].append({"role": "assistant", "content": str(content)[:1500]})
                payload["messages"].append({
                    "role": "user",
                    "content": "A resposta anterior violou o schema. Responda apenas com JSON "
                               "válido contendo as chaves: " + ", ".join(required) + "."})
                result2 = self._post("/chat/completions", payload)
                for name, count in _token_usage(result2).items():
                    usage[name] = usage.get(name, 0) + count
                try:
                    parsed = json.loads(result2["choices"][0]["message"]["content"])
                    _validate(parsed, required)
                    result = result2
                except (KeyError, IndexError, TypeError, ValueError, SchemaError) as exc2:
                    self._account(self.model, usage, time.monotonic() - started, False)
                    raise SchemaError(f"Resposta inválida após retry: {exc2}") from None
            else:
                self._account(self.model, usage, time.monotonic() - started, False)
                raise SchemaError(str(exc)) from None
        self._record(True)
        model = result.get("model")
        if isinstance(model, str) and re.fullmatch(r"[A-Za-z0-9_.:/@+-]{1,180}", model):
            self.last_model = model
        self._account(self.last_model or self.model, usage, time.monotonic() - started, True)
        self.last_usage = usage
        if use_cache:
            self._cache_put(key, {"model": self.last_model, "decision": parsed})
        return parsed

    def diagnostic(self, infer=False):
        info = self.health()
        info["inference"] = {"status": "SKIPPED"}
        if not infer:
            return info
        if not self.local or self.model != "nexus-local":
            info["inference"] = {"status": "BLOCKED", "reason": "Use o alias nexus-local no gateway de loopback."}
            return info
        if not info.get("model_available"):
            return info
        started = time.monotonic()
        try:
            reply = self.chat_json("Reply only with a JSON object.",
                                   'Return the JSON object {"probe":"wdte"} and nothing else.',
                                   ["probe"], max_tokens=64, retry_schema=False, use_cache=False)
            if reply != {"probe": "wdte"}:
                raise SchemaError("Conteúdo inesperado para a sonda.")
            info["inference"] = {"status": "PASS", "model": self.last_model, "usage": self.last_usage,
                                 "latency_ms": round((time.monotonic() - started) * 1000)}
        except ProviderUnavailable as exc:
            info["inference"] = {"status": "DEGRADED", "reason": str(exc)}
        return info

    def embed(self, texts):
        """Optional embeddings. Returns list of vectors or None when unsupported."""
        if not self.configured() or self.breaker_open():
            return None
        model = os.getenv("WDTE_EMBED_MODEL", "").strip()
        if not model:
            return None
        try:
            result = self._post("/embeddings", {"model": model, "input": texts})
        except ProviderUnavailable:
            return None
        try:
            data = sorted(result["data"], key=lambda item: item["index"])
            self._account(model, result.get("usage", {}), 0.0, True)
            return [item["embedding"] for item in data]
        except (KeyError, TypeError, ValueError):
            return None


def _token_usage(response):
    usage = response.get("usage") if isinstance(response, dict) else None
    if not isinstance(usage, dict):
        return {}
    return {key: count for key in ("prompt_tokens", "completion_tokens", "total_tokens")
            if type(count := usage.get(key)) is int and count >= 0}


def _validate(value, required):
    if not isinstance(value, dict):
        raise SchemaError("resposta não é objeto JSON")
    missing = [key for key in required if key not in value]
    if missing:
        raise SchemaError("chaves ausentes: " + ", ".join(missing))
    return value


def usage_summary(days=1):
    """Aggregate token usage for the dashboard."""
    since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    with connection() as db:
        row = db.execute("""SELECT count(*) AS calls,
                                   coalesce(sum(prompt_tokens),0) AS prompt,
                                   coalesce(sum(completion_tokens),0) AS completion,
                                   coalesce(avg(latency_ms),0) AS latency,
                                   coalesce(sum(cached),0) AS cached
                            FROM ai_usage WHERE happened_at>=?""", (since,)).fetchone()
        by_model = [dict(r) for r in db.execute("""SELECT model,count(*) AS calls,
                          coalesce(sum(prompt_tokens),0) AS prompt,
                          coalesce(sum(completion_tokens),0) AS completion
                          FROM ai_usage WHERE happened_at>=? GROUP BY model ORDER BY calls DESC""", (since,))]
    total = row["prompt"] + row["completion"]
    return {"calls": row["calls"], "prompt_tokens": row["prompt"], "completion_tokens": row["completion"],
            "total_tokens": total, "avg_latency_ms": round(row["latency"], 1),
            "cache_hits": row["cached"], "by_model": by_model, "window_days": days}
