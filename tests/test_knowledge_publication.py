import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from backend.memory import knowledge_publication as kp


class KnowledgePublicationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        # Windows pode abreviar o caminho temporário em formato 8.3.
        root = Path(tmp.name).resolve()
        self.store, self.candidate = root / "store", root / "candidate"
        self.candidate.mkdir()
        self.areas = ("a", "b")
        self.write("a", "yes")
        self.write("b", "yes")

    def write(self, area, value, state="approved"):
        pack = {"version": 1, "reviewed": "2026-12-17", "expires": "2027-12-17",
                "records": [{"id": area, "state": state, "keys": [area, "example"],
                             "note": "Synthetic reference.", "source": "https://docs.python.org/3/",
                             "claim": "test.property", "value": value}]}
        (self.candidate / f"{area}.json").write_text(json.dumps(pack), encoding="utf-8")

    def publish(self, expected=None):
        return kp.publish_collection(self.store, self.candidate, self.areas, expected=expected)

    def active(self):
        return kp.inspect_active(self.store, self.areas)

    def test_initial_publication_preserves_candidate_and_exact_bytes(self):
        self.assertIsNone(self.active())
        before = {p.name: p.read_bytes() for p in self.candidate.iterdir()}
        revision = self.publish()
        self.assertEqual(self.active(), revision)
        published = self.store / "revisions" / revision
        self.assertEqual({p.name: p.read_bytes() for p in published.iterdir()}, before)
        self.assertEqual({p.name: p.read_bytes() for p in self.candidate.iterdir()}, before)

    def test_update_and_explicit_rollback(self):
        first = self.publish()
        self.write("a", "no")
        self.write("b", "no")
        second = self.publish(first)
        self.assertNotEqual(first, second)
        self.assertEqual(self.active(), second)
        self.assertEqual(kp.activate_revision(self.store, first, self.areas, expected=second), first)
        self.assertEqual(self.active(), first)
        self.assertTrue((self.store / "revisions" / second).is_dir())

    def test_conflict_never_activates_partial_update(self):
        first = self.publish()
        self.write("b", "no")
        with self.assertRaises(kp.PublicationError):
            self.publish(first)
        self.assertEqual(self.active(), first)
        self.assertEqual(len(list((self.store / "revisions").iterdir())), 1)

    def test_missing_extra_and_invalid_packs_rejected(self):
        first = self.publish()
        file = self.candidate / "b.json"
        original = file.read_bytes()
        for variant in (None, b"{", original):
            with self.subTest(variant=variant):
                if variant is None:
                    file.unlink()
                else:
                    file.write_bytes(variant)
                if variant == original:
                    (self.candidate / "unexpected.json").write_bytes(original)
                with self.assertRaises(kp.PublicationError):
                    self.publish(first)
                self.assertEqual(self.active(), first)

    def test_stale_expected_revision_rejected(self):
        first = self.publish()
        with self.assertRaises(kp.PublicationError):
            self.publish()
        self.assertEqual(self.active(), first)

    def test_same_revision_reuses_snapshot_without_replacing_pointer(self):
        first = self.publish()
        with patch.object(kp, "_activate", side_effect=AssertionError("unexpected activation")):
            self.assertEqual(self.publish(first), first)
        self.assertEqual(len(list((self.store / "revisions").iterdir())), 1)

    def test_pointer_replace_failure_leaves_active_revision_and_allows_retry(self):
        first = self.publish()
        self.write("a", "no")
        self.write("b", "no")
        with patch.object(kp.os, "replace", side_effect=OSError("injected")):
            with self.assertRaises(OSError):
                self.publish(first)
        self.assertEqual(self.active(), first)
        self.assertEqual(len(list((self.store / "revisions").iterdir())), 2)
        self.assertNotEqual(self.publish(first), first)
        self.assertFalse((self.store / "publication.lock").exists())

    def test_failure_after_pointer_replacement_requires_inspection(self):
        first = self.publish()
        self.write("a", "no")
        self.write("b", "no")
        sync = kp._sync_dir

        def fail_after_replace(path):
            if path == self.store and (self.store / "active").read_text() != first:
                raise OSError("sync after replacement")
            sync(path)

        with patch.object(kp, "_sync_dir", side_effect=fail_after_replace):
            with self.assertRaisesRegex(OSError, "sync after replacement"):
                self.publish(first)
        current = self.active()
        self.assertNotEqual(current, first)
        with self.assertRaises(kp.PublicationError):
            self.publish(first)
        self.assertEqual(self.publish(current), current)

    def test_tampering_detected_without_silent_fallback(self):
        first = self.publish()
        self.write("a", "no")
        self.write("b", "no")
        second = self.publish(first)
        (self.store / "revisions" / second / "a.json").write_bytes(b"{}")
        with self.assertRaises(kp.PublicationError):
            self.active()
        self.assertEqual((self.store / "active").read_text(), second)

    def test_corrupt_pointer_and_traversal_are_rejected(self):
        first = self.publish()
        with self.assertRaises(kp.PublicationError):
            kp.activate_revision(self.store, "../other", self.areas, expected=first)
        (self.store / "active").write_text("../other")
        with self.assertRaises(kp.PublicationError):
            self.active()

    def test_writer_lock_blocks_concurrent_or_interrupted_publication(self):
        first = self.publish()
        (self.store / "publication.lock").mkdir()
        with self.assertRaises(kp.PublicationError):
            self.publish(first)
        self.assertEqual(self.active(), first)

    def test_candidate_mutation_during_copy_is_rejected(self):
        first = self.publish()
        self.write("a", "no")
        self.write("b", "no")
        original = kp._write_file
        def mutate(path, data):
            original(path, data)
            if path.name == "a.json":
                self.write("a", "yes")
        with patch.object(kp, "_write_file", side_effect=mutate):
            with self.assertRaises(kp.PublicationError):
                self.publish(first)
        self.assertEqual(self.active(), first)

    def test_candidate_and_store_must_be_separate(self):
        with self.assertRaises(kp.PublicationError):
            kp.publish_collection(self.candidate / "nested", self.candidate, self.areas, expected=None)
        self.assertFalse((self.candidate / "nested").exists())


if __name__ == "__main__":
    unittest.main()
