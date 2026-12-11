import json
import logging
import mimetypes
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from . import __version__, auth, competitive, jobs, service
from .ai import usage_summary
from .collect import MAX_IMPORT, collect, import_records, parse_import
from .db import dump
from .intelligence import analyze
from . import telegram

STATIC = Path(__file__).with_name("static")
COLLECT_SLOT = threading.Lock()
MAX_BODY = MAX_IMPORT + 8192
API_VERSION = __version__
LOG = logging.getLogger("wdte")


class HTTPError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def json_object(body):
    parsed = json.loads(body, parse_constant=lambda _: None)
    if not isinstance(parsed, dict):
        raise ValueError("O corpo deve ser um objeto JSON.")
    return parsed


def dispatch(method, url, body=b""):
    parsed = urlsplit(url)
    path = parsed.path.rstrip("/")
    params = parse_qs(parsed.query, max_num_fields=20)

    def param(name, default=""):
        return params.get(name, [default])[0]

    names = set(service.LISTS) | {"opportunities"}

    if method == "GET":
        if path == "/api/health":
            service.settings()
            return {"status": "ok", "version": API_VERSION}
        if path == "/api/diagnostics":
            from .diagnostics import database_integrity
            return {"integrity": database_integrity(), "dashboard_built": (STATIC / "index.html").is_file(),
                    "version": API_VERSION}
        if path == "/api/overview":
            return service.overview()
        if path == "/api/sources":
            return service.sources()
        if path == "/api/profile":
            return service.profile()
        if path == "/api/settings":
            return service.settings()
        if path == "/api/ai/usage":
            return usage_summary(int(param("days", 1)))
        if path == "/api/ai/health":
            from .ai import Client
            return Client().health()
        if path == "/api/jobs":
            return {"pending": jobs.pending_count(), "items": jobs.list_tasks(int(param("limit", 50)))}
        if path == "/api/deliveries":
            return telegram.deliveries(int(param("limit", 50)))
        if path == "/api/queue":
            return {"pending": jobs.pending_count(), "items": jobs.list_tasks(20)}
        if path == "/api/competitive":
            return competitive.summary()
        match = re.fullmatch(r"/api/competitive/(\d+)", path)
        if match:
            return competitive.dossier(int(match[1]))
        if path == "/api/search":
            q = param("q")
            if len(q.strip()) < 2:
                return {"opportunities": [], "problems": []}
            return {kind: service.query_page(kind, q=q, size=8, origin="REAL")["items"]
                    for kind in ("opportunities", "problems")}
        if path.startswith("/api/") and path[5:] in names:
            return service.query_page(path[5:], q=param("q"), origin=param("origin"), page=int(param("page", 1)),
                                      size=int(param("size", 20)), minimum=int(param("min_score", 0)),
                                      favorite=param("favorite") == "1", selected=param("selected") == "1")
        match = re.fullmatch(r"/api/(opportunities|reports)/(\d+)(/plan)?", path)
        if match:
            kind, value, export = match.groups()
            key = int(value)
            if kind == "reports" and not export:
                return service.get_report(key)
            if kind == "opportunities":
                return service.export_plan(key) if export else service.opportunity(key, int(param("evidence_page", 1)))
    if method in {"POST", "PUT"}:
        if path == "/api/import" and method == "POST":
            records = parse_import(body, param("format"))
            return import_records(records, source=param("source", "import"))
        data = json_object(body) if body else {}
        if path == "/api/profile" and method == "PUT":
            return service.profile(data)
        if path == "/api/settings" and method == "PUT":
            return service.settings(data)
        match = re.fullmatch(r"/api/sources/([a-z-]+)", path)
        if match and method == "PUT":
            return service.configure_source(match[1], data)
        if path == "/api/collect" and method == "POST":
            source = data.get("source")
            if source is not None and (not isinstance(source, str) or not re.fullmatch(r"[a-z-]{2,45}", source)):
                raise ValueError("Fonte inválida.")
            if param("wait") == "1":
                # Synchronous path kept for CLI parity and tests; the dashboard uses the queue.
                if not COLLECT_SLOT.acquire(blocking=False):
                    raise HTTPError(409, "Já existe uma coleta solicitada pelo dashboard.")
                try:
                    return collect(source)
                finally:
                    COLLECT_SLOT.release()
            return {"queued": jobs.enqueue("collect", {"source": source}), "kind": "collect"}
        if path == "/api/analyze" and method == "POST":
            if param("wait") == "1":
                return analyze()
            return {"queued": jobs.enqueue("analyze", {}), "kind": "analyze"}
        if path == "/api/queue/drain" and method == "POST":
            return {"processed": jobs.run_next(int(data.get("limit", 4)))}
        match = re.fullmatch(r"/api/jobs/(\d+)/cancel", path)
        if match and method == "POST":
            if not jobs.cancel(int(match[1])):
                raise HTTPError(409, "Somente tarefas pendentes podem ser canceladas.")
            return {"cancelled": True}
        if path == "/api/reports" and method == "POST":
            return service.report(data.get("period", "weekly"))
        match = re.fullmatch(r"/api/opportunities/(\d+)/(favorite|selected|competitors|assessments)", path)
        if match:
            key, field = int(match[1]), match[2]
            if field == "competitors" and method == "POST":
                return service.competitor(key, data)
            if field == "assessments" and method == "POST":
                return service.assess(key, data)
            if field in {"favorite", "selected"} and method == "PUT":
                return service.set_flag(key, field, data.get("value"))
    raise HTTPError(404, "Rota desconhecida.")


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 24

    def __init__(self, address, handler):
        self.slots = threading.BoundedSemaphore(16)
        super().__init__(address, handler)

    def process_request(self, request, client_address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()


class Handler(BaseHTTPRequestHandler):
    server_version = "WDTE"
    sys_version = ""
    timeout = 12

    def log_message(self, fmt, *args):
        pass

    def respond(self, code, body, content_type, *, filename=None):
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
                         "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(body)

    def handle_request(self):
        try:
            port = self.server.server_address[1]
            host = self.headers.get("Host", "")
            allowed = {f"127.0.0.1:{port}", f"localhost:{port}"}
            if host not in allowed:
                raise HTTPError(403, "Host inválido. Use o endereço local informado pela CLI.")
            origin = self.headers.get("Origin")
            if origin and origin != f"http://{host}":
                raise HTTPError(403, "Origem inválida.")
            if auth.required(self.server.server_address[0]):
                if not auth.verify(self.headers.get("Authorization")):
                    raise HTTPError(401, "Token de operador obrigatório.")
            if self.headers.get("Sec-Fetch-Site") in {"cross-site", "same-site"} and self.command != "GET":
                raise HTTPError(403, "Requisição externa recusada.")
            path = urlsplit(self.path).path
            if not path.startswith("/api/") and self.command == "GET":
                if path == "/" or not Path(path).suffix:
                    path = "/index.html"
                target = (STATIC / path.lstrip("/")).resolve()
                if not target.is_relative_to(STATIC.resolve()) or not target.is_file():
                    if path == "/index.html":
                        raise HTTPError(503, "Dashboard ausente. Execute scripts/install.sh.")
                    raise HTTPError(404, "Arquivo inexistente.")
                content_type = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
                if target.suffix in {".html", ".js", ".css"}:
                    content_type += "; charset=utf-8"
                self.respond(200, target.read_bytes(), content_type)
                return
            data = b""
            if self.command in {"POST", "PUT"}:
                if self.headers.get("Transfer-Encoding"):
                    raise HTTPError(400, "Transfer-Encoding não suportado.")
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 <= size <= MAX_BODY:
                    raise HTTPError(413, "Corpo acima do limite.")
                content_type = self.headers.get_content_type()
                if path == "/api/import":
                    accepted = {"application/json", "text/csv", "application/octet-stream"}
                else:
                    accepted = {"application/json"}
                if content_type not in accepted:
                    raise HTTPError(415, "Tipo de conteúdo inválido.")
                data = self.rfile.read(size)
                if len(data) != size:
                    raise HTTPError(400, "Corpo incompleto.")
            result = dispatch(self.command, self.path, data)
            if isinstance(result, str):
                self.respond(200, result.encode(), "text/markdown; charset=utf-8", filename="wdte-plano.md")
            else:
                self.respond(200, dump(result).encode(), "application/json; charset=utf-8")
            return
        except HTTPError as exc:
            status, message = exc.status, str(exc)
        except LookupError as exc:
            status, message = 404, str(exc)
        except (ValueError, RecursionError) as exc:
            status, message = 400, str(exc)
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            return
        except Exception:
            LOG.exception("api.unhandled")
            status, message = 500, "Falha interna. Consulte os logs do processo."
        try:
            self.respond(status, dump({"error": message}).encode(), "application/json; charset=utf-8")
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            pass

    do_GET = handle_request
    do_POST = handle_request
    do_PUT = handle_request


def serve(port):
    with Server(("127.0.0.1", port), Handler) as server:
        print(f"WDTE 3.0 • http://127.0.0.1:{server.server_address[1]}", flush=True)
        server.serve_forever()
