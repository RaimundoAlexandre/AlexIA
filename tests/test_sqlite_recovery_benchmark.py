import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from scripts.benchmark_sqlite_recovery import check_integrity, check_recovered, run, SCHEMA


class SQLiteRecoveryBenchmarkTests(unittest.TestCase):
    def test_both_modes_recover_before_and_after_commit_and_clean_up(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = run(Path(tmp), 8)
            self.assertEqual(set(report["modes"]), {"DELETE", "WAL"})
            for mode in report["modes"].values():
                self.assertTrue(mode["interrupted_before_commit"]["passed"])
                self.assertTrue(mode["interrupted_after_commit"]["passed"])
                self.assertEqual(mode["writes"]["iterations"], 8)
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_invalid_iterations_rejected(self):
        for n in (0, -1, 1001, True):
            with self.subTest(n=n), self.assertRaises(ValueError):
                run(Path.cwd(), n)

    def test_logical_foreign_key_corruption_is_detected(self):
        with closing(sqlite3.connect(":memory:")) as db:
            db.executescript(SCHEMA)
            db.execute("INSERT INTO answers VALUES(1,'orphan')")
            with self.assertRaisesRegex(AssertionError, "foreign_key_check"):
                check_integrity(db)

    def test_partial_transaction_is_not_mistaken_for_recovery(self):
        with closing(sqlite3.connect(":memory:")) as db:
            db.executescript(SCHEMA)
            db.executemany("INSERT INTO requests VALUES(?,'pending')", ((i,) for i in range(1, 97)))
            db.execute("INSERT INTO answers VALUES(1,'partial')")
            with self.assertRaisesRegex(AssertionError, "Unexpected recovered rows"):
                check_recovered(db, False)


if __name__ == "__main__":
    unittest.main()
