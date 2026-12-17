"""Fixed WASI benchmark: repeat cold processes, warm calls, memory and cleanup.

No arbitrary input, host grants, persistent guest root, persistent cache,
callbacks, or network. No production integration. Each child is a fresh host
process; the guest is fresh on every run. OS filesystem caches are not flushed.
"""
from __future__ import annotations

import importlib.metadata
import json
import math
from pathlib import Path
import platform
import statistics
import subprocess
import sys
import tempfile
import threading
import time

import psutil

MIB = 1024 ** 2
COLD_PROCESSES = 3
WARM_CALCULATIONS = 30
SCIENTIFIC_CALLS = 5
OUTPUT = 16384
CALCULATION = "print(sum(i*i for i in range(10000)))"
SCIENTIFIC = (
    "import numpy as np\nimport pandas as pd\nfrom PIL import Image\n"
    "print(int(np.array([1,2,3]).sum()))\n"
    "print(int(pd.Series([1,2,3]).sum()))\n"
    "print(Image.new('RGB', (2,3)).size)"
)


def stats(values):
    ordered = sorted(values)
    return {
        "n": len(ordered),
        "min": round(ordered[0], 3),
        "median": round(statistics.median(ordered), 3),
        "mean": round(statistics.mean(ordered), 3),
        "p95_nearest_rank": round(ordered[math.ceil(len(ordered) * .95) - 1], 3),
        "max": round(ordered[-1], 3),
    }


def rss(process):
    return process.memory_info().rss / MIB


def child(cache):
    process = psutil.Process()
    before = rss(process)
    started = time.perf_counter()
    from wasi_python import run
    import_ms = (time.perf_counter() - started) * 1000
    after_import = rss(process)

    def call(code, expected):
        started = time.perf_counter()
        result = run(
            ["-c", code],
            root=False, grants=(), mounts=(), import_path=(), env={},
            stdin=b"", host=None, tools=None, cache_dir=cache,
            memory_bytes=256 * MIB, deadline_s=10.0, output_bytes=OUTPUT,
            fuel=None,
        )
        elapsed = (time.perf_counter() - started) * 1000
        if (result.trapped is not None or result.exit_code != 0
                or result.stdout != expected or result.truncated):
            raise RuntimeError(f"Fixed benchmark result mismatch: {result!r}")
        return elapsed

    cold = call(CALCULATION, b"333283335000\n")
    first_ready = time.perf_counter()
    after_cold = rss(process)
    warm = [call(CALCULATION, b"333283335000\n")
            for _ in range(WARM_CALCULATIONS)]
    after_calculations = rss(process)
    science = [call(SCIENTIFIC, b"6\n6\n(2, 3)\n")
               for _ in range(SCIENTIFIC_CALLS)]
    after_science = rss(process)
    time.sleep(2)
    memory = process.memory_info()
    cpu = process.cpu_times()
    peak = getattr(memory, "peak_wset", None)
    print(json.dumps({
        "first_ready": first_ready,
        "import_ms": import_ms,
        "cold_call_ms": cold,
        "warm_calculation_ms": warm,
        "scientific_call_ms": science,
        "rss_before_import_mib": before,
        "rss_after_import_mib": after_import,
        "rss_after_cold_mib": after_cold,
        "rss_after_warm_calculations_mib": after_calculations,
        "rss_after_scientific_mib": after_science,
        "rss_after_2s_idle_mib": memory.rss / MIB,
        "os_peak_working_set_mib": peak / MIB if peak is not None else None,
        "cpu_seconds": cpu.user + cpu.system,
        "children_before_exit": len(process.children(recursive=True)),
    }), flush=True)


def sample_process(process, done, samples, observed, errors):
    # Monitor from another process, so a host call holding the GIL cannot
    # suppress the samples. RSS still is sampled, not a hard resource cap.
    while not done.is_set():
        try:
            processes = [process, *process.children(recursive=True)]
            observed.update(processes)
            total = 0
            for p in processes:
                try:
                    total += rss(p)
                except psutil.NoSuchProcess:
                    pass
            samples.append(total)
        except psutil.NoSuchProcess:
            break
        except Exception as exc:
            errors.append(repr(exc))
            break
        done.wait(.05)


