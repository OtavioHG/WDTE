import gzip
import io
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from wdte import service, telegram
from wdte.api import HTTPError, Handler, dispatch
from wdte.collect import collect_one, import_records, parse_import
from wdte.db import connection, db_path, init, now
from wdte.demo import seed
from wdte.intelligence import ChatAnalyzer, RulesAnalyzer, WEIGHTS, analyze, priority
from wdte.network import MAX_RESPONSE, NetworkError, public_peer, request
from wdte.storage import copy_database, verify


def record(key, title="Controle de faturas", body="Eu pagaria por uma ferramenta de conciliação de faturas.", **fields):
    return dict(id=str(key), url=f"https://example.org/{key}", title=title, body=body, **fields)


def transport(method, path, data=None, *, headers=None, content_type="application/json"):
    """Exercise the actual HTTP handler using in-memory byte streams."""
    raw = b"" if data is None else json.dumps(data).encode()
    fields = {"Host": "127.0.0.1:8765", "Content-Type": content_type, "Content-Length": str(len(raw)), **(headers or {})}
    request_bytes = (f"{method} {path} HTTP/1.1\r\n" + "".join(f"{k}: {v}\r\n" for k, v in fields.items()) + "\r\n").encode() + raw
    output = io.BytesIO()

    class MemoryHandler(Handler):
        def setup(self):
            self.rfile = io.BytesIO(request_bytes)
            self.wfile = output

        def finish(self):
            pass

    MemoryHandler(None, ("127.0.0.1", 12345), SimpleNamespace(server_address=("127.0.0.1", 8765)))
    header, _, body = output.getvalue().partition(b"\r\n\r\n")
    return int(header.split()[1]), header, body


