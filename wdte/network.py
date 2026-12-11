"""Bounded HTTPS transport. Custom feed requests use a validated, pinned peer."""
import gzip
import hashlib
import http.client
import io
import ipaddress
import json
import socket
import ssl
import threading
import time
from collections import OrderedDict
from contextvars import ContextVar
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit

MAX_RESPONSE = 2_000_000
_CONTEXT = ssl.create_default_context()
_lock = threading.Lock()
_next = {}
_host_locks = {}
_cooldowns = {}
_etag_cache = OrderedDict()
last_http_status = ContextVar("last_http_status", default=None)


class NetworkError(ValueError):
    def __init__(self, message, status="DEGRADED", *, http_status=None, retry_at=None, reason=None):
        super().__init__(message)
        self.status = status
        self.http_status = http_status
        self.retry_at = retry_at
        self.reason = reason


def http_error(response):
    code = response.status
    retry_after = response.getheader("Retry-After", "")
    remaining = response.getheader("X-RateLimit-Remaining")
    reset = response.getheader("X-RateLimit-Reset", "")
    relative_reset = response.getheader("X-Rate-Limit-Reset", "")
    clock = time.time()
    resume = []
    if retry_after:
        try:
            resume.append(clock + int(retry_after) if retry_after.isdigit()
                          else parsedate_to_datetime(retry_after).timestamp())
        except (ValueError, TypeError, AttributeError, OverflowError):
            pass
    if remaining == "0" and reset.isdigit() and len(reset) <= 12:
        seconds = int(reset)
        resume.append(seconds if seconds > 1_000_000_000 else clock + seconds)
    if code == 429 and relative_reset.isdigit() and len(relative_reset) <= 6:
        resume.append(clock + int(relative_reset))
    rate_message = False
    if code == 403 and not resume:
        body = response.read(4096)
        rate_message = b"rate limit" in body.lower() or b"abuse detection" in body.lower()
    if code == 429 or (code == 403 and (remaining == "0" or retry_after or rate_message)):
        retry_at = max([clock + 1, *resume]) if resume else clock + 60
        return NetworkError(f"Limite de requisições (HTTP {code}).", "RATE_LIMITED",
                            http_status=code, retry_at=retry_at, reason="RATE_LIMIT")
    if code == 401:
        status, cause = "AUTH_REQUIRED", "Autenticação recusada"
    elif code in {403, 451} or 300 <= code < 400:
        status, cause = "BLOCKED", "Acesso proibido" if code == 403 else "Acesso restrito"
    elif code >= 500:
        status, cause = "UNAVAILABLE", "Falha temporária da origem"
    else:
        status, cause = "DEGRADED", "Resposta inesperada da origem"
    return NetworkError(f"{cause} (HTTP {code}).", status, http_status=code)


def public_peer(host, port):
    addresses = [row[4][0] for row in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)]
    peers = [ipaddress.ip_address(ip) for ip in addresses]
    if not peers or any(not ip.is_global or ip.is_multicast for ip in peers):
        raise NetworkError("Endereço de feed fora da internet pública.", "BLOCKED")
    return addresses[0]


class PinnedHTTPS(http.client.HTTPSConnection):
    def __init__(self, host, peer, timeout):
        super().__init__(host, timeout=timeout, context=_CONTEXT)
        self.peer = peer

    def connect(self):
        raw = socket.create_connection((self.peer, self.port), self.timeout)
        try:
            self.sock = _CONTEXT.wrap_socket(raw, server_hostname=self.host)
        except BaseException:
            raw.close()
            raise


def feed_url(url):
    parsed = urlsplit(url)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
            or parsed.password is not None or parsed.port not in (None, 443) or parsed.fragment):
        raise ValueError("Use uma URL HTTPS pública, sem credenciais, fragmento ou porta customizada.")
    if len(url) > 1200 or any(ord(c) < 33 or ord(c) > 126 for c in url):
        raise ValueError("URL inválida ou muito longa.")
    return parsed


def request(url, *, headers=None, payload=None, custom=False, retries=2, method=None, local=False, timeout=8):
    last_http_status.set(None)
    if local:
        parsed = urlsplit(url)
        if (parsed.scheme != "http" or parsed.hostname != "127.0.0.1" or not parsed.port
                or parsed.username is not None or parsed.fragment or parsed.query):
            raise ValueError("O modelo HTTP local deve apontar para 127.0.0.1 e informar a porta.")
    else:
        parsed = feed_url(url)
    host = parsed.hostname
    authority = (host, parsed.port)
    with _lock:
        host_lock = _host_locks.setdefault(authority, threading.Lock())
    with host_lock:
        cooldown = _cooldowns.get(authority)
        if cooldown and cooldown.retry_at > time.time():
            raise NetworkError(str(cooldown), cooldown.status, http_status=cooldown.http_status,
                               retry_at=cooldown.retry_at, reason=cooldown.reason)
        return _request(parsed, authority, headers, payload, custom, retries, method, local, timeout)