def measure(index, cache):
    started = time.perf_counter()
    proc = subprocess.Popen(
        [sys.executable, str(Path(__file__).resolve()), "--fixed-child", cache],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        encoding="utf-8", close_fds=True,
    )
    process = psutil.Process(proc.pid)
    samples, errors, observed = [], [], set()
    done = threading.Event()
    thread = threading.Thread(
        target=sample_process, args=(process, done, samples, observed, errors),
        daemon=True,
    )
    thread.start()
    try:
        out, err = proc.communicate(timeout=360)
    except subprocess.TimeoutExpired:
        # Stop the fixed laboratory process, never leave it running.
        for descendant in process.children(recursive=True):
            try:
                descendant.kill()
            except psutil.NoSuchProcess:
                pass
        proc.kill()
        proc.communicate(timeout=10)
        raise
    finally:
        done.set()
        thread.join(timeout=3)
    total_ms = (time.perf_counter() - started) * 1000
    if thread.is_alive() or errors or not samples:
        raise RuntimeError(f"Memory monitor failed: {errors}")
    if proc.returncode != 0:
        raise RuntimeError(f"Fixed child failed: {proc.returncode}: {err}")
    result = json.loads(out)
    result["startup_ms"] = (result.pop("first_ready") - started) * 1000
    # communicate() waited for this exact child and checked its exit code.
    # On Windows a retained handle can outlive execution. Check descendants
    # separately, preserving psutil's PID + creation-time identity checks.
    descendants = [p for p in observed if p != process and p.is_running()]
    _, alive = psutil.wait_procs(descendants, timeout=2)
    remaining = [p.pid for p in alive if p.is_running()]
    print(f"WASI_EXIT cycle={index} worker={proc.pid} exit={proc.returncode} "
          f"observed={len(observed)} children_before_exit={result['children_before_exit']} "
          f"remaining={remaining}", flush=True)
    if result["children_before_exit"] or remaining:
        raise RuntimeError(f"Unexpected residual processes: {remaining}")
    result.update({
        "iteration": index,
        "full_process_lifetime_ms": total_ms,
        "sampled_process_tree_peak_rss_mib": max(samples),
        "rss_sample_count": len(samples),
        "observed_processes_remaining": len(remaining),
    })
    print("WASI_CYCLE " + json.dumps(result), flush=True)
    return result


def installed_size(names):
    seen = set()
    total = 0
    for name in names:
        distribution = importlib.metadata.distribution(name)
        for relative in distribution.files or ():
            path = Path(distribution.locate_file(relative)).resolve()
            if path.is_file() and path not in seen:
                seen.add(path)
                total += path.stat().st_size
    return round(total / MIB, 3)


def main():
    versions = {name: importlib.metadata.version(name)
                for name in ("wasi-python", "wasmtime", "psutil")}
    if versions != {"wasi-python": "0.1.8", "wasmtime": "51.0.0", "psutil": "7.2.2"}:
        raise RuntimeError(f"Unexpected versions: {versions}")
    print("WASI_ENV " + json.dumps({
        "versions": versions,
        "platform": platform.platform(),
        "python": sys.version.split()[0],
        "logical_cpu": psutil.cpu_count(),
        "system_ram_mib": round(psutil.virtual_memory().total / MIB, 1),
        "installed_executor_package_mib": installed_size(("wasi-python", "wasmtime")),
        "compiled_disk_cache": "temporary private lab directory",
    }), flush=True)
    # Never reuse downloaded or shared native code. Prepare once per lab.
    with tempfile.TemporaryDirectory(prefix="alexia-wasi-") as cache:
        setup = measure(0, cache)
        size = sum(p.stat().st_size for p in Path(cache).rglob("*") if p.is_file())
        print("WASI_SETUP", setup["startup_ms"], "ms", size, "bytes", flush=True)
        results = [measure(i + 1, cache) for i in range(COLD_PROCESSES)]
    fields = (
        "import_ms", "cold_call_ms", "full_process_lifetime_ms",
        "rss_after_cold_mib", "rss_after_2s_idle_mib",
        "sampled_process_tree_peak_rss_mib", "cpu_seconds",
    )
    report = {field: stats([row[field] for row in results]) for field in fields}
    report["startup_ms"] = stats([row["startup_ms"] for row in results])
    report["setup_ms"] = setup["startup_ms"]
    report["cache_bytes"] = size
    report["within_target"] = report["startup_ms"]["max"] <= 5000
    for field in ("warm_calculation_ms", "scientific_call_ms"):
        report[field] = stats([value for row in results for value in row[field]])
    report["first_scientific_call_ms"] = stats([r["scientific_call_ms"][0] for r in results])
    report["later_scientific_calls_ms"] = stats(
        [v for r in results for v in r["scientific_call_ms"][1:]])
    report["cold_processes"] = len(results)
    report["successful_calls"] = len(results) * (1 + WARM_CALCULATIONS + SCIENTIFIC_CALLS)
    report["residual_observed_processes"] = sum(r["observed_processes_remaining"] for r in results)
    report["limitations"] = (
        "Fresh process, not fresh OS boot; filesystem caches can stay warm. "
        "Compilation/setup included in first run, not separately instrumented. "
        "P95 of three cold starts is the maximum, not a stable tail estimate. "
        "RSS samples and Windows peak working set are not committed memory limits. "
        "CI hardware, no Qwen/GPU workload, no production sandbox proof."
    )
    print("WASI_SUMMARY " + json.dumps(report), flush=True)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--fixed-child":
        child(sys.argv[2])
    elif not sys.argv[1:]:
        main()
    else:
        raise SystemExit("Only fixed laboratory modes are allowed.")
