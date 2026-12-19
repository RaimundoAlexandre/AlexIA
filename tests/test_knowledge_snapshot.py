import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.memory import knowledge_publication as kp, sinapse as sn


class KnowledgeSnapshotTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        self.store = root / "store"
        self.packs = root / "bundled"
        self.candidate = root / "candidate"
        self.indexes = root / "indexes"
        self.areas = ("programacao", "matematica")
        for directory in (self.packs, self.candidate):
            directory.mkdir()
            self.write(directory, "A")
        for name, value in (("REVISION_STORE", self.store), ("PACKS", self.packs),
                            ("INDEXES", self.indexes), ("ROUTES", dict.fromkeys(self.areas))):
            switch = patch.object(sn, name, value)
            switch.start()
            self.addCleanup(switch.stop)
        sn._prepare.cache_clear()
        self.addCleanup(sn._prepare.cache_clear)

    def write(self, directory, label, *, state="approved"):
        for area in self.areas:
            pack = {"version": 1, "reviewed": "2026-12-17", "expires": "2027-12-17",
                    "records": [{"id": area, "state": state, "keys": ["sample", "example"],
                                 "note": label + " " + area, "source": "https://docs.python.org/3/",
                                 "claim": "sample.property", "value": "same"}]}
            (directory / f"{area}.json").write_text(json.dumps(pack), encoding="utf-8")

    def publish(self, expected=None):
        return kp.publish_collection(self.store, self.candidate, self.areas, expected=expected)

    def hits(self):
        return sn._collect_hits(self.areas, {"sample", "example"}, "2026-12-17")

    def notes(self):
        return [ref.note for _, ref in self.hits()]

    def test_uninitialized_store_uses_bundled_collection(self):
        self.assertIsNone(kp.read_active_snapshot(self.store, self.areas))
        self.assertEqual(self.notes(), ["A " + area for area in self.areas])
        self.assertFalse(self.store.exists())

    def test_missing_pointer_in_existing_store_never_uses_bundled_data(self):
        self.assertTrue(self.notes())
        self.store.mkdir()
        with self.assertRaises(kp.PublicationError):
            kp.read_active_snapshot(self.store, self.areas)
        with self.assertLogs(sn.logger, "WARNING"):
            self.assertEqual(self.notes(), [])

    def test_exact_bytes_verified_without_reauditing_at_each_lookup(self):
        self.publish()
        with patch.object(kp, "audit_collection", side_effect=AssertionError("unexpected audit")):
            snapshot = kp.read_active_snapshot(self.store, self.areas)
            self.assertEqual(snapshot, {area: (self.candidate / f"{area}.json").read_bytes()
                                        for area in self.areas})
            self.assertTrue(self.notes())

    def test_update_rollback_and_unchanged_content_reuse_indexes(self):
        first = self.publish()
        self.assertEqual(self.notes(), ["A " + area for area in self.areas])
        self.write(self.candidate, "B")
        second = self.publish(first)
        self.assertEqual(self.notes(), ["B " + area for area in self.areas])
        with patch.object(sn, "_build", side_effect=AssertionError("unexpected rebuild")):
            self.assertEqual(self.notes(), ["B " + area for area in self.areas])
        kp.activate_revision(self.store, first, self.areas, expected=second)
        self.assertEqual(self.notes(), ["A " + area for area in self.areas])
        self.assertEqual(sorted(p.name for p in self.indexes.iterdir()),
                         sorted(area + ".sqlite3" for area in self.areas))

    def test_activation_mid_lookup_does_not_mix_revisions(self):
        first = self.publish()
        self.write(self.candidate, "B")
        original = sn._matches

        def activate_after_first(area, *args, **kwargs):
            result = original(area, *args, **kwargs)
            if area == self.areas[0]:
                self.publish(first)
            return result

        with patch.object(sn, "_matches", side_effect=activate_after_first):
            self.assertEqual(self.notes(), ["A " + area for area in self.areas])
        self.assertEqual(self.notes(), ["B " + area for area in self.areas])

    def test_revocation_invalidates_prepared_indexes(self):
        first = self.publish()
        self.assertTrue(self.notes())
        self.write(self.candidate, "B", state="revoked")
        self.publish(first)
        self.assertEqual(self.notes(), [])

    def test_tampered_active_package_does_not_fall_back_to_warm_cache(self):
        first = self.publish()
        self.assertTrue(self.notes())
        file = self.store / "revisions" / first / "matematica.json"
        file.write_bytes(file.read_bytes().replace(b"A matematica", b"B matematica"))
        with self.assertLogs(sn.logger, "WARNING"):
            self.assertEqual(self.notes(), [])

    def test_tampered_unselected_area_invalidates_whole_snapshot(self):
        first = self.publish()
        self.assertTrue(sn._collect_hits(["programacao"], {"sample", "example"}, "2026-12-17"))
        file = self.store / "revisions" / first / "matematica.json"
        file.write_bytes(file.read_bytes() + b" ")
        with self.assertLogs(sn.logger, "WARNING"):
            self.assertEqual(sn._collect_hits(["programacao"], {"sample", "example"}, "2026-12-17"), [])

    def test_legacy_area_failure_preserves_other_areas(self):
        (self.packs / "matematica.json").unlink()
        with self.assertLogs(sn.logger, "WARNING"):
            self.assertEqual(self.notes(), ["A programacao"])

    def test_corrupt_pointer_never_uses_bundled_or_cached_pack(self):
        self.publish()
        self.assertTrue(self.notes())
        (self.store / "active").write_text("../bad")
        with self.assertLogs(sn.logger, "WARNING"):
            self.assertEqual(self.notes(), [])

    def test_failed_selected_area_disables_published_snapshot_evidence(self):
        self.publish()
        original = sn._matches

        def unavailable(area, *args, **kwargs):
            if area == self.areas[1]:
                raise OSError("injected")
            return original(area, *args, **kwargs)

        with patch.object(sn, "_matches", side_effect=unavailable), self.assertLogs(sn.logger, "WARNING"):
            self.assertEqual(self.notes(), [])

    def test_removed_store_with_marker_never_reuses_warm_index(self):
        import shutil
        self.publish()
        self.assertTrue(self.notes())
        shutil.rmtree(self.store)
        with self.assertLogs(sn.logger, "WARNING"):
            self.assertEqual(self.notes(), [])

    def test_unrouted_question_does_not_read_revision_store(self):
        with patch.object(sn, "read_active_snapshot", side_effect=AssertionError("unexpected read")):
            self.assertEqual(sn._collect_hits([], {"unrelated"}, "2026-12-17"), [])

    def test_specialist_contract_requires_area_claim_and_value(self):
        for key, (area, claim, value) in sn._SPECIALIST_CONTRACTS.items():
            with self.subTest(key=key):
                ref = sn.Reference(area, key, "Note", "https://docs.python.org/3/", "2026-12-17", claim, value)
                self.assertTrue(sn._compatible_specialist_refs([ref]))
                for fields in (("other", claim, value), (area, "other.claim", value), (area, claim, "other")):
                    bad = sn.Reference(fields[0], key, ref.note, ref.source, ref.reviewed, fields[1], fields[2])
                    self.assertFalse(sn._compatible_specialist_refs([ref, bad]))


if __name__ == "__main__":
    unittest.main()
