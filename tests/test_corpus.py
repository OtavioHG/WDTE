"""Regression guard on the labelled corpus.

If a change to the lexicon, the model or the thresholds degrades the detector, this
test fails. It runs on the held-out split only, so it cannot be satisfied by
memorising the training data.
"""
import unittest

from wdte import evaluate
from wdte.nlp import NaiveBayes, folded, features, language, stem, tokens


class CorpusCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = evaluate.evaluate(split="eval")

    def test_corpus_is_large_and_balanced(self):
        rows = evaluate.load()
        self.assertGreaterEqual(len(rows), 300)
        positives = sum(1 for r in rows if r["label"] == "problem")
        ratio = positives / len(rows)
        self.assertTrue(0.10 <= ratio <= 0.45, f"proporção de positivos fora da faixa: {ratio:.2f}")
        self.assertEqual({r["split"] for r in rows}, {"dev", "eval"})
        groups = {r["group"] for r in rows}
        self.assertGreaterEqual(len(groups), 4, "o corpus precisa de diversidade de fontes")

    def test_held_out_metrics_meet_floor(self):
        overall = self.result["overall"]
        self.assertGreaterEqual(overall["recall"], evaluate.MIN_RECALL,
                                f"recall {overall['recall']} abaixo do piso")
        self.assertGreaterEqual(overall["precision"], evaluate.MIN_PRECISION,
                                f"precision {overall['precision']} abaixo do piso")
        self.assertTrue(self.result["thresholds_met"])

    def test_announcements_are_not_flagged(self):
        """Specificity check: the release-notes feed must stay silent."""
        group = self.result["by_group"].get("rss")
        self.assertIsNotNone(group)
        self.assertEqual(group["fp"], 0, "anúncios foram classificados como oportunidade")

    def test_github_feature_requests_are_found(self):
        group = self.result["by_group"].get("gh")
        self.assertIsNotNone(group)
        self.assertGreaterEqual(group["recall"], 0.5)

    def test_beats_the_legacy_rules_engine(self):
        """The 2.0 engine must not be a regression against the regex baseline.

        Baseline on this same split: P=0.62 R=0.33 F1=0.43.
        """
        overall = self.result["overall"]
        self.assertGreater(overall["f1"], 0.43)
        self.assertGreater(overall["recall"], 0.33)

    def test_latency_is_acceptable_for_the_target_hardware(self):
        self.assertLess(self.result["latency_ms"]["p95"], 60)


class NlpCase(unittest.TestCase):
    def test_folded_removes_accents(self):
        self.assertEqual(folded("Não existe aplicação"), "nao existe aplicacao")

    def test_stemmer_merges_inflections(self):
        self.assertEqual(stem("backups"), stem("backup"))
        self.assertEqual(stem("automation"), stem("automating")[:len(stem("automation"))] or "x")

    def test_tokens_drop_stopwords_and_keep_domain_terms(self):
        tokens_ = tokens("I would pay for a backup tool every week")
        self.assertIn("pay", tokens_)
        self.assertIn("backup", tokens_)
        self.assertNotIn("week", tokens_)
        self.assertNotIn("the", tokens_)

    def test_language_detection(self):
        self.assertEqual(language("Eu pagaria por uma ferramenta que resolve isso"), "pt")
        self.assertEqual(language("I would pay for a tool that solves this"), "en")

    def test_features_include_bigrams(self):
        feats = features("manual invoice reconciliation every friday")
        self.assertTrue(any("_" in f for f in feats))

    def test_naive_bayes_separates_demand_from_announcement(self):
        nb = NaiveBayes().fit([
            ("i would pay for a tool do it manually every week", "problem"),
            ("we struggle with duplicate invoice reconciliation", "problem"),
            ("python 3.15 release notes security fixes", "other"),
            ("conference registration is now open", "other"),
        ])
        self.assertGreater(nb.probability("i would pay for a tool that reconciles invoices"),
                           nb.probability("python release notes for 3.16"))


if __name__ == "__main__":
    unittest.main()
