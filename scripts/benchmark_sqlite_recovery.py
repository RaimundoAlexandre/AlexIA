"""Compare SQLite journal modes on disposable databases, never on AlexIA data."""
import argparse
import json
import math
import platform
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import time
from contextlib import closing
from pathlib import Path


MODES = ("DELETE", "WAL")
SCHEMA = """
CREATE TABLE requests(id INTEGER PRIMARY KEY, status TEXT NOT NULL);
CREATE TABLE answers(id INTEGER PRIMARY KEY REFERENCES requests(id), content TEXT NOT NULL);
CREATE TABLE memory(request_id INTEGER PRIMARY KEY REFERENCES requests(id), content TEXT NOT NULL);
"""
# The worker receives only a disposable database path created by this benchmark.
WORKER = """
import os, sqlite3, sys
with sqlite3.connect(sys.argv[1], timeout=5) as db:
    db.execute('PRAGMA foreign_keys=ON')
    db.execute('PRAGMA synchronous=FULL')
    db.execute('PRAGMA cache_size=4')
    db.execute('BEGIN IMMEDIATE')
    for i in range(1, 97):
        db.execute('INSERT INTO answers VALUES(?,?)', (i, 'answer-' + str(i) + 'x'*4096))
        db.execute('INSERT INTO memory VALUES(?,?)', (i, 'memory-' + str(i) + 'y'*4096))
        db.execute("UPDATE requests SET status='completed' WHERE id=?", (i,))
    if sys.argv[2] == 'commit':
        db.commit()
    os._exit(73)
"""


def open_database(path, mode):
    db = sqlite3.connect(path, timeout=5)
    try:
        actual = db.execute(f"PRAGMA journal_mode={mode}").fetchone()[0].upper()
        if actual != mode:
            raise RuntimeError(f"Journal mode requested {mode}, obtained {actual}")
        db.execute("PRAGMA synchronous=FULL")
        db.execute("PRAGMA foreign_keys=ON")
        return db
    except BaseException:
        db.close()
        raise


def check_integrity(db):
    if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
        raise AssertionError("SQLite integrity_check failed")
    if db.execute("PRAGMA foreign_key_check").fetchall():
        raise AssertionError("SQLite foreign_key_check failed")


def check_recovered(db, committed):
    check_integrity(db)
    expected = [(i, "completed" if committed else "pending") for i in range(1, 97)]
    if db.execute("SELECT * FROM requests ORDER BY id").fetchall() != expected:
        raise AssertionError("Request states not recovered atomically")
    for table, prefix, pad in (("answers", "answer-", "x"), ("memory", "memory-", "y")):
        expected_rows = [(i, prefix + str(i) + pad*4096) for i in range(1, 97)] if committed else []
        if db.execute(f"SELECT * FROM {table} ORDER BY 1").fetchall() != expected_rows:
            raise AssertionError(f"Unexpected recovered rows in {table}")


def crash_case(path, mode, committed):
    with closing(open_database(path, mode)) as db:
        db.executescript(SCHEMA)
        db.executemany("INSERT INTO requests VALUES(?,'pending')", ((i,) for i in range(1, 97)))
        db.commit()
    child = subprocess.run([sys.executable, "-I", "-c", WORKER, str(path),
                            "commit" if committed else "rollback"],
                           capture_output=True, text=True, timeout=30)
    if child.returncode != 73:
        raise RuntimeError(f"Worker did not reach intended interruption: {child.returncode}: {child.stderr}")
    start = time.perf_counter_ns()
    with closing(sqlite3.connect(path, timeout=5)) as db:
        check_recovered(db, committed)
    return {"passed": True, "reopen_and_integrity_ms": (time.perf_counter_ns()-start)/1e6}


def distribution(samples):
    ordered = sorted(samples)
    return {"median_ms": round(statistics.median(ordered), 4),
            "p95_ms": round(ordered[math.ceil(.95*len(ordered))-1], 4)}


def measure_writes(path, mode, iterations):
    times = []
    with closing(open_database(path, mode)) as db:
        db.executescript(SCHEMA)
        for i in range(1, iterations+1):
            start = time.perf_counter_ns()
            with db:
                db.execute("INSERT INTO requests VALUES(?,'pending')", (i,))
                db.execute("INSERT INTO answers VALUES(?,?)", (i, "a"*512))
                db.execute("INSERT INTO memory VALUES(?,?)", (i, "m"*256))
                db.execute("UPDATE requests SET status='completed' WHERE id=?", (i,))
            times.append((time.perf_counter_ns()-start)/1e6)
        check_integrity(db)
        for table in ("requests", "answers", "memory"):
            if db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] != iterations:
                raise AssertionError("Committed rows missing")
        if db.execute("SELECT count(*) FROM requests WHERE status!='completed'").fetchone()[0]:
            raise AssertionError("Incomplete request")
        live_bytes = sum(p.stat().st_size for p in path.parent.glob(path.name + "*"))
    closed_bytes = sum(p.stat().st_size for p in path.parent.glob(path.name + "*"))
    return {**distribution(times), "iterations": iterations,
            "live_bytes": live_bytes, "closed_bytes": closed_bytes}


def run(directory, iterations=100):
    if type(iterations) is not int or not 1 <= iterations <= 1000:
        raise ValueError("Use 1 to 1000 iterations")
    report = {"platform": platform.system(), "python": platform.python_version(),
              "sqlite": sqlite3.sqlite_version, "synchronous": "FULL",
              "scope": "Synthetic disposable databases; process exit, not physical media removal",
              "modes": {}}
    with tempfile.TemporaryDirectory(prefix="alexia-sqlite-", dir=directory) as tmp:
        root = Path(tmp)
        for mode in MODES:
            report["modes"][mode] = {
                "writes": measure_writes(root / f"{mode}-writes.db", mode, iterations),
                "interrupted_before_commit": crash_case(root / f"{mode}-before.db", mode, False),
                "interrupted_after_commit": crash_case(root / f"{mode}-after.db", mode, True),
            }
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=Path.cwd(), help="Volume for temporary databases")
    parser.add_argument("--iterations", type=int, default=100)
    args = parser.parse_args()
    print(json.dumps(run(args.directory, args.iterations), indent=2))