class WDTECase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        environment = patch.dict(os.environ, {"WDTE_DB": str(Path(self.tmp.name) / "app.sqlite")}, clear=False)
        environment.start()
        self.addCleanup(environment.stop)
        for name in list(os.environ):
            if name.startswith("WDTE_") and name != "WDTE_DB":
                os.environ.pop(name)
        init()

    def opportunity(self):
        self.assertEqual(import_records([record("one")])["inserted"], 1)
        self.assertEqual(analyze()["problems"], 1)
        return service.query_page("opportunities")["items"][0]

    def test_migration_from_v1_and_initialization_is_idempotent(self):
        path = Path(self.tmp.name) / "v1.sqlite"
        with closing(sqlite3.connect(path, isolation_level=None)) as db:
            db.executescript(Path("wdte/001.sql").read_text() + "\nPRAGMA user_version=1;")
            db.execute("INSERT INTO sources(id,label,kind) VALUES('local','Legado','manual')")
        with patch.dict(os.environ, {"WDTE_DB": str(path)}):
            init()
            init()
            with connection() as db:
                self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 3)
                self.assertEqual(db.execute("SELECT label FROM sources WHERE id='local'").fetchone()[0], "Legado")

    def test_assessments_require_provenance_and_recompute_score(self):
        item = self.opportunity()
        with self.assertRaises(ValueError):
            service.assess(item["id"], {"criterion": "competicao", "points": 11, "reason": "Observação", "url": "https://example.org/"})
        revised = service.assess(item["id"], {"criterion": "competicao", "points": 8, "reason": "Planilha de comparação", "url": "https://example.org/"})
        self.assertEqual(revised["score"], item["score"] + 8)
        self.assertEqual(revised["confidence"], item["confidence"])
        self.assertEqual(revised["detail"]["score_breakdown"]["competicao"]["url"], "https://example.org/")
        self.assertIn("Planilha de comparação", service.export_plan(item["id"]))

    def test_signals_bilingual(self):
        cases = {"Why doesn't this exist?": "lacuna", "I wish there was an app for editing": "lacuna",
                 "Is there a tool that finds duplicates?": "busca", "I would pay for it": "pagamento",
                 "There must be a better way.": "lacuna", "Estou procurando um sistema que exporte": "busca",
                 "Não existe uma ferramenta para isso": "lacuna", "Esse aplicativo é muito ruim": "reclamação",
                 "Eu pagaria por uma solução": "pagamento"}
        for sentence, expected in cases.items():
            with self.subTest(sentence=sentence):
                self.assertEqual(RulesAnalyzer().detect("", sentence).kind, expected)
        self.assertIsNone(RulesAnalyzer().detect("Produto lançado", "Versão 2 publicada."))

    def test_deduplication_batch_and_origin_isolation(self):
        example = record("template")
        self.assertEqual(import_records([example, {**example, "id": "duplicate"}])["inserted"], 1)
        self.assertEqual(import_records([example], source="demo", mock=True)["inserted"], 1)
        with patch.dict(os.environ, {"WDTE_BATCH": "1"}):
            self.assertEqual(analyze()["scanned"], 1)
            self.assertEqual(analyze()["scanned"], 1)
            self.assertEqual(analyze()["scanned"], 0)
        row = service.query_page("opportunities", origin="MOCK")["items"][0]
        self.assertEqual(row["confidence"], 0)
        self.assertEqual(service.query_page("opportunities", origin="IMPORT")["total"], 1)

    def test_clusters_links_and_score_boundaries(self):
        cases = [record("1", "Backup restore files for developers", "I wish there was an app to test backup restore files."),
                 record("2", "Backup restore files for developer teams", "Is there a tool that checks backup restore files?")]
        import_records(cases)
        self.assertEqual(analyze()["opportunities"], 1)
        row = service.opportunity(1)
        self.assertEqual(row["frequency"], 2)
        self.assertEqual(len(row["evidence"]), 2)
        breakdown = row["detail"]["score_breakdown"]
        self.assertEqual(sum(WEIGHTS.values()), 100)
        self.assertEqual(row["score"], sum(value["points"] for value in breakdown.values()))
        for value in breakdown.values():
            self.assertGreaterEqual(value["points"], 0)
            self.assertLessEqual(value["points"], value["max"])
        self.assertEqual([priority(i) for i in (0, 39, 40, 59, 60, 74, 75, 89, 90, 100)],
                         ["Baixa prioridade"]*2 + ["Investigar"]*2 + ["Promissora"]*2 + ["Alta prioridade"]*2 + ["Excepcional"]*2)

    def test_generic_solicitation_does_not_merge_distinct_needs(self):
        import_records([record("1", "Workflow backup restore files",
                               "I would pay for a tool to automate backup restore files every week; scenario 1."),
                        record("2", "Workflow subscription calendar",
                               "I would pay for a tool to automate subscription calendar every week; scenario 2.")])
        self.assertEqual(analyze()["opportunities"], 2)

    def test_recent_valid_publication_counts_and_unknown_dates(self):
        import_records([record("1", published_at=now()),
                        record("2", body="Eu pagaria por uma ferramenta de conciliação de faturas com alertas.", published_at="invalid")])
        analyze()
        trend = service.query_page("trends")["items"][0]
        self.assertEqual(trend["current_count"], 1)
        self.assertEqual(trend["previous_count"], 0)

    def test_hackernews_connector_incremental_and_monitor(self):
        def fixture(url):
            if url.endswith("askstories.json"):
                return [123]
            return {"id": 123, "type": "story", "title": "Backup de arquivos",
                    "text": "Não existe uma ferramenta para verificar backups.", "time": 1760000000}
        with patch("wdte.collect.get_json", side_effect=fixture) as remote:
            self.assertEqual(collect_one("hackernews")["inserted"], 1)
            self.assertEqual(collect_one("hackernews")["fetched"], 0)
            self.assertEqual(remote.call_count, 3)
        analyze()
        self.assertEqual(service.query_page("opportunities", origin="LIVE")["total"], 1)
        with patch("wdte.collect.get_json", side_effect=NetworkError("bloqueio", "BLOCKED")):
            self.assertEqual(collect_one("hackernews")["status"], "BLOCKED")
        statuses = [r["status"] for r in service.query_page("runs")["items"]]
        self.assertEqual(statuses, ["BLOCKED", "LIVE", "LIVE"])

    def test_github_issues_skips_pull_requests_and_keeps_checkpoint(self):
        items = [{"id": 4, "html_url": "https://github.com/a/b/issues/4", "title": "Feature request",
                  "body": "I would pay for an export tool", "created_at": "2026-12-01T00:00:00Z",
                  "updated_at": "2026-12-07T00:00:00Z"},
                 {"id": 5, "pull_request": {}, "updated_at": "2026-12-08T00:00:00Z"}]
        with patch.dict(os.environ, {"WDTE_GITHUB_REPOS": "a/b"}), patch("wdte.collect.get_json", side_effect=[items, []]) as get:
            self.assertEqual(collect_one("github")["inserted"], 1)
            collect_one("github")
            self.assertIn("2026-12-08", get.call_args.args[0])

    def test_other_api_connector_contracts_with_fixtures(self):
        http = "https://example.org"
        fixtures = {
            "github-discussions": {"data": {"repository": {"discussions": {
                "nodes": [{"id": "d", "url": http + "/d", "title": "Feature request discussions", "bodyText": "",
                           "createdAt": "2026-12-01T00:00:00Z"}], "pageInfo": {"hasNextPage": False}}}}},
            "reddit": {"data": {"children": [{"data": {"name": "t3_aa", "permalink": "/r/test/comments/aa",
                                                         "title": "Feature request reddit", "selftext": ""}}]}},
            "producthunt": {"data": {"posts": {"nodes": [{"id": 51, "url": http + "/p", "name": "Feature request product",
                                                           "createdAt": "2026-12-08T00:00:00Z"}],
                                                "pageInfo": {"hasNextPage": False}}}},
            "stackoverflow": {"items": [{"question_id": 90, "link": http + "/s", "title": "Feature request stack",
                                           "creation_date": 1760000050}], "has_more": False},
        }
        service.configure_source("stackoverflow", {"query": "feature request"})
        env = {"WDTE_GITHUB_REPOS": "a/b", "GITHUB_TOKEN": "test", "WDTE_REDDIT_SUBREDDITS": "test",
               "REDDIT_ACCESS_TOKEN": "test", "PRODUCT_HUNT_TOKEN": "test", "WDTE_PRODUCT_HUNT_AUTHORIZED": "1"}
        with patch.dict(os.environ, env):
            for source, fixture in fixtures.items():
                with self.subTest(source=source), patch("wdte.collect.get_json", return_value=fixture):
                    self.assertEqual(collect_one(source)["inserted"], 1)
                    self.assertEqual(collect_one(source)["inserted"], 0)

    def test_rss_etag_incremental_and_rejection(self):
        service.configure_source("rss", {"url": "https://example.org/rss"})
        xml = b"<rss><channel><item><title>Is there a tool for exports?</title><link>/item</link></item></channel></rss>"
        with patch("wdte.collect.request", side_effect=[(200, {"etag": '"v1"'}, xml), (304, {}, b"")]) as fetch:
            self.assertEqual(collect_one("rss")["inserted"], 1)
            self.assertEqual(collect_one("rss")["inserted"], 0)
            self.assertEqual(fetch.call_args.kwargs["headers"], {"If-None-Match": '"v1"'})
        with patch("wdte.collect.request", return_value=(200, {}, b"<!DOCTYPE rss><rss/>")):
            self.assertEqual(collect_one("rss")["status"], "BLOCKED")

    def test_feed_public_resolution_and_gzip_bound(self):
        for address in ("127.0.0.2", "10.0.0.5", "::1", "169.254.10.1", "224.0.0.1"):
            with self.subTest(address=address), patch("wdte.network.socket.getaddrinfo",
                                                      return_value=[(0, 0, 0, "", (address, 443))]):
                with self.assertRaises(NetworkError):
                    public_peer("feed.example.org", 443)
        mock_response = SimpleNamespace(status=200, read=lambda n: gzip.compress(b"x" * (MAX_RESPONSE + 1)),
                                        getheaders=lambda: [("Content-Encoding", "gzip")])
        with patch("wdte.network.http.client.HTTPSConnection") as conn:
            conn.return_value.getresponse.return_value = mock_response
            with self.assertRaisesRegex(NetworkError, "descompactada"):
                request("https://example.org")

    def test_input_validation_sanitization_and_sql_parameters(self):
        results = import_records([
            record("good", "Preciso de uma ferramenta", '<script>alert(1)</script><p>Fluxo de backup.</p>'),
            {**record("bad"), "url": "javascript:alert(1)"},
        ])
        self.assertEqual(results["rejected"], 1)
        with connection() as db:
            self.assertEqual(db.execute("SELECT body FROM raw_documents").fetchone()[0], "Fluxo de backup.")
        self.assertEqual(service.query_page("opportunities", q="' OR 1=1 --")["total"], 0)
        self.assertEqual(parse_import(b"title,body,url\nA,B,https://example.org", "csv")[0]["title"], "A")
        with self.assertRaises(ValueError):
            import_records({"bad": True})

    def test_profile_favorite_project_competitor_and_exports(self):
        item = self.opportunity()
        key = item["id"]
        found = service.profile({"budget": 0, "hours": 5, "experience": "intermediário",
                                 "difficulty": "média", "skills": ["automação"],
                                 "technologies": ["Python", "SQLite"], "interests": ["engenharia de dados"]})
        self.assertIn("automação", found["skills"])
        service.set_flag(key, "favorite", True)
        service.set_flag(key, "selected", True)
        detailed = service.competitor(key, {"name": "Exemplo", "url": "https://example.org", "price": "", "notes": "Evidência de lacuna"})
        self.assertTrue(detailed["detail"]["fit"]["executavel"])
        self.assertTrue(detailed["detail"]["fit"]["interesse"])
        self.assertEqual(service.query_page("opportunities", favorite=True, selected=True)["total"], 1)
        self.assertIn("Plano de MVP", service.export_plan(key))
        self.assertIn("https://example.org", service.export_plan(key))
        report = service.report()
        self.assertEqual(service.get_report(report["id"])["body"], report["body"])

    def test_http_handler_headers_and_mutations(self):
        self.opportunity()
        status, headers, body = transport("GET", "/api/opportunities?size=1")
        self.assertEqual(status, 200)
        self.assertIn(b"Content-Security-Policy", headers)
        self.assertEqual(json.loads(body)["total"], 1)
        self.assertEqual(transport("PUT", "/api/opportunities/1/favorite", {"value": True})[0], 200)
        self.assertEqual(transport("POST", "/api/reports", {}, headers={"Origin": "https://example.org"})[0], 403)
        self.assertEqual(transport("GET", "/api/overview", headers={"Host": "evil.local:8765"})[0], 403)
        self.assertEqual(transport("POST", "/api/analyze", {}, content_type="text/plain")[0], 415)
        self.assertEqual(transport("GET", "/api/opportunities?size=10000")[0], 400)
        self.assertEqual(transport("GET", "/api/opportunities/1/plan")[0], 200)
        with self.assertRaises(HTTPError):
            dispatch("GET", "/api/non-existent")

    def test_concurrent_analysis_is_idempotent(self):
        import_records([record("one")])
        with ThreadPoolExecutor(max_workers=3) as pool:
            batches = list(pool.map(lambda _: analyze(), range(3)))
        self.assertEqual(sum(item["scanned"] for item in batches), 1)
        self.assertEqual(service.query_page("opportunities")["total"], 1)

    def test_backup_restore_and_cli(self):
        self.opportunity()
        copy = Path(self.tmp.name) / "copy.sqlite"
        restored = Path(self.tmp.name) / "new.sqlite"
        copy_database(db_path(), copy)
        verify(copy)
        with closing(sqlite3.connect(copy)) as snapshot:
            self.assertEqual(snapshot.execute("PRAGMA journal_mode").fetchone()[0], "delete")
        self.assertFalse(copy.with_name(copy.name + "-wal").exists())
        result = subprocess.run([sys.executable, "-m", "wdte", "restore", str(copy)],
                                env={**os.environ, "WDTE_DB": str(restored)}, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        with patch.dict(os.environ, {"WDTE_DB": str(restored)}):
            self.assertEqual(service.query_page("opportunities")["total"], 1)
        with self.assertRaises(ValueError):
            copy_database(db_path(), copy)

    def test_llm_output_must_be_extractive_and_cannot_claim_payment(self):
        model = ChatAnalyzer("http://127.0.0.1:11434/v1/chat/completions", "fixture", local=True)
        data = "Exports automatically drop the last invoice row."
        def decision(excerpt, kind):
            return {"choices": [{"message": {"content": json.dumps({"kind": kind, "excerpt": excerpt})}}]}
        with patch("wdte.intelligence.get_json", return_value=decision("invented quote not present here", "lacuna")):
            self.assertIsNone(model.detect("", data))
        with patch("wdte.intelligence.get_json", return_value=decision(data, "pagamento")):
            self.assertIsNone(model.detect("", data))
        with patch("wdte.intelligence.get_json", return_value=decision(data, "reclamação")):
            self.assertFalse(model.detect("", data).payment)
        import_records([record("model-test", "Exports", data)])
        with patch("wdte.intelligence.get_json", side_effect=NetworkError("offline")):
            self.assertEqual(analyze(model)["scanned"], 0)
        self.assertEqual(service.overview()["pending"], 1)

    def test_telegram_filters_origin_and_deduplicates_delivery(self):
        seed()
        analyze()
        self.assertNotIn("Conciliação", telegram.reply("/top"))
        self.assertIn("/search", telegram.reply("/help"))
        with patch("wdte.telegram.send") as send:
            self.assertTrue(telegram.notify_once("test", "Teste"))
            self.assertFalse(telegram.notify_once("test", "Teste"))
            send.assert_called_once()

    def test_worker_cycle_updates_state_and_analyzes_queue(self):
        from wdte.worker import cycle
        import_records([record("pending")])
        service.settings({"interval_minutes": 5, "telegram_enabled": False})
        with patch("wdte.worker.collect", return_value=[{"source": "hackernews", "status": "DEGRADED"}]):
            configured = cycle(once=True)
        self.assertEqual(configured["worker_status"], "DEGRADED")
        self.assertTrue(configured["last_run"])
        self.assertEqual(service.overview()["pending"], 0)
        self.assertEqual(service.query_page("opportunities")["total"], 1)

    def test_demo_and_archived_sample(self):
        result = import_records(parse_import(Path("examples/hackernews-public.json").read_bytes(), "json"), source="hackernews")
        self.assertEqual(result["inserted"], 2)
        seed()
        analyze()
        self.assertEqual(service.query_page("opportunities", origin="IMPORT")["total"], 2)
        self.assertGreater(service.query_page("opportunities", origin="MOCK")["total"], 0)
        self.assertEqual(service.query_page("opportunities", origin="LIVE")["total"], 0)


if __name__ == "__main__":
    unittest.main()
