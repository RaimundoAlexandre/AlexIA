import tempfile
import unittest
from pathlib import Path

from scripts.acceptance_ledger import AcceptanceLedger, QUOTAS, validate_manifest


def case(i, family="sinapse"):
    return {"id": f"{family}:{i}", "family": family, "scenario": "example",
            "inputs": {"n": i}, "oracle": "independent"}


class AcceptanceLedgerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "run"
        self.cases = [case(1), case(2)]
        self.meta = {"commit": "a"*40, "environment": {"python": "test"},
                     "configuration": {"mode": "test"}, "seed": 17}

    def open(self, **kwargs):
        return AcceptanceLedger(self.root, self.cases, self.meta, **kwargs)

    def test_final_manifest_requires_exact_quotas(self):
        manifest = [case(i, family) for family, count in QUOTAS.items() for i in range(count)]
        self.assertEqual(len(manifest), 10000)
        self.assertEqual(validate_manifest(manifest, final=True), validate_manifest(manifest[::-1], final=True))
        with self.assertRaises(ValueError):
            validate_manifest(manifest[:-1], final=True)

    def test_duplicate_ids_and_scenarios_rejected(self):
        for other in (dict(case(2), id=case(1)["id"]), dict(case(1), id="other", oracle="other")):
            with self.assertRaisesRegex(ValueError, "duplicado"):
                validate_manifest([case(1), other])

    def test_new_run_and_persistent_results(self):
        ledger = self.open()
        self.assertEqual(ledger.report()["counts"]["not_run"], 2)
        attempt = ledger.claim("sinapse:1")
        ledger.finish("sinapse:1", attempt, "passed", 1.5, "ok")
        report = self.open().report()
        self.assertEqual(report["counts"]["passed"], 1)
        self.assertFalse(report["all_cases_passed"])
        self.assertEqual(report["latency_ms"], {"median": 1.5, "p95": 1.5})

    def test_duplicate_claim_and_result_cannot_inflate_counts(self):
        ledger = self.open()
        attempt = ledger.claim("sinapse:1")
        self.assertIsNone(self.open().claim("sinapse:1"))
        ledger.finish("sinapse:1", attempt, "failed", 2, "wrong_value")
        with self.assertRaises(ValueError):
            ledger.finish("sinapse:1", attempt, "passed", 1, "ok")
        self.assertIsNone(ledger.claim("sinapse:1"))
        self.assertEqual(ledger.report()["counts"]["failed"], 1)

    def test_interrupted_attempt_not_counted_as_pass_and_stale_result_rejected(self):
        ledger = self.open()
        old = ledger.claim("sinapse:1")
        self.assertEqual(self.open().report()["counts"]["running"], 1)
        self.assertEqual(ledger.mark_interrupted(), 1)
        self.assertEqual(ledger.report()["counts"]["interrupted"], 1)
        self.assertTrue(ledger.retry_interrupted("sinapse:1"))
        new = ledger.claim("sinapse:1")
        self.assertEqual(new, old + 1)
        with self.assertRaises(ValueError):
            ledger.finish("sinapse:1", old, "passed", 1, "ok")
        ledger.finish("sinapse:1", new, "passed", 2, "ok")
        self.assertEqual(ledger.report()["cases"][0]["attempts"], 2)
        self.assertEqual(ledger.report()["counts"]["passed"], 1)

    def test_changed_commit_configuration_or_manifest_refused(self):
        self.open()
        for meta in (dict(self.meta, commit="b"*40), dict(self.meta, seed=18),
                     dict(self.meta, configuration={"mode": "other"})):
            with self.assertRaises(ValueError):
                AcceptanceLedger(self.root, self.cases, meta)
        with self.assertRaises(ValueError):
            AcceptanceLedger(self.root, [case(1), case(3)], self.meta)
        self.assertEqual(self.open().report()["counts"]["not_run"], 2)

    def test_invalid_result_and_raw_diagnostic_rejected(self):
        ledger = self.open()
        attempt = ledger.claim("sinapse:1")
        for status, duration, diagnostic in (("unknown", 1, "ok"), ("passed", -1, "ok"),
                                             ("passed", float("nan"), "ok"), ("passed", 1, "raw prompt text")):
            with self.assertRaises(ValueError):
                ledger.finish("sinapse:1", attempt, status, duration, diagnostic)
        self.assertEqual(ledger.report()["counts"]["running"], 1)

    def test_skipped_and_blocked_are_not_passed(self):
        ledger = self.open()
        for i, status in enumerate(("skipped", "blocked"), 1):
            mid = f"sinapse:{i}"
            ledger.finish(mid, ledger.claim(mid), status, 0, "unavailable")
        report = ledger.report()
        self.assertEqual(report["counts"]["passed"], 0)
        self.assertFalse(report["all_cases_passed"])

    def test_all_passed_only_for_complete_manifest(self):
        ledger = self.open()
        for i in (1, 2):
            mid = f"sinapse:{i}"
            ledger.finish(mid, ledger.claim(mid), "passed", i, "ok")
        report = ledger.report()
        self.assertTrue(report["all_cases_passed"])
        self.assertFalse(report["identity"]["final"])
        self.assertEqual(report["latency_ms"], {"median": 1.5, "p95": 2.0})

    def test_existing_unrelated_file_not_overwritten(self):
        self.root.mkdir()
        path = self.root / "acceptance.sqlite3"
        path.write_bytes(b"unrelated")
        with self.assertRaises(Exception):
            self.open()
        self.assertEqual(path.read_bytes(), b"unrelated")


if __name__ == "__main__":
    unittest.main()
