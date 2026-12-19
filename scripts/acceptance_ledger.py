"""Offline acceptance ledger. No access to application data, model or network."""
import hashlib
import json
import math
import re
import sqlite3
import statistics
from contextlib import closing
from pathlib import Path

QUOTAS = {"sinapse": 2500, "coordination": 1500, "memory": 1000,
          "research": 1000, "validation": 1000, "governance": 1000,
          "integration": 1000, "performance": 500, "qwen_real": 500}
TERMINAL = ("passed", "failed", "error", "skipped", "blocked", "interrupted")
STATES = ("not_run", "running", *TERMINAL)
_TOKEN = re.compile(r"[a-zA-Z0-9_.:-]{1,96}")
_SCHEMA = """
CREATE TABLE run_metadata (id INTEGER PRIMARY KEY CHECK(id=1), identity TEXT NOT NULL);
CREATE TABLE cases (id TEXT PRIMARY KEY, family TEXT NOT NULL, spec TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'not_run', attempts INTEGER NOT NULL DEFAULT 0,
    duration_ms REAL, diagnostic TEXT);
"""


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)


def _token(value):
    return isinstance(value, str) and _TOKEN.fullmatch(value) is not None


def validate_manifest(cases, *, final=False):
    """Require distinct scenarios with frozen inputs and independently defined oracles."""
    if not isinstance(cases, list) or not cases:
        raise ValueError("Manifesto vazio ou inválido")
    ids, specs = set(), set()
    counts = dict.fromkeys(QUOTAS, 0)
    for case in cases:
        if (not isinstance(case, dict) or set(case) != {"id", "family", "scenario", "inputs", "oracle"}
                or not _token(case["id"]) or not _token(case["scenario"])
                or not _token(case["oracle"]) or case["family"] not in QUOTAS
                or not isinstance(case["inputs"], dict)):
            raise ValueError("Caso inválido")
        # Changing the oracle or ID alone does not make an identical input a new case.
        spec = _canonical([case["family"], case["scenario"], case["inputs"]])
        if case["id"] in ids or spec in specs:
            raise ValueError("Caso duplicado")
        ids.add(case["id"])
        specs.add(spec)
        counts[case["family"]] += 1
    if final and counts != QUOTAS:
        raise ValueError("Distribuição final diferente das 10.000 quotas")
    return hashlib.sha256(_canonical(sorted(cases, key=lambda c: c["id"])).encode()).hexdigest()


def _identity(cases, metadata, final):
    if (not isinstance(metadata, dict) or set(metadata) != {"commit", "environment", "configuration", "seed"}
            or not isinstance(metadata["commit"], str) or not re.fullmatch(r"[0-9a-f]{40}", metadata["commit"])
            or not isinstance(metadata["environment"], dict) or not metadata["environment"]
            or not isinstance(metadata["configuration"], dict) or type(metadata["seed"]) is not int):
        raise ValueError("Identidade de execução inválida")
    return _canonical({"format": 1, "manifest": validate_manifest(cases, final=final),
                       "final": final, "metadata": metadata})


