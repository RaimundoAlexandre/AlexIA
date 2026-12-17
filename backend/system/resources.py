import copy
from functools import lru_cache
import csv
import io
import platform
import shutil
import subprocess
import threading
import time
from typing import Any, Callable

import psutil


# Establish the first CPU sampling baseline now, so the first API snapshot
# reports a real interval instead of psutil's initial placeholder value.
try:
    psutil.cpu_percent(interval=None)
except (psutil.Error, OSError):
    pass


# The dashboard polls every few seconds. Reusing one snapshot avoids repeating
# operating-system queries and launching nvidia-smi for every API request.
# Keep the cache shorter than the dashboard's 5-second polling interval,
# so each visible refresh normally receives a newly collected snapshot.
RESOURCE_CACHE_TTL_SECONDS = 4.0


class _ResourceSnapshotCache:
    """Thread-safe cache shared by the API and the local model resource policy."""

    def __init__(
        self,
        ttl_seconds: float = RESOURCE_CACHE_TTL_SECONDS,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self._ttl_seconds = max(0.0, float(ttl_seconds))
        self._clock = clock or time.monotonic
        self._lock = threading.Lock()
        self._snapshot: dict[str, Any] | None = None
        self._sampled_at = 0.0

    def get(
        self,
        collector: Callable[[], dict[str, Any]],
        *,
        force_refresh: bool = False,
    ) -> dict[str, Any]:
        # Keep collection inside the lock so simultaneous requests share one
        # refresh instead of running duplicate GPU and system queries.
        with self._lock:
            now = self._clock()
            is_fresh = (
                self._snapshot is not None
                and now - self._sampled_at < self._ttl_seconds
            )
            if is_fresh and not force_refresh:
                return copy.deepcopy(self._snapshot)

            snapshot = collector()
            self._snapshot = copy.deepcopy(snapshot)
            self._sampled_at = self._clock()
            return copy.deepcopy(self._snapshot)


_resource_cache = _ResourceSnapshotCache()


def _read_gpu_metrics() -> dict[str, Any] | None:
    """Read NVIDIA GPU metrics through the driver-provided nvidia-smi utility."""
    executable = shutil.which("nvidia-smi")
    if not executable:
        return None

    command = [
        executable,
        "--query-gpu=name,memory.total,memory.used,memory.free,utilization.gpu",
        "--format=csv,noheader,nounits",
    ]
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=3,
            check=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        rows = list(csv.reader(io.StringIO(completed.stdout)))
        if not rows:
            return None
        row = [value.strip() for value in rows[0]]
        if len(row) < 5:
            return None
        return {
            "name": row[0],
            "memory_total_mb": int(float(row[1])),
            "memory_used_mb": int(float(row[2])),
            "memory_free_mb": int(float(row[3])),
            "utilization_percent": int(float(row[4])),
            "available": True,
        }
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return None


def _read_cpu_model() -> str | None:
    """Read the processor marketing name from Windows, with a platform fallback."""
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"HARDWARE\DESCRIPTION\System\CentralProcessor\0",
        ) as key:
            value, _ = winreg.QueryValueEx(key, "ProcessorNameString")
        model = " ".join(str(value).split())
        if model:
            return model
    except (ImportError, OSError, ValueError, TypeError):
        pass

    try:
        reported = " ".join(str(platform.processor() or "").split())
    except (OSError, ValueError):
        return None
    return reported or None


@lru_cache(maxsize=1)
def _system_identity() -> tuple[str, str, str, str | None]:
    """Stable for the lifetime of this process; never cache CPU/RAM/GPU usage."""
    return (platform.system(), platform.version(), platform.machine(), _read_cpu_model())


def _collect_system_resources() -> dict[str, Any]:
    """Collect one best-effort snapshot from the OS and NVIDIA driver."""
    virtual_memory = psutil.virtual_memory()

    # interval=None uses psutil's non-blocking delta sampler. The previous
    # interval=0.1 call paused the API thread for 100 ms on every refresh.
    cpu_percent = psutil.cpu_percent(interval=None)
    gpu = _read_gpu_metrics()
    operating_system, operating_system_version, machine, cpu_model = _system_identity()

    return {
        "system": {
            "operating_system": operating_system,
            "operating_system_version": operating_system_version,
            "machine": machine,
            "cpu_model": cpu_model,
        },
        "cpu": {
            "usage_percent": round(cpu_percent, 1),
            "logical_cores": psutil.cpu_count(logical=True) or 1,
            "physical_cores": psutil.cpu_count(logical=False),
        },
        "memory": {
            "total_mb": round(virtual_memory.total / (1024 * 1024)),
            "available_mb": round(virtual_memory.available / (1024 * 1024)),
            "used_percent": round(virtual_memory.percent, 1),
        },
        "gpu": gpu,
        "monitoring": {
            "cpu": True,
            "memory": True,
            "gpu": gpu is not None,
        },
    }


def get_system_resources(*, force_refresh: bool = False) -> dict[str, Any]:
    """Return a shared CPU/RAM/GPU snapshot without blocking for CPU sampling.

    Set force_refresh=True when a fresh reading is important, for example
    immediately before starting the local model.
    """
    return _resource_cache.get(
        _collect_system_resources,
        force_refresh=force_refresh,
    )
