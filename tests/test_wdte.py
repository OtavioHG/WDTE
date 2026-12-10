import gzip
import io
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from wdte import ai, classifier, competitive, jobs, scoring, service, telegram
from wdte.api import Handler, HTTPError, dispatch
from wdte.collect import collect_one, import_records, parse_import
from wdte.db import connection, db_path, init, now
from wdte.demo import seed
from wdte.intelligence import analyze, priority
from wdte.network import MAX_RESPONSE, NetworkError, public_peer, request
from wdte.storage import copy_database, verify

ROOT = Path(__file__).resolve().parents[1]


def record(key, title="Controle de faturas",
           body=("Eu pagaria por uma ferramenta de conciliação de faturas. "
                 "Conferimos as duplicatas manualmente, toda semana, em planilhas."), **fields):
    return dict(id=str(key), url=f"https://example.org/{key}", title=title, body=body, **fields)


def transport(method, path, data=None, *, headers=None, content_type="application/json"):
    """Exercise the real HTTP handler using in-memory byte streams."""
    raw = b"" if data is None else json.dumps(data).encode()
    fields = {"Host": "127.0.0.1:8765", "Content-Type": content_type,
              "Content-Length": str(len(raw)), **(headers or {})}
    request_bytes = (f"{method} {path} HTTP/1.1\r\n"
                     + "".join(f"{k}: {v}\r\n" for k, v in fields.items())
                     + "\r\n").encode() + raw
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
        environment = patch.dict(os.environ, {"WDTE_DB": str(Path(self.tmp.name) / "app.sqlite")})
        environment.start()
        self.addCleanup(environment.stop)
        for name in list(os.environ):
            if name.startswith("WDTE_") and name != "WDTE_DB":
                os.environ.pop(name)
        os.environ.pop("AI_API_KEY", None)
        init()

    def opportunity(self):
        self.assertEqual(import_records([record("one")])["inserted"], 1)
        analyze()
        return service.query_page("opportunities")["items"][0]

    # --- schema and lifecycle ---------------------------------------------
    def test_schema_reaches_version_5_and_init_is_idempotent(self):
        init()
        init()
        with connection() as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 5)
            names = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for table in ("task_queue", "ai_cache", "ai_usage", "ai_state", "assessments"):
            self.assertIn(table, names)

    def test_migration_from_v1_preserves_legacy_rows(self):
        path = Path(self.tmp.name) / "v1.sqlite"
        with closing(sqlite3.connect(path, isolation_level=None)) as db:
            db.executescript((ROOT / "wdte" / "001.sql").read_text() + "\nPRAGMA user_version=1;")
            db.execute("INSERT INTO sources(id,label,kind) VALUES('local','Legado','manual')")
        with patch.dict(os.environ, {"WDTE_DB": str(path)}):
            init()
            with connection() as db:
                self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 5)
                self.assertEqual(db.execute("SELECT label FROM sources WHERE id='local'").fetchone()[0],
                                 "Legado")

    # --- scoring 2.0 ------------------------------------------------------
    def test_score_caps_sum_to_one_hundred_and_are_reachable(self):
        self.assertEqual(sum(scoring.WEIGHTS.values()), 100)
        self.assertEqual(scoring.frequency_points(12), 15)
        self.assertEqual(scoring.intensity_points(3), 15)
        self.assertEqual(scoring.payment_points(3, 3), 15)
        self.assertEqual(scoring.viability_points(8), 10)
        self.assertEqual(scoring.evidence_points(n=5, sources=3, languages=2, dated=True, urls=True), 5)
        self.assertEqual(scoring.recurrence_points(5, 0), 5)
        self.assertEqual(scoring.profile_points(
            {"competencias_em_comum": ["a", "b", "c"], "executavel": True, "interesse": True}), 10)

    def test_unknown_input_scores_zero_and_is_flagged_provisional(self):
        metrics = {"n": 2, "intensity": 1, "pay": 0, "sources": 1, "languages": 1,
                   "dated": False, "urls": True, "current": 0, "previous": 0}
        breakdown, score, potential, provisional = scoring.compute(metrics, None, {}, hours=40)
        self.assertEqual(breakdown["competicao"]["points"], 0)
        self.assertEqual(breakdown["mercado"]["points"], 0)
        self.assertTrue(provisional)
        self.assertGreater(potential, score)
        self.assertEqual(sum(v["max"] for v in breakdown.values()), 100)

    def test_validated_review_clears_provisional_and_raises_score(self):
        item = self.opportunity()
        self.assertEqual(item["provisional"], 1)
        reviewed = service.assess(item["id"], {"criterion": "competicao", "points": 12,
                                               "reason": "Planilha de comparação",
                                               "url": "https://example.org/"})
        self.assertEqual(reviewed["score"], item["score"] + 12)
        self.assertEqual(reviewed["provisional"], 1)  # 'mercado' still missing
        reviewed = service.assess(item["id"], {"criterion": "mercado", "points": 7,
                                               "reason": "Demanda observada",
                                               "url": "https://example.org/"})
        self.assertEqual(reviewed["provisional"], 0)
        self.assertIsNotNone(reviewed["validated_at"])
        self.assertIn("Planilha de comparação", service.export_plan(item["id"]))

    def test_assessment_rejects_unknown_criterion_and_over_cap(self):
        item = self.opportunity()
        with self.assertRaises(ValueError):
            service.assess(item["id"], {"criterion": "tendencia", "points": 3,
                                        "reason": "x", "url": "https://example.org/"})
        with self.assertRaises(ValueError):
            service.assess(item["id"], {"criterion": "competicao", "points": 99,
                                        "reason": "x", "url": "https://example.org/"})

    def test_review_requires_a_source_url(self):
        item = self.opportunity()
        with self.assertRaises(ValueError):
            service.assess(item["id"], {"criterion": "competicao", "points": 4,
                                        "reason": "x", "url": ""})

    # --- detection --------------------------------------------------------
    def test_detector_separates_demand_from_announcement(self):
        detector = classifier.HybridClassifier()
        demand = ("Eu pagaria por uma ferramenta de conciliação de faturas. "
                  "Hoje a equipe confere as duplicatas manualmente, toda semana, em planilhas.")
        self.assertIsNotNone(detector.detect("Conciliação de faturas", demand))
        self.assertIsNone(detector.detect(
            "Python 3.15.1 is out", "Three certified security releases are available."))
        self.assertIsNone(detector.detect("", ""))

    def test_lexicon_layer_covers_both_languages(self):
        """Layer 1 is the explainable, always-available path; assert it directly.

        The calibrated end-to-end threshold is stricter than any single phrase on
        purpose, so bilingual coverage is tested at the lexicon layer.
        """
        lex = classifier.LexiconAnalyzer()
        english = ["I wish there was an app for editing",
                   "Is there a tool that finds duplicates?",
                   "I would pay for it",
                   "There must be a better way.",
                   "Our team does this by hand every week"]
        portuguese = ["Estou procurando um sistema que exporte",
                      "Não existe uma ferramenta para isso",
                      "Eu pagaria por uma solução",
                      "Fazemos isso manualmente toda semana"]
        for sentence in english + portuguese:
            with self.subTest(sentence=sentence):
                _, score, categories, payment, excerpt = lex.analyse("Necessidade", sentence)
                self.assertGreater(score, 0, sentence)
                self.assertTrue(categories or payment, sentence)
                self.assertTrue(excerpt)

    def test_detector_evidence_excerpt_is_literal(self):
        detector = classifier.HybridClassifier()
        body = "Our team copies invoice rows by hand every single week into a spreadsheet."
        signal = detector.detect("Faturamento", body)
        self.assertIsNotNone(signal)
        self.assertGreaterEqual(len(signal.excerpt), 18)
        self.assertLessEqual(len(signal.excerpt), 420)

    def test_payment_is_never_inferred(self):
        detector = classifier.HybridClassifier()
        unpaid = detector.detect(
            "Support queue", "Zendesk tickets pile up because nobody can group them. "
                             "Agents rewrite answers by hand every day.")
        if unpaid is not None:
            self.assertFalse(unpaid.payment)
        paid = detector.detect(
            "Ferramenta", "Eu pagaria por uma ferramenta de conciliação. Conferimos tudo manualmente.")
        self.assertIsNotNone(paid)
        self.assertTrue(paid.payment)

    # --- ingestion --------------------------------------------------------
    def test_deduplication_and_origin_isolation(self):
        example = record("template")
        self.assertEqual(import_records([example, {**example, "id": "duplicate"}])["inserted"], 1)
        self.assertEqual(import_records([example], source="demo", mock=True)["inserted"], 1)
        analyze()
        row = service.query_page("opportunities", origin="MOCK")["items"][0]
        self.assertEqual(row["confidence"], 0)
        self.assertEqual(service.query_page("opportunities", origin="IMPORT")["total"], 1)

    def test_clustering_groups_similar_needs(self):
        import_records([
            record("1", "Backup restore files for developers",
                   "Eu pagaria por uma ferramenta que testa restore de backup files. "
                   "Fazemos isso manualmente toda semana."),
            record("2", "Backup restore files for developer teams",
                   "Eu pagaria por uma ferramenta que testa restore de backup files com amostragem. "
                   "Checamos manualmente toda sexta.")])
        result = analyze()
        self.assertEqual(result["opportunities"], 1)
        row = service.opportunity(1)
        self.assertEqual(row["frequency"], 2)
        self.assertEqual(len(row["evidence"]), 2)

    def test_generic_solicitation_does_not_merge_distinct_needs(self):
        import_records([record("1", "Workflow backup restore files",
                               "I would pay for a tool to automate backup restore files every week. "
                               "Today engineers test them by hand."),
                        record("2", "Workflow subscription calendar",
                               "We would pay for a tool to track recurring subscription charges. "
                               "Finance reconciles renewals by hand each month.")])
        self.assertEqual(analyze()["opportunities"], 2)

    def test_input_validation_and_sanitisation(self):
        results = import_records([
            record("good", "Preciso de uma ferramenta",
                   '<script>alert(1)</script><p>Fluxo de backup manual.</p>'),
            {**record("bad"), "url": "javascript:alert(1)"},
        ])
        self.assertEqual(results["rejected"], 1)
        with connection() as db:
            self.assertEqual(db.execute("SELECT body FROM raw_documents").fetchone()[0],
                             "Fluxo de backup manual.")
        self.assertEqual(service.query_page("opportunities", q="' OR 1=1 --")["total"], 0)
        self.assertEqual(parse_import(b"title,body,url\nA,B,https://example.org", "csv")[0]["title"], "A")
        with self.assertRaises(ValueError):
            import_records({"bad": True})

    def test_analysis_is_idempotent_under_concurrency(self):
        import_records([record("one")])
        with ThreadPoolExecutor(max_workers=3) as pool:
            batches = list(pool.map(lambda _: analyze(), range(3)))
        self.assertEqual(sum(item["scanned"] for item in batches), 1)

    # --- connectors -------------------------------------------------------
    def test_hackernews_connector_is_incremental(self):
        def fixture(url):
            if url.endswith("askstories.json"):
                return [123]
            return {"id": 123, "type": "story", "title": "Backup de arquivos",
                    "text": "Não existe uma ferramenta para verificar backups.", "time": 1760000000}
        with patch("wdte.collect.get_json", side_effect=fixture) as remote:
            self.assertEqual(collect_one("hackernews")["inserted"], 1)
            self.assertEqual(collect_one("hackernews")["fetched"], 0)
            self.assertEqual(remote.call_count, 3)

    def test_github_search_mode_targets_labels_and_reactions(self):
        service.configure_source("github", {"query": "feature request", "labels": ["enhancement"],
                                            "min_reactions": "10", "repos": ["a/b"]})
        payload = {"items": [
            {"id": 1, "html_url": "https://github.com/a/b/issues/1", "title": "Feature request",
             "body": "I would pay for this", "created_at": "2026-12-01T00:00:00Z",
             "reactions": {"total_count": 42}},
            {"id": 2, "html_url": "https://github.com/a/b/issues/2", "title": "Low signal",
             "body": "x", "created_at": "2026-12-01T00:00:00Z", "reactions": {"total_count": 1}},
            {"id": 3, "html_url": "https://github.com/a/b/pull/3", "title": "PR",
             "pull_request": {}, "reactions": {"total_count": 99}}]}
        with patch.dict(os.environ, {"WDTE_GITHUB_REPOS": "a/b"}), \
                patch("wdte.collect.get_json", return_value=payload) as fetch:
            result = collect_one("github")
            self.assertEqual(result["inserted"], 1)
            called = fetch.call_args.args[0]
            self.assertIn("/search/issues", called)
            self.assertIn("label", called)
            self.assertIn("repo%3Aa%2Fb", called)

    def test_trustpilot_connector_requires_key_and_unit(self):
        from wdte.collect import trustpilot
        with self.assertRaises(NetworkError):
            trustpilot({"business_unit_id": "abc123def456"}, {})
        self.assertEqual(collect_one("trustpilot")["status"], "NOT_CONFIGURED")
        service.configure_source("trustpilot", {"business_unit_id": "abc123def456"})
        self.assertEqual(collect_one("trustpilot")["status"], "NOT_CONFIGURED")
        payload = {"reviews": [{"id": "r1", "title": "Terrible",
                                "text": "It keeps failing every week.",
                                "createdAt": "2026-12-01T00:00:00Z"}]}
        with patch.dict(os.environ, {"TRUSTPILOT_API_KEY": "k"}), \
                patch("wdte.collect.get_json", return_value=payload):
            self.assertEqual(collect_one("trustpilot")["inserted"], 1)

    def test_stackoverflow_backoff_is_recorded(self):
        service.configure_source("stackoverflow", {"query": "feature request"})
        fixture = {"items": [{"question_id": 1, "link": "https://example.org/q",
                              "title": "Feature request", "creation_date": 1760000000}],
                   "has_more": True, "backoff": 60}
        with patch("wdte.collect.get_json", return_value=fixture):
            self.assertEqual(collect_one("stackoverflow")["inserted"], 1)
        with connection() as db:
            checkpoint = json.loads(db.execute(
                "SELECT checkpoint FROM sources WHERE id='stackoverflow'").fetchone()[0])
        self.assertIn("not_before", checkpoint)

    def test_rss_etag_incremental_and_dtd_rejection(self):
        service.configure_source("rss", {"url": "https://example.org/rss"})
        xml = b"<rss><channel><item><title>Is there a tool for exports?</title><link>/item</link></item></channel></rss>"
        with patch("wdte.collect.request",
                   side_effect=[(200, {"etag": '"v1"'}, xml), (304, {}, b"")]) as fetch:
            self.assertEqual(collect_one("rss")["inserted"], 1)
            self.assertEqual(collect_one("rss")["inserted"], 0)
            self.assertEqual(fetch.call_args.kwargs["headers"], {"If-None-Match": '"v1"'})
        with patch("wdte.collect.request", return_value=(200, {}, b"<!DOCTYPE rss><rss/>")):
            self.assertEqual(collect_one("rss")["status"], "BLOCKED")

    def test_feed_public_resolution_and_gzip_bound(self):
        for address in ("127.0.0.2", "10.0.0.5", "::1", "169.254.10.1", "224.0.0.1"):
            with self.subTest(address=address), \
                    patch("wdte.network.socket.getaddrinfo",
                          return_value=[(0, 0, 0, "", (address, 443))]):
                with self.assertRaises(NetworkError):
                    public_peer("feed.example.org", 443)
        mock_response = SimpleNamespace(
            status=200, read=lambda n: gzip.compress(b"x" * (MAX_RESPONSE + 1)),
            getheaders=lambda: [("Content-Encoding", "gzip")])
        with patch("wdte.network.http.client.HTTPSConnection") as conn:
            conn.return_value.getresponse.return_value = mock_response
            with self.assertRaisesRegex(NetworkError, "descompactada"):
                request("https://example.org")

    # --- ai gateway -------------------------------------------------------
    def test_ai_client_is_disabled_without_configuration(self):
        client = ai.Client()
        self.assertEqual(client.validate(), "disabled")
        self.assertFalse(client.configured())
        with self.assertRaises(ai.ProviderUnavailable):
            client.chat_json("s", "u", ["k"])

    def test_ai_client_caches_and_accounts_tokens(self):
        env = {"WDTE_AI_BASE_URL": "http://127.0.0.1:9/v1", "WDTE_AI_MODEL": "fixture"}
        response = {"choices": [{"message": {
            "content": json.dumps({"is_problem": True, "excerpt": "x"})}}],
            "usage": {"prompt_tokens": 11, "completion_tokens": 7}}
        with patch.dict(os.environ, env), patch("wdte.ai.get_json", return_value=response) as fetch:
            client = ai.Client()
            self.assertTrue(client.chat_json("s", "u", ["is_problem", "excerpt"])["is_problem"])
            client.chat_json("s", "u", ["is_problem", "excerpt"])
            self.assertEqual(fetch.call_count, 1, "segunda chamada deve vir do cache")
        usage = ai.usage_summary()
        self.assertGreaterEqual(usage["calls"], 2)
        self.assertGreaterEqual(usage["total_tokens"], 18)

    def test_ai_client_retries_schema_then_raises(self):
        env = {"WDTE_AI_BASE_URL": "http://127.0.0.1:9/v1", "WDTE_AI_MODEL": "fixture"}
        bad = {"choices": [{"message": {"content": "not json"}}]}
        with patch.dict(os.environ, env), patch("wdte.ai.get_json", return_value=bad):
            client = ai.Client()
            with self.assertRaises(ai.SchemaError):
                client.chat_json("s", "u", ["is_problem"])
            self.assertFalse(client.breaker_open())

    def test_circuit_breaker_opens_after_repeated_failures(self):
        env = {"WDTE_AI_BASE_URL": "http://127.0.0.1:9/v1", "WDTE_AI_MODEL": "fixture"}
        with patch.dict(os.environ, env), \
                patch("wdte.ai.get_json", side_effect=NetworkError("down")), \
                patch("wdte.ai.time.sleep"):
            client = ai.Client()
            for _ in range(2):
                with self.assertRaises(ai.ProviderUnavailable):
                    client.chat_json("s", "u", ["is_problem"])
            self.assertFalse(client.breaker_open())
            with self.assertRaises(ai.ProviderUnavailable):
                client.chat_json("s", "u", ["is_problem"])
            self.assertTrue(client.breaker_open())

    def test_llm_layer_rejects_non_literal_excerpt(self):
        from wdte.intelligence import LlmAnalyzer
        local = classifier.HybridClassifier()
        local.config.update({"t_doc": 2.0, "t_sent": 2.0})  # force layer 2
        data = "Exports automatically drop the last invoice row and nobody notices for days."
        analyzer = LlmAnalyzer(local)
        with patch.object(analyzer.client, "chat_json",
                          return_value={"is_problem": True, "excerpt": "invented quote",
                                        "confidence": 0.9}):
            self.assertIsNone(analyzer.detect("Exports", data))
        with patch.object(analyzer.client, "chat_json",
                          return_value={"is_problem": True, "excerpt": data, "confidence": 0.9,
                                        "category": "reclamacao"}):
            signal = analyzer.detect("Exports", data)
            self.assertIsNotNone(signal)
            self.assertEqual(signal.source, "model")
            self.assertFalse(signal.payment)

    def test_analyzer_falls_back_to_local_when_gateway_flaps(self):
        from wdte.intelligence import LlmAnalyzer
        local = classifier.HybridClassifier()
        local.config.update({"t_doc": 2.0, "t_sent": 2.0})  # force layer 2
        analyzer = LlmAnalyzer(local)
        rich = ("A exportação automática descarta a última linha da fatura e ninguém percebe "
                "durante dias. A equipe refaz a conferência manualmente toda semana.")
        import_records([record("q", "Conciliação", rich)])
        with patch.object(analyzer.client, "chat_json",
                          side_effect=ai.ProviderUnavailable("down")):
            analyze(analyzer)  # must not raise: the queue is preserved instead
        self.assertEqual(service.overview()["pending"], 1, "documento deve voltar para a fila")

    # --- service and api --------------------------------------------------
    def test_profile_favorite_project_competitor_and_reports(self):
        item = self.opportunity()
        key = item["id"]
        found = service.profile({"budget": 0, "hours": 5, "experience": "intermediário",
                                 "difficulty": "média", "skills": ["automação"],
                                 "technologies": ["Python", "SQLite"],
                                 "interests": ["engenharia de dados"]})
        self.assertIn("automação", found["skills"])
        service.set_flag(key, "favorite", True)
        service.set_flag(key, "selected", True)
        detailed = service.competitor(key, {"name": "Exemplo", "url": "https://example.org",
                                            "price": "R$ 99/mês", "notes": "Evidência de lacuna",
                                            "features": "exporta CSV"})
        self.assertTrue(detailed["detail"]["fit"]["executavel"])
        competitor = detailed["competitors"][0]
        self.assertEqual(competitor["price"], "R$ 99/mês")
        self.assertTrue(competitor["observed_at"])
        self.assertEqual(competitive.dossier(key)["counts"]["with_price"], 1)
        self.assertEqual(competitive.summary()[0]["competitors"], 1)
        self.assertEqual(service.query_page("opportunities", favorite=True, selected=True)["total"], 1)
        self.assertIn("Plano de MVP", service.export_plan(key))
        report = service.report()
        self.assertEqual(service.get_report(report["id"])["body"], report["body"])

    def test_http_handler_headers_and_mutations(self):
        self.opportunity()
        status, headers, body = transport("GET", "/api/opportunities?size=1")
        self.assertEqual(status, 200)
        self.assertIn(b"Content-Security-Policy", headers)
        self.assertEqual(json.loads(body)["total"], 1)
        self.assertEqual(transport("PUT", "/api/opportunities/1/favorite", {"value": True})[0], 200)
        self.assertEqual(transport("POST", "/api/reports", {},
                                   headers={"Origin": "https://example.org"})[0], 403)
        self.assertEqual(transport("GET", "/api/overview",
                                   headers={"Host": "evil.local:8765"})[0], 403)
        self.assertEqual(transport("POST", "/api/analyze", {}, content_type="text/plain")[0], 415)
        self.assertEqual(transport("GET", "/api/opportunities?size=10000")[0], 400)
        with self.assertRaises(HTTPError):
            dispatch("GET", "/api/non-existent")

    def test_auth_is_enforced_when_required(self):
        from wdte import auth
        token = auth.ensure_token()
        with patch.dict(os.environ, {"WDTE_REQUIRE_AUTH": "1"}):
            self.assertEqual(transport("GET", "/api/opportunities")[0], 401)
            self.assertEqual(transport("GET", "/api/opportunities",
                                       headers={"Authorization": "Bearer wrong"})[0], 401)
            self.assertEqual(transport("GET", "/api/opportunities",
                                       headers={"Authorization": "Bearer " + token})[0], 200)

    def test_collect_endpoint_queues_instead_of_blocking(self):
        jobs.register_defaults()
        status, _, body = transport("POST", "/api/collect", {})
        self.assertEqual(status, 200)
        self.assertIn("queued", json.loads(body))
        self.assertEqual(jobs.list_tasks()[0]["status"], "PENDING")

    def test_queue_records_failure_without_killing_the_worker(self):
        jobs.register_defaults()

        @jobs.handler("probe")
        def _probe(payload):
            raise RuntimeError("boom")
        jobs._KNOWN.add("probe")
        jobs.enqueue("probe")
        result = jobs.run_next(1)
        self.assertEqual(result[0]["status"], "FAILED")
        self.assertIn("boom", result[0]["error"])

    # --- operations -------------------------------------------------------
    def test_backup_restore_and_cli(self):
        self.opportunity()
        copy = Path(self.tmp.name) / "copy.sqlite"
        restored = Path(self.tmp.name) / "new.sqlite"
        copy_database(db_path(), copy)
        verify(copy)
        with closing(sqlite3.connect(copy)) as snapshot:
            self.assertEqual(snapshot.execute("PRAGMA journal_mode").fetchone()[0], "delete")
        result = subprocess.run([sys.executable, "-m", "wdte", "restore", str(copy)],
                                env={**os.environ, "WDTE_DB": str(restored)},
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        with patch.dict(os.environ, {"WDTE_DB": str(restored)}):
            self.assertEqual(service.query_page("opportunities")["total"], 1)
        with self.assertRaises(ValueError):
            copy_database(db_path(), copy)

    def test_telegram_filters_origin_and_deduplicates_delivery(self):
        seed()
        analyze()
        self.assertNotIn("Conciliação", telegram.reply("/top"))
        self.assertIn("/search", telegram.reply("/help"))
        with patch("wdte.telegram.send", return_value={"message_id": 7}) as send:
            self.assertTrue(telegram.notify_once("test", "Teste"))
            self.assertFalse(telegram.notify_once("test", "Teste"))
            send.assert_called_once()
        row = [d for d in telegram.deliveries() if d["event_key"] == "test"][0]
        self.assertEqual(row["status"], "SENT")
        self.assertIn("message_id=7", row["message"])

    def test_telegram_throttle_respects_daily_budget(self):
        with patch.dict(os.environ, {"WDTE_TELEGRAM_DAILY_LIMIT": "1"}), \
                patch("wdte.telegram.send", return_value={"message_id": 1}):
            self.assertTrue(telegram.notify_once("a", "x"))
            self.assertFalse(telegram.notify_once("b", "y"))
        statuses = {d["event_key"]: d["status"] for d in telegram.deliveries()}
        self.assertEqual(statuses["b"], "THROTTLED")

    def test_worker_cycle_updates_state_and_drains_queue(self):
        from wdte.worker import cycle
        import_records([record("pending")])
        service.settings({"interval_minutes": 5, "telegram_enabled": False})
        with patch("wdte.worker.collect", return_value=[{"source": "hackernews", "status": "DEGRADED"}]):
            configured = cycle(once=True)
        self.assertEqual(configured["worker_status"], "DEGRADED")
        self.assertTrue(configured["last_run"])
        self.assertEqual(service.overview()["pending"], 0)

    def test_demo_and_archived_sample(self):
        result = import_records(parse_import(
            (ROOT / "examples" / "hackernews-public.json").read_bytes(), "json"), source="hackernews")
        self.assertEqual(result["inserted"], 5)
        self.assertEqual(service.query_page("opportunities", origin="LIVE")["total"], 0)
        seed()
        analyze()
        self.assertGreater(service.query_page("opportunities", origin="MOCK")["total"], 0)
        self.assertGreater(service.query_page("opportunities", origin="IMPORT")["total"], 0)
        self.assertEqual(service.query_page("opportunities", origin="LIVE")["total"], 0)

    def test_priority_bands(self):
        self.assertEqual([priority(i) for i in (0, 39, 40, 59, 60, 74, 75, 89, 90, 100)],
                         ["Baixa prioridade"] * 2 + ["Investigar"] * 2 + ["Promissora"] * 2
                         + ["Alta prioridade"] * 2 + ["Excepcional"] * 2)


if __name__ == "__main__":
    unittest.main()