def _request(parsed, authority, headers, payload, custom, retries, method, local, timeout):
    host = parsed.hostname
    for attempt in range(retries + 1):
        moment = time.monotonic()
        slot = max(moment, _next.get(authority, moment))
        _next[authority] = slot + 0.25
        time.sleep(max(0, slot - moment))
        conn = None
        delay = 0.5 * 2 ** attempt
        try:
            conn = (PinnedHTTPS(host, public_peer(host, 443), timeout) if custom
                    else http.client.HTTPConnection(host, parsed.port, timeout=timeout) if local
                    else http.client.HTTPSConnection(host, timeout=timeout, context=_CONTEXT))
            path = parsed.path or "/"
            if parsed.query:
                path += "?" + parsed.query
            conn.request(method or ("POST" if payload is not None else "GET"), path, body=payload,
                         headers={"User-Agent": "WDTE/3.0 (opportunity research)",
                                  "Accept-Encoding": "identity", **(headers or {})})
            response = conn.getresponse()
            last_http_status.set(response.status)
            if response.status in {200, 304}:
                body = response.read(MAX_RESPONSE + 1)
                if len(body) > MAX_RESPONSE:
                    raise NetworkError("Resposta excede 2 MB.")
                response_headers = {k.lower(): v for k, v in response.getheaders()}
                if body and (response_headers.get("content-encoding") == "gzip" or body.startswith(b"\x1f\x8b")):
                    try:
                        with gzip.GzipFile(fileobj=io.BytesIO(body)) as compressed:
                            body = compressed.read(MAX_RESPONSE + 1)
                    except (OSError, EOFError):
                        raise NetworkError("Gzip de origem inválido.") from None
                    if len(body) > MAX_RESPONSE:
                        raise NetworkError("Resposta descompactada excede 2 MB.")
                return response.status, response_headers, body
            error = http_error(response)
            if error.retry_at:
                _cooldowns[authority] = error
            if response.status < 500:
                raise error
        except socket.gaierror:
            raise NetworkError("Falha de resolução DNS.", "UNAVAILABLE", reason="DNS") from None
        except ssl.SSLError:
            raise NetworkError("Falha TLS na origem.") from None
        except TimeoutError:
            error = NetworkError("Tempo limite de conexão ou leitura excedido.", "UNAVAILABLE", reason="TIMEOUT")
        except PermissionError:
            raise NetworkError("Acesso de rede negado pelo ambiente.", "BLOCKED", reason="PERMISSION") from None
        except ConnectionRefusedError:
            error = NetworkError("Conexão recusada pela origem.", "UNAVAILABLE", reason="CONNECTION_REFUSED")
        except http.client.HTTPException:
            error = NetworkError("Resposta HTTP inválida ou conexão encerrada pela origem.")
        except OSError:
            error = NetworkError("Falha de transporte na origem.")
        finally:
            if conn:
                conn.close()
        if attempt == retries or delay > 8:
            raise error
        time.sleep(delay)
    raise AssertionError("tentativas inválidas")


def get_json(url, *, payload=None, headers=None, retries=2, local=False, timeout=8, conditional=False):
    request_headers = {"Accept": "application/json", "Content-Type": "application/json", **(headers or {})}
    key = cached = None
    if conditional and payload is None:
        key = hashlib.sha256(json.dumps([url, request_headers], sort_keys=True).encode()).digest()
        with _lock:
            cached = _etag_cache.get(key)
        if cached:
            request_headers["If-None-Match"] = cached[0]
    status, received, body = request(url, payload=None if payload is None else json.dumps(payload).encode(),
                                     headers=request_headers, retries=retries, local=local, timeout=timeout)
    if status == 304 and cached:
        body = cached[1]
    try:
        result = json.loads(body)
    except (ValueError, RecursionError):
        raise NetworkError("Resposta JSON inválida.", http_status=status) from None
    if key and (etag := received.get("etag")) and status == 200:
        with _lock:
            _etag_cache[key] = (etag, body)
            _etag_cache.move_to_end(key)
            if len(_etag_cache) > 16:
                _etag_cache.popitem(last=False)
    return result