class AcceptanceLedger:
    """One local ledger per run. Explicit recovery only; never rerun failed cases."""
    def __init__(self, directory, cases, metadata, *, final=False):
        self.directory = Path(directory)
        self.identity = _identity(cases, metadata, final)
        self.path = self.directory / "acceptance.sqlite3"
        self.directory.mkdir(parents=True, exist_ok=True)
        if self.path.is_symlink():
            raise ValueError("Registro inválido")
        # Exclusive creation prevents accidental initialization of an existing DB.
        try:
            with self.path.open("xb"):
                pass
        except FileExistsError:
            with closing(self._connect()) as db:
                row = db.execute("SELECT identity FROM run_metadata WHERE id=1").fetchone()
                if row != (self.identity,):
                    raise ValueError("Execução incompatível; use outro diretório")
                stored = db.execute("SELECT id,family,spec FROM cases ORDER BY id").fetchall()
                expected = sorted((c["id"], c["family"], _canonical(c)) for c in cases)
                if stored != expected:
                    raise ValueError("Manifesto persistido incompatível")
        else:
            with closing(self._connect()) as db, db:
                db.executescript("BEGIN IMMEDIATE;" + _SCHEMA)
                db.execute("INSERT INTO run_metadata VALUES(1,?)", (self.identity,))
                db.executemany("INSERT INTO cases(id,family,spec) VALUES(?,?,?)",
                               ((c["id"], c["family"], _canonical(c)) for c in cases))

    def _connect(self):
        return sqlite3.connect(self.path, timeout=5)

    def claim(self, case_id):
        """Atomically claim only a not-run case; return its attempt or None."""
        with closing(self._connect()) as db, db:
            row = db.execute("UPDATE cases SET status='running', attempts=attempts+1 "
                             "WHERE id=? AND status='not_run' RETURNING attempts", (case_id,)).fetchone()
            return row[0] if row else None

    def finish(self, case_id, attempt, status, duration_ms, diagnostic):
        if (status not in TERMINAL or status == "interrupted" or type(attempt) is not int or attempt < 1
                or type(duration_ms) not in (int, float) or not math.isfinite(duration_ms)
                or duration_ms < 0 or not _token(diagnostic)):
            raise ValueError("Resultado inválido")
        with closing(self._connect()) as db, db:
            cursor = db.execute("UPDATE cases SET status=?,duration_ms=?,diagnostic=? "
                                "WHERE id=? AND attempts=? AND status='running'",
                                (status, duration_ms, diagnostic, case_id, attempt))
            if cursor.rowcount != 1:
                raise ValueError("Caso não iniciado ou tentativa incompatível")

    def block_unstarted(self, family, diagnostic):
        """Record a missing prerequisite without simulating attempts or latency."""
        if family not in QUOTAS or not _token(diagnostic):
            raise ValueError("Bloqueio inválido")
        with closing(self._connect()) as db, db:
            return db.execute("UPDATE cases SET status='blocked',diagnostic=? "
                              "WHERE family=? AND status='not_run' AND attempts=0",
                              (diagnostic, family)).rowcount

    def mark_interrupted(self):
        """Only call after verifying the worker has stopped; no automatic reset."""
        with closing(self._connect()) as db, db:
            return db.execute("UPDATE cases SET status='interrupted',diagnostic='worker_interrupted' "
                              "WHERE status='running'").rowcount

    def retry_interrupted(self, case_id):
        """Explicitly permit a new attempt; never change pass/fail/error counts."""
        with closing(self._connect()) as db, db:
            return db.execute("UPDATE cases SET status='not_run',duration_ms=NULL,diagnostic=NULL "
                              "WHERE id=? AND status='interrupted'", (case_id,)).rowcount == 1

    def report(self):
        with closing(self._connect()) as db:
            rows = db.execute("SELECT id,family,status,attempts,duration_ms,diagnostic FROM cases ORDER BY id").fetchall()
        counts = dict.fromkeys(STATES, 0)
        families = {name: dict.fromkeys(STATES, 0) for name in QUOTAS}
        times = []
        records = []
        for case_id, family, status, attempts, duration, diagnostic in rows:
            counts[status] += 1
            families[family][status] += 1
            if duration is not None and status not in ("skipped", "blocked"):
                times.append(duration)
            records.append(dict(id=case_id, family=family, status=status, attempts=attempts,
                                duration_ms=duration, diagnostic=diagnostic))
        times.sort()
        return {"identity": json.loads(self.identity), "counts": counts, "families": families,
                "total": len(rows), "all_cases_passed": counts["passed"] == len(rows),
                "latency_ms": {"median": statistics.median(times),
                               "p95": times[math.ceil(len(times)*.95)-1]} if times else None,
                "cases": records}
