"""Fixed-case resource benchmark for the optional Monty lab.

Measures actual wall time and sampled RSS, not an OS memory limit.
No user/model source, host callbacks, mounts, network or runtime installs.
"""
from __future__ import annotations

import json
import math
import platform
import statistics
import sys
import time

import psutil

from test_execution_lab import MontyLabTests, LIMITS, MAX_OUTPUT, verified_lab_binary
from pydantic_monty import CollectStreams

ITERATIONS = 30
SOURCE = "total = sum(i * i for i in range(10000))\nprint(total)\ntotal"
EXPECTED = 333283335000


def summary(values):
    ordered = sorted(values)
    return {
        "median": round(statistics.median(ordered), 3),
        "p95": round(ordered[math.ceil(len(ordered) * 0.95) - 1], 3),
        "max": round(ordered[-1], 3),
    }


def workers(root, baseline):
    return [p for p in root.children(recursive=True) if p not in baseline]


def await_cleanup(root, baseline, observed):
    deadline = time.monotonic() + 3.0
    while True:
        remaining = {p for p in observed.union(workers(root, baseline)) if p.is_running()}
        if not remaining:
            return
        if time.monotonic() >= deadline:
            raise RuntimeError(f"Worker cleanup exceeded 3 seconds: {sorted(p.pid for p in remaining)}")
        time.sleep(0.02)


def main():
    root = psutil.Process()
    baseline = set(root.children(recursive=True))
    lab = MontyLabTests()
    lab.binary = verified_lab_binary()
    total_ms, feed_ms, worker_rss, host_rss, cleanup_ms = [], [], [], [], []
    mib = 1024 ** 2
    start_rss = root.memory_info().rss / mib
    for _ in range(ITERATIONS):
        observed = set()
        rss_samples = []
        output = CollectStreams(max_bytes=MAX_OUTPUT)
        started = time.perf_counter()
        with lab.pool() as pool:
            with pool.checkout(limits=dict(LIMITS)) as session:
                active = workers(root, baseline)
                if not active:
                    raise RuntimeError("No subprocess observed during active session.")
                observed.update(active)
                rss_samples.append(sum(p.memory_info().rss for p in active) / mib)
                feed_start = time.perf_counter()
                value = session.feed_run(SOURCE, print_callback=output)
                feed_ms.append((time.perf_counter() - feed_start) * 1000)
                active = workers(root, baseline)
                observed.update(active)
                rss_samples.append(sum(p.memory_info().rss for p in active) / mib)
                if value != EXPECTED or "".join(
                    text for stream, text in output.output if stream == "stdout"
                ) != f"{EXPECTED}\n":
                    raise RuntimeError("Benchmark calculation or output mismatch.")
        total_ms.append((time.perf_counter() - started) * 1000)
        cleanup_start = time.perf_counter()
        await_cleanup(root, baseline, observed)
        cleanup_ms.append((time.perf_counter() - cleanup_start) * 1000)
        worker_rss.append(max(rss_samples))
        host_rss.append(root.memory_info().rss / mib)
    print(json.dumps({
        "benchmark": "Monty fixed-case cold execution and worker cleanup",
        "platform": platform.platform(),
        "python": sys.version.split()[0],
        "logical_cpu": psutil.cpu_count(),
        "system_ram_mib": round(psutil.virtual_memory().total / mib, 1),
        "iterations": ITERATIONS,
        "total_ms_including_startup_and_close": summary(total_ms),
        "feed_ms": summary(feed_ms),
        "sampled_worker_rss_mib": summary(worker_rss),
        "host_rss_before_mib": round(start_rss, 3),
        "host_rss_after_each_run_mib": summary(host_rss),
        "cleanup_wait_ms_after_pool_close": summary(cleanup_ms),
        "workers_remaining": len(workers(root, baseline)),
        "limitations": "RSS sampled only before and after feed; not actual peak, hard cap or memory leak proof. CI hardware is not the user's PC. No GPU or Qwen workload.",
    }, indent=2), flush=True)


if __name__ == "__main__":
    main()
