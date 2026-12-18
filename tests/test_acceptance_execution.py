import csv
import json
import socket
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.core import database
from backend.memory import sinapse
from scripts.acceptance import checks, model
from scripts.acceptance.__main__ import FROZEN, execute, exit_status, export, offline, summarize
from scripts.acceptance.corpus import manifest
from scripts.acceptance.storage import isolated
from scripts.acceptance_ledger import AcceptanceLedger, validate_manifest


class AcceptanceExecutionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = manifest()

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_frozen_distribution_ids_and_inputs(self):
        self.assertEqual(validate_manifest(self.cases, final=True), FROZEN)
        self.assertEqual(len(self.cases), 10000)
        specs = set()
        for case in self.cases:
            inputs = dict(case["inputs"])
            inputs.pop("expected", None)
            key = case["family"], case["scenario"], json.dumps(inputs, sort_keys=True)
            self.assertNotIn(key, specs)
            specs.add(key)
        self.assertEqual(len({c["inputs"]["question"] for c in self.cases if c["family"] == "qwen_real"}), 500)

    def test_isolated_packs_databases_and_network(self):
        before = database.DB_PATH, sinapse.PACKS, sinapse.INDEXES, sinapse.REVISION_STORE
        with isolated() as env, offline():
            for path in (database.DB_PATH, sinapse.PACKS, sinapse.INDEXES, sinapse.REVISION_STORE):
                self.assertTrue(path.is_relative_to(env.root))
            with self.assertRaises(checks.Mismatch):
                socket.getaddrinfo("example.invalid", 443)
            self.assertEqual(execute(self.cases[0], env)[0], "passed")
        self.assertFalse(env.root.exists())
        self.assertEqual(before, (database.DB_PATH, sinapse.PACKS, sinapse.INDEXES, sinapse.REVISION_STORE))

    def test_one_case_per_offline_scenario(self):
        seen = set()
        with isolated() as env, offline(), patch.object(model, "evaluate") as real:
            for case in self.cases:
                key = case["family"], case["scenario"]
                if key in seen or case["family"] == "qwen_real":
                    continue
                seen.add(key)
                with self.subTest(scenario=key):
                    status, _, code = execute(case, env)
                    self.assertEqual(status, "passed", code)
            real.assert_not_called()

    def test_failures_and_exceptions_are_distinguished_without_raw_content(self):
        with isolated() as env:
            case = self.cases[0]
            with patch.object(sinapse, "consult", return_value=sinapse.Consultation()):
                status, _, code = execute(case, env)
                self.assertEqual((status, code), ("failed", "unexpected_range_list"))
            with patch.object(sinapse, "consult", side_effect=ValueError("private")):
                status, _, code = execute(case, env)
                self.assertEqual((status, code), ("error", "ValueError"))

    def test_missing_model_and_wrong_hash_never_touch_server(self):
        file = self.root / "not-a-model"
        with patch.object(model, "MODEL", file), patch.object(model, "_request") as request:
            self.assertEqual(model.preflight(True), {"blocked": "gguf_missing"})
            file.write_bytes(b"fixture")
            self.assertEqual(model.preflight(False), {"blocked": "real_model_disabled"})
            self.assertEqual(model.preflight(True), {"blocked": "gguf_mismatch"})
            request.assert_not_called()

    def test_qwen_rejects_truncation_incidental_number_and_wrong_path(self):
        metrics = {}
        x = {"question": "1 + 1?", "expected": "2"}
        with patch.object(model, "_request", return_value={"model_path": "unrelated.gguf"}):
            with self.assertRaises(ValueError):
                model.evaluate(x, metrics)
        for text, reason, correct in (("2", "length", False), ("12 ou 2", "stop", False), ("2\n", "stop", True)):
            output = {"usage": {"prompt_tokens": 10, "completion_tokens": 3},
                      "choices": [{"finish_reason": reason, "message": {"content": text}}]}
            with patch.object(model, "_check_server"), patch.object(model, "_request", return_value=output):
                if correct:
                    model.evaluate(x, metrics)
                    self.assertEqual(metrics, output["usage"])
                else:
                    with self.assertRaises(checks.Mismatch):
                        model.evaluate(x, metrics)

    def test_blocked_cases_have_zero_attempts_and_no_latency(self):
        cases = [self.cases[0], self.cases[-1]]
        meta = {"commit": "a"*40, "environment": {"os": "test"}, "configuration": {}, "seed": 1}
        ledger = AcceptanceLedger(self.root, cases, meta)
        mid = cases[0]["id"]
        ledger.finish(mid, ledger.claim(mid), "passed", 5, "ok")
        self.assertEqual(ledger.block_unstarted("sinapse", "blocked"), 0)
        self.assertEqual(ledger.block_unstarted("qwen_real", "gguf_missing"), 1)
        self.assertEqual(ledger.block_unstarted("qwen_real", "retry"), 0)
        self.assertIsNone(ledger.claim(cases[1]["id"]))
        report = summarize(ledger.report(), cases, {})
        self.assertEqual(report["executed"], 1)
        self.assertEqual(report["latency_ms"]["median"], 5)
        self.assertNotIn("qwen_real", report["family_ms"])
        self.assertEqual(exit_status(report), 2)
        export(self.root, report)
        self.assertEqual(json.loads((self.root / "report.json").read_text(encoding="utf-8")), report)
        with (self.root / "cases.csv").open(encoding="utf-8", newline="") as handle:
            rows = list(csv.DictReader(handle))
        self.assertEqual(len(rows), 2)
        blocked = next(r for r in rows if r["status"] == "blocked")
        self.assertEqual((blocked["attempts"], blocked["duration_ms"]), ("0", ""))
        with self.assertRaises(FileExistsError):
            export(self.root, report)

