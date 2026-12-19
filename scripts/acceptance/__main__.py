"""Run the fixed acceptance manifest in a fresh, isolated directory."""
import argparse
import csv
import json
import math
import platform
import socket
import sqlite3
import statistics
import subprocess
import sys
import time
from collections import defaultdict
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

import psutil

from scripts.acceptance import checks, model
from scripts.acceptance.corpus import manifest
from scripts.acceptance.storage import integrity, isolated
from scripts.acceptance.ledger import AcceptanceLedger, validate_manifest
from scripts.acceptance.sinapse_cases import FIXTURE_DAY, SEED

ROOT = Path(__file__).resolve().parents[2]
FROZEN = "086fea6c77ad1bb0fd135a53c55cfc469e3176252f8dc0a39aa701890db2fb57"
COLUMNS = ("id", "family", "scenario", "oracle", "status", "attempts", "duration_ms", "diagnostic",
           "operation_ms", "database_bytes", "prompt_tokens", "completion_tokens")


def revision():
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()
    if Path(git("rev-parse", "--show-toplevel")).resolve() != ROOT or git("status", "--porcelain"):
        raise ValueError("Execute em uma cópia Git limpa da AlexIA.")
    return git("rev-parse", "HEAD")


@contextmanager
def offline():
    def denied(*args, **kwargs):
        raise checks.Mismatch("network_forbidden")
    with (patch.object(socket.socket, "connect", denied),
          patch.object(socket.socket, "connect_ex", denied),
          patch.object(socket, "getaddrinfo", denied)):
        yield


def execute(case, env):
    family = case["family"]
    env.metrics = {}
    start = time.perf_counter_ns()
    status, code = "passed", "ok"
    try:
        if family == "sinapse":
            code = checks.check_sinapse(case)
        elif family == "qwen_real":
            model.evaluate(case["inputs"], env.metrics)
        else:
            handler = {"coordination": checks.coordination, "research": checks.research,
                       "validation": checks.validation, "memory": env.memory, "governance": env.governance,
                       "integration": env.integration, "performance": env.performance}[family]
            handler(case["scenario"], case["inputs"])
    except checks.Mismatch as exc:
        status, code = "failed", str(exc)
    except Exception as exc:
        status, code = "error", type(exc).__name__
    return status, (time.perf_counter_ns()-start)/1e6, code


def distribution(samples):
    ordered = sorted(samples)
    return {"count": len(samples), "median": statistics.median(ordered),
            "p95": ordered[math.ceil(.95*len(ordered))-1]}


def summarize(report, cases, measurements):
    latency = defaultdict(list)
    operations = defaultdict(list)
    specs = {c["id"]: c for c in cases}
    for row in report["cases"]:
        spec = specs[row["id"]]
        row.update(scenario=spec["scenario"], oracle=spec["oracle"], **measurements.get(row["id"], {}))
        if row["status"] in ("passed", "failed", "error"):
            latency[row["family"]].append(row["duration_ms"])
        if row["status"] == "passed" and "operation_ms" in row:
            operations[row["scenario"]].append(row["operation_ms"])
    report["family_ms"] = {k: distribution(v) for k, v in latency.items()}
    report["operation_ms"] = {k: distribution(v) for k, v in operations.items()}
    report["executed"] = sum(map(len, latency.values()))
    return report


def export(directory, report):
    with (directory / "cases.csv").open("x", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(report["cases"])
    with (directory / "report.json").open("x", encoding="utf-8") as handle:
        json.dump(report, handle, allow_nan=False, ensure_ascii=False, indent=2)


def run(directory, with_qwen=False):
    commit = revision()
    directory = directory.resolve()
    if directory.is_relative_to(ROOT):
        raise ValueError("Escolha um diretório novo fora do repositório.")
    cases = manifest()
    if validate_manifest(cases, final=True) != FROZEN:
        raise ValueError("Manifesto diferente da versão congelada.")
    configuration = model.preflight(with_qwen)
    metadata = {"commit": commit, "seed": SEED,
                "configuration": {"fixture_day": FIXTURE_DAY, "qwen": configuration,
                                  "research": "simulated", "integration_model": "simulated"},
                "environment": {"python": platform.python_version(), "os": platform.system(),
                                "machine": platform.machine(), "sqlite": sqlite3.sqlite_version,
                                "psutil": psutil.__version__}}
    directory.mkdir(parents=True, exist_ok=False)
    ledger = AcceptanceLedger(directory, cases, metadata, final=True)
    if "blocked" in configuration:
        ledger.block_unstarted("qwen_real", configuration["blocked"])
    process = psutil.Process()
    start = time.perf_counter()
    cpu = time.process_time()
    rss = [process.memory_info().rss]
    measurements = {}
    with isolated() as env:
        def record(case):
            key = case["id"]
            attempt = ledger.claim(key)
            if attempt is None:
                raise RuntimeError("Tentativa duplicada")
            status, duration, code = execute(case, env)
            ledger.finish(key, attempt, status, duration, code)
            if env.metrics:
                measurements[key] = env.metrics
            if status != "passed":
                print(key, status, code, flush=True)
            if int(key.split(":")[1]) % 50 == 0:
                rss.append(process.memory_info().rss)
        with offline():
            for case in cases:
                if case["family"] != "qwen_real":
                    record(case)
        if "blocked" not in configuration:
            for case in cases:
                if case["family"] == "qwen_real":
                    record(case)
    rss.append(process.memory_info().rss)
    resources = {"elapsed_s": time.perf_counter()-start, "cpu_s": time.process_time()-cpu,
                 "rss_start_bytes": rss[0], "rss_end_bytes": rss[-1], "rss_sample_max_bytes": max(rss),
                 "ledger_bytes": ledger.path.stat().st_size}
    if revision() != commit or validate_manifest(cases, final=True) != FROZEN:
        raise RuntimeError("Código ou entradas alterados durante a execução.")
    integrity(ledger.path)
    report = summarize(AcceptanceLedger(directory, cases, metadata, final=True).report(), cases, measurements)
    report["resources"] = resources
    export(directory, report)
    return report


def exit_status(report):
    if report["counts"]["failed"] or report["counts"]["error"]:
        return 1
    return 0 if report["all_cases_passed"] and report["identity"]["final"] else 2


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="Novo diretório externo para os resultados")
    parser.add_argument("--qwen", action="store_true", help="Usar o Qwen local já iniciado na porta 8081")
    args = parser.parse_args()
    report = run(args.directory, args.qwen)
    print(json.dumps({k: v for k, v in report.items() if k != "cases"}, indent=2))
    return exit_status(report)


if __name__ == "__main__":
    sys.exit(main())
