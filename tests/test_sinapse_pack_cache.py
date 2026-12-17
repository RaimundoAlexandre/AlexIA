"""Test pack changes using disposable, real SQLite indexes."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.memory import sinapse as sn


class SinapsePackCacheTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.packs = self.root / "pacotes"
        self.indexes = self.root / "índices"
        self.packs.mkdir()
        self.path = self.packs / "programacao.json"
        self.data = {
            "version": 1, "reviewed": "2026-12-17", "expires": "2027-12-17",
            "records": [{"id": "python-range", "state": "approved",
                         "keys": ["range", "python"], "note": "Referência A",
                         "source": "https://docs.python.org/3/", "claim": "range",
                         "value": "exclusive"}],
        }
        self.write_pack()
        for name, value in (("PACKS", self.packs), ("INDEXES", self.indexes)):
            switch = patch.object(sn, name, value)
            switch.start()
            self.addCleanup(switch.stop)
        sn._prepare.cache_clear()
        self.addCleanup(sn._prepare.cache_clear)

    def write_pack(self):
        self.path.write_text(json.dumps(self.data, ensure_ascii=False), encoding="utf-8")

    def notes(self):
        return [ref.note for _, ref in sn._matches("programacao", {"python", "range"}, "2026-12-17")]

    def test_update_same_size_and_timestamp_without_manual_reset(self):
        self.assertEqual(self.notes(), ["Referência A"])
        previous = self.path.stat()
        self.data["records"][0]["note"] = "Referência B"
        self.write_pack()
        os.utime(self.path, ns=(previous.st_atime_ns, previous.st_mtime_ns))
        self.assertEqual(self.path.stat().st_size, previous.st_size)
        self.assertEqual(self.notes(), ["Referência B"])

    def test_return_to_previous_revision_rebuilds_index(self):
        self.assertEqual(self.notes(), ["Referência A"])
        self.data["records"][0]["note"] = "Referência B"
        self.write_pack()
        self.assertEqual(self.notes(), ["Referência B"])
        self.data["records"][0]["note"] = "Referência A"
        self.write_pack()
        self.assertEqual(self.notes(), ["Referência A"])

    def test_revoked_record_is_no_longer_available(self):
        self.assertTrue(self.notes())
        self.data["records"][0]["state"] = "pending"
        self.write_pack()
        self.assertEqual(self.notes(), [])

    def test_invalid_or_missing_pack_does_not_reuse_old_snapshot(self):
        self.assertTrue(self.notes())
        self.path.write_text("{", encoding="utf-8")
        with self.assertRaises(ValueError):
            self.notes()
        self.path.unlink()
        with self.assertRaises(OSError):
            self.notes()
        self.write_pack()
        self.assertEqual(self.notes(), ["Referência A"])

    def test_unchanged_pack_reuses_index_without_rebuild(self):
        self.assertTrue(self.notes())
        with patch.object(sn, "_build", side_effect=AssertionError("unexpected rebuild")):
            for _ in range(10):
                self.assertEqual(self.notes(), ["Referência A"])

    def test_missing_index_is_rebuilt(self):
        self.assertTrue(self.notes())
        (self.indexes / "programacao.sqlite3").unlink()
        self.assertEqual(self.notes(), ["Referência A"])

    def test_cache_remains_bounded_across_installations(self):
        for number in range(len(sn.ROUTES) + 2):
            index = self.root / f"index-{number}"
            sn._prepare("programacao", self.packs, index)
        self.assertLessEqual(len(sn._PREPARED), len(sn.ROUTES))


if __name__ == "__main__":
    unittest.main()
