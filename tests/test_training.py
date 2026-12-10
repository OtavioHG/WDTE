"""Tests for the safe model persistence layer.

A concurrent trainer once overwrote wdte/model.json while another was writing it.
These tests pin the guarantees: exclusive lock, atomic replace, frozen operating
point, versioned artifacts and a rollback path.
"""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from wdte import training


def payload(config=None, **meta):
    return {"counts": {"problem": {"a": 1}, "other": {"b": 1}}, "docs": {"problem": 1, "other": 1},
            "prior": {"problem": 1, "other": 1}, "vocab": ["a", "b"],
            "config": dict(config or training.FROZEN), "meta": meta or {"eval_metrics": {}}}


class TrainingCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.model = self.root / "model.json"
        self.artifacts = self.root / "artifacts"
        patches = [
            patch.object(training, "MODEL", self.model),
            patch.object(training, "ARTIFACTS", self.artifacts),
            patch.object(training, "HISTORY", self.artifacts / "model_history.jsonl"),
            patch.object(training, "VERSIONS", self.artifacts / "models"),
        ]
        for item in patches:
            item.start()
            self.addCleanup(item.stop)

    def test_save_writes_atomically_and_records_history(self):
        record = training.save_model(payload(), note="primeira gravação")
        self.model.exists()
        self.assertEqual(json.loads(self.model.read_text())["config"], training.FROZEN)
        self.assertEqual(len(record["sha256"]), 64)
        history = training.history()
        self.assertEqual(history[0]["note"], "primeira gravação")
        self.assertEqual(list((self.artifacts / "models").glob("*.json")).__len__(), 1)

    def test_frozen_operating_point_cannot_drift_silently(self):
        training.save_model(payload())
        drifted = dict(training.FROZEN, t_doc=0.55)
        with self.assertRaises(RuntimeError) as error:
            training.save_model(payload(drifted))
        self.assertIn("t_doc", str(error.exception))
        self.assertEqual(json.loads(self.model.read_text())["config"]["t_doc"], 0.7)

    def test_explicit_override_is_allowed_and_recorded(self):
        training.save_model(payload())
        record = training.save_model(payload(dict(training.FROZEN, t_doc=0.55)),
                                     note="revisão aprovada", allow_config_change=True)
        self.assertTrue(record["drifted"])
        self.assertEqual(json.loads(self.model.read_text())["config"]["t_doc"], 0.55)
        self.assertEqual(training.history()[0]["note"], "revisão aprovada")

    def test_second_writer_is_blocked_by_the_lock(self):
        training.save_model(payload())
        with training._lock(self.model):
            with self.assertRaises(RuntimeError):
                training.save_model(payload())

    def test_no_partial_file_is_left_behind(self):
        training.save_model(payload())
        self.assertEqual([p.name for p in self.root.iterdir() if p.name.startswith(".model-")], [])

    def test_rollback_restores_a_previous_version(self):
        first = training.save_model(payload(), note="v1")
        training.save_model(payload(note="v2"), note="v2")
        training.rollback(first["sha256"][:12])
        self.assertEqual(json.loads(self.model.read_text())["meta"].get("note"), None)
        self.assertIn("counts", json.loads(self.model.read_text()))

    def test_history_is_empty_before_first_save(self):
        self.assertEqual(training.history(), [])


if __name__ == "__main__":
    unittest.main()
