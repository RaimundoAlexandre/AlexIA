import copy
import json
import unittest

from backend.memory.knowledge_governance import approved_rows


class KnowledgeGovernanceTests(unittest.TestCase):
    def setUp(self):
        self.record = {"id": "range", "state": "approved", "keys": ["range", "python"],
                       "note": "Limite exclusivo.", "source": "https://docs.python.org/3/",
                       "claim": "python.range.stop", "value": "exclusive"}
        self.pack = {"version": 1, "reviewed": "2026-12-17", "expires": "2027-12-17",
                     "records": [self.record]}

    def rows(self):
        return approved_rows(json.dumps(self.pack).encode())

    def test_valid_snapshot_preserves_provenance(self):
        self.assertEqual(self.rows(), [("range", "Limite exclusivo.", "https://docs.python.org/3/",
                                       "2026-12-17", "2027-12-17", "python.range.stop",
                                       "exclusive", '["range","python"]')])

    def test_nonapproved_states_never_enter_index(self):
        for state in ("pending", "rejected", "revoked"):
            with self.subTest(state=state):
                self.record["state"] = state
                self.assertEqual(self.rows(), [])

    def test_duplicate_ids_across_states_reject_snapshot(self):
        for state in ("approved", "pending", "rejected", "revoked"):
            with self.subTest(state=state):
                other = dict(self.record, state=state)
                self.pack["records"] = [self.record, other]
                with self.assertRaises(ValueError):
                    self.rows()

    def test_duplicate_json_keys_are_rejected_at_every_level(self):
        raw = json.dumps(self.pack)
        for bad in (raw.replace('"version": 1', '"version": 2, "version": 1'),
                    raw.replace('"state": "approved"', '"state": "pending", "state": "approved"')):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                approved_rows(bad.encode())

    def test_invalid_versions_shapes_and_dates(self):
        original = copy.deepcopy(self.pack)
        for field, value in (("version", True), ("version", 1.0), ("records", {}),
                             ("reviewed", "20261217"), ("expires", "2026-12-17"),
                             ("expires", "2027-02-30"), ("unknown", 1)):
            with self.subTest(field=field, value=value):
                self.pack = dict(original, **{field: value})
                with self.assertRaises(ValueError):
                    self.rows()

    def test_invalid_record_fields_and_sources(self):
        for field, value in (("state", "appproved"), ("id", ""), ("note", "   "),
                             ("keys", ["range range", "python"]), ("keys", [1, "python"]),
                             ("source", "http://docs.python.org/3/"),
                             ("source", "https://docs.python.org@evil.example/"),
                             ("source", "https://docs.python.org/a b"), ("claim", None)):
            with self.subTest(field=field, value=value):
                self.pack["records"] = [dict(self.record, **{field: value})]
                with self.assertRaises(ValueError):
                    self.rows()

    def test_late_invalid_record_cannot_publish_partial_snapshot(self):
        self.pack["records"].append(dict(self.record, id="bad", state="unknown"))
        with self.assertRaises(ValueError):
            self.rows()

    def test_shared_claim_is_not_silently_deduplicated(self):
        self.pack["records"].append(dict(self.record, id="other", value="inclusive"))
        rows = self.rows()
        self.assertEqual({row[6] for row in rows}, {"exclusive", "inclusive"})


if __name__ == "__main__":
    unittest.main()
