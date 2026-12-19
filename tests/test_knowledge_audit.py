import json
import tempfile
import unittest
from pathlib import Path

from backend.memory.knowledge_audit import audit_collection


class KnowledgeAuditTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def record(self, key, value, *, claim="example.property", state="approved"):
        return {"id": key, "state": state, "keys": [key, "example"],
                "note": "Referência sintética.", "source": "https://docs.python.org/3/",
                "claim": claim, "value": value}

    def write(self, area, records, start="2026-12-17", end="2027-12-17"):
        (self.root / f"{area}.json").write_text(json.dumps({
            "version": 1, "reviewed": start, "expires": end, "records": records,
        }), encoding="utf-8")

    def test_conflict_between_areas_without_matching_keywords(self):
        self.write("a", [self.record("first", "yes")])
        self.write("b", [self.record("second", "no")])
        result = audit_collection(self.root, ("a", "b"))
        self.assertFalse(result["ok"])
        self.assertEqual(result["approved_records"], 2)
        self.assertEqual(len(result["conflicts"]), 1)
        conflict = result["conflicts"][0]
        self.assertEqual(conflict["claim"], "example.property")
        self.assertEqual(conflict["overlap"], ["2026-12-17", "2027-12-17"])
        self.assertEqual({r["area"] for a in conflict["alternatives"] for r in a["references"]}, {"a", "b"})

    def test_conflict_inside_one_pack(self):
        self.write("a", [self.record("first", "yes"), self.record("second", "no")])
        self.assertFalse(audit_collection(self.root, ("a",))["ok"])

    def test_matching_claims_and_values_are_compatible(self):
        self.write("a", [self.record("first", "yes")])
        self.write("b", [self.record("second", "yes")])
        result = audit_collection(self.root, ("b", "a"))
        self.assertTrue(result["ok"])
        self.assertEqual((result["approved_records"], result["distinct_claims"]), (2, 1))

    def test_nonoverlapping_validity_is_not_conflict(self):
        self.write("a", [self.record("first", "yes")], end="2027-01-01")
        self.write("b", [self.record("second", "no")], start="2027-01-01")
        self.assertTrue(audit_collection(self.root, ("a", "b"))["ok"])
        self.write("b", [self.record("second", "no")], start="2026-12-31")
        self.assertFalse(audit_collection(self.root, ("a", "b"))["ok"])

    def test_nonapproved_records_do_not_create_conflict(self):
        for state in ("pending", "rejected", "revoked"):
            with self.subTest(state=state):
                self.write("a", [self.record("first", "yes"), self.record("second", "no", state=state)])
                result = audit_collection(self.root, ("a",))
                self.assertTrue(result["ok"])
                self.assertEqual(result["approved_records"], 1)

    def test_different_claims_remain_independent(self):
        self.write("a", [self.record("first", "yes"), self.record("second", "no", claim="other.property")])
        self.assertTrue(audit_collection(self.root, ("a",))["ok"])

    def test_missing_malformed_and_unconfigured_packs_fail_audit(self):
        (self.root / "a.json").write_text("{", encoding="utf-8")
        self.write("extra", [self.record("first", "yes")])
        result = audit_collection(self.root, ("a", "b"))
        self.assertFalse(result["ok"])
        self.assertEqual({error["area"] for error in result["errors"]}, {"a", "b", "extra"})
        self.assertEqual(result["approved_records"], 0)

    def test_groups_duplicate_values_and_does_not_modify_files(self):
        self.write("a", [self.record("first", "yes"), self.record("second", "yes")])
        self.write("b", [self.record("third", "no")])
        before = {p.name: p.read_bytes() for p in self.root.iterdir()}
        result = audit_collection(self.root, ("a", "b"))
        self.assertEqual(len(result["conflicts"]), 1)
        self.assertEqual(sorted(len(a["references"]) for a in result["conflicts"][0]["alternatives"]), [1, 2])
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.root.iterdir()})

    def test_empty_area_configuration_fails(self):
        self.assertFalse(audit_collection(self.root, ())["ok"])


if __name__ == "__main__":
    unittest.main()
