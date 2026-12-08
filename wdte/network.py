"""Bounded HTTPS transport. Custom feed requests use a validated, pinned peer."""
import gzip
import http.client
import io
import ipaddress
import json
import socket
import ssl
import threading
import time
from urllib.parse import urlsplit

MAX_RESPONSE = 2_000_000
_CONTEXT = ssl.create_default_context()
_lock = threading.Lock()
_next = {}


class NetworkError(ValueError):
    def __init__(self, message, status="DEGRADED"):
        super().__init__(message)
        self.status = status


def public_peer(host, port):
    addresses = [row[4][0] for row in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)]
    peers = [ipaddress.ip_address(ip) for ip in addresses]
    if not peers or any(not ip.is_global or ip.is_multicast for ip in peers):
        raise NetworkError("Endereço de feed fora da internet pública.", "BLOCKED")
    return addresses[0]


class PinnedHTTPS(http.client.HTTPSConnection):
    def __init__(self, host, peer):
        super().__init__(host, timeout=8, context=_CONTEXT)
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


def request(url, *, headers=None, payload=None, custom=False, retries=2, method=None, local=False):
    if local:
        parsed = urlsplit(url)
        if (parsed.scheme != "http" or parsed.hostname != "127.0.0.1" or not parsed.port
                or parsed.username is not None or parsed.fragment or parsed.query):
            raise ValueError("O modelo HTTP local deve apontar para 127.0.0.1 e informar a porta.")
    else:
        parsed = feed_url(url)
    host = parsed.hostname
    for attempt in range(retries + 1):
        with _lock:
            moment = time.monotonic()
            slot = max(moment, _next.get(host, moment))
            _next[host] = slot + 0.25
        time.sleep(max(0, slot - moment))
        conn = None
        delay = 0.5 * 2 ** attempt
        try:
            conn = (PinnedHTTPS(host, public_peer(host, 443)) if custom
                    else http.client.HTTPConnection(host, parsed.port, timeout=8) if local
                    else http.client.HTTPSConnection(host, timeout=8, context=_CONTEXT))
            path = parsed.path or "/"
            if parsed.query:
                path += "?" + parsed.query
            conn.request(method or ("POST" if payload is not None else "GET"), path, body=payload,
                         headers={"User-Agent": "WDTE/2.0 (opportunity research)",
                                  "Accept-Encoding": "identity", **(headers or {})})
            response = conn.getresponse()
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
            if response.status in {401, 403, 451} or 300 <= response.status < 400:
                raise NetworkError(f"Acesso indisponível ({response.status}).", "BLOCKED")
            if response.status != 429 and response.status < 500:
                raise NetworkError(f"Resposta HTTP {response.status}.")
            error = NetworkError(f"Resposta temporária HTTP {response.status}.")
            retry_after = response.getheader("Retry-After", "")
            if retry_after.isdigit():
                delay = max(delay, int(retry_after))
            elif retry_after:
                from email.utils import parsedate_to_datetime
                try:
                    delay = max(delay, parsedate_to_datetime(retry_after).timestamp() - time.time())
                except (ValueError, TypeError, OverflowError):
                    pass
            if response.status == 429 and not retry_after:
                raise error
        except socket.gaierror:
            raise NetworkError("Falha de resolução DNS.") from None
        except (OSError, http.client.HTTPException):
            error = NetworkError("Falha de conexão HTTPS.")
        finally:
            if conn:
                conn.close()
        if attempt == retries or delay > 8:
            raise error
        time.sleep(delay)
    raise AssertionError("tentativas inválidas")


def get_json(url, *, payload=None, headers=None, retries=2, local=False):
    _, _, body = request(url, payload=None if payload is None else json.dumps(payload).encode(),
                         headers={"Accept": "application/json", "Content-Type": "application/json",
                                  **(headers or {})}, retries=retries, local=local)
    try:
        return json.loads(body)
    except (ValueError, RecursionError):
        raise NetworkError("Resposta JSON inválida.") from None
