import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.memory import knowledge_publication as kp


class KnowledgeRetentionTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.store = self.root / "store"
        self.marker = self.root / "store.required"
        self.candidate = self.root / "candidate"
        self.candidate.mkdir()
        self.areas = ("a",)
        self.write("A")

    def write(self, note):
        data = {"version": 1, "reviewed": "2026-12-17", "expires": "2027-12-17",
                "records": [{"id": "a", "state": "approved", "keys": ["a", "sample"],
                             "note": note, "source": "https://docs.python.org/3/",
                             "claim": "sample.property", "value": "yes"}]}
        (self.candidate / "a.json").write_text(json.dumps(data), encoding="utf-8")

    def publish(self, expected=None):
        return kp.publish_collection(self.store, self.candidate, self.areas, expected=expected)

    def status(self):
        return kp.retention_status(self.store, self.areas)

    def test_untouched_installation_remains_read_only(self):
        self.assertIsNone(kp.read_active_snapshot(self.store, self.areas))
        self.assertFalse(self.store.exists())
        self.assertFalse(self.marker.exists())

    def test_missing_entire_store_does_not_reenable_bundled_data(self):
        first = self.publish()
        self.assertTrue(self.marker.is_file())
        shutil.rmtree(self.store)
        with self.assertRaisesRegex(kp.PublicationError, "ausente"):
            kp.read_active_snapshot(self.store, self.areas)
        with self.assertRaises(kp.PublicationError):
            self.publish()
        self.assertTrue(self.marker.is_file())
        self.assertIsNotNone(first)

    def test_marker_exists_before_pointer_activation(self):
        original = kp._activate

        def check(store, revision):
            self.assertEqual(self.marker.read_bytes(), kp._REQUIRED_CONTENT)
            original(store, revision)

        with patch.object(kp, "_activate", side_effect=check):
            self.publish()

    def test_interrupted_initial_activation_does_not_enable_fallback(self):
        with patch.object(kp.os, "replace", side_effect=OSError("injected")):
            with self.assertRaises(OSError):
                self.publish()
        self.assertTrue(self.marker.exists())
        self.assertFalse((self.store / "active").exists())
        with self.assertRaises(kp.PublicationError):
            kp.read_active_snapshot(self.store, self.areas)
        shutil.rmtree(self.store)
        with self.assertRaises(kp.PublicationError):
            kp.read_active_snapshot(self.store, self.areas)

    def test_corrupt_marker_without_store_fails_closed(self):
        self.marker.write_bytes(b"")
        with self.assertRaisesRegex(kp.PublicationError, "Marcador"):
            kp.read_active_snapshot(self.store, self.areas)

    def test_existing_legacy_store_is_marked_on_explicit_reactivation(self):
        first = self.publish()
        self.marker.unlink()
        self.assertTrue(kp.read_active_snapshot(self.store, self.areas))
        kp.activate_revision(self.store, first, self.areas, expected=first)
        self.assertTrue(self.marker.exists())

    def test_count_limit_rejects_new_revision_without_deleting_any(self):
        with patch.object(kp, "MAX_REVISIONS", 2):
            first = self.publish()
            self.write("B")
            second = self.publish(first)
            self.write("C")
            with self.assertRaisesRegex(kp.PublicationError, "Limite"):
                self.publish(second)
            status = self.status()
            self.assertEqual(status["active_revision"], second)
            self.assertEqual({item["revision"] for item in status["revisions"]}, {first, second})
            kp.activate_revision(self.store, first, self.areas, expected=second)
            self.assertEqual(self.status()["active_revision"], first)

    def test_same_revision_does_not_consume_another_slot(self):
        with patch.object(kp, "MAX_REVISIONS", 1):
            first = self.publish()
            self.assertEqual(self.publish(first), first)
            self.assertEqual(len(self.status()["revisions"]), 1)

    def test_byte_limit_counts_retained_revisions_and_rejects_oversize(self):
        size = (self.candidate / "a.json").stat().st_size
        with patch.object(kp, "MAX_RETAINED_BYTES", size * 2 - 1):
            first = self.publish()
            self.write("B")
            with self.assertRaisesRegex(kp.PublicationError, "Limite"):
                self.publish(first)
            self.assertEqual(self.status()["retained_bytes"], size)
        with patch.object(kp, "MAX_RETAINED_BYTES", size - 1):
            with self.assertRaises(kp.PublicationError):
                kp.read_active_snapshot(self.store, self.areas)

    def test_inventory_refuses_incomplete_retained_revision(self):
        first = self.publish()
        self.write("B")
        second = self.publish(first)
        (self.store / "revisions" / first / "a.json").unlink()
        with self.assertRaises(kp.PublicationError):
            self.status()
        self.assertTrue(kp.read_active_snapshot(self.store, self.areas))
        self.assertEqual(kp.inspect_active(self.store, self.areas), second)

    def test_failed_audit_does_not_create_first_publication_marker(self):
        (self.candidate / "a.json").write_bytes(b"{}")
        with self.assertRaises(kp.PublicationError):
            self.publish()
        self.assertFalse(self.marker.exists())

    def test_inventory_does_not_write_or_delete(self):
        first = self.publish()
        before = {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        result = self.status()
        after = {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        self.assertEqual(before, after)
        self.assertEqual(result["active_revision"], first)
        self.assertEqual(result["revisions"], [{"revision": first,
                                               "bytes": (self.candidate / "a.json").stat().st_size,
                                               "active": True}])


if __name__ == "__main__":
    unittest.main()
