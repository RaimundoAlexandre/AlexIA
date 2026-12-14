import csv
import io
import shutil
import subprocess
from typing import Any

import psutil


def _read_gpu_metrics() -> dict[str, Any] | None:
    """Read NVIDIA GPU metrics through nvidia-smi when available."""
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


def get_system_resources() -> dict[str, Any]:
    """Return a best-effort snapshot of CPU, RAM and NVIDIA GPU resources."""
    virtual_memory = psutil.virtual_memory()
    cpu_percent = psutil.cpu_percent(interval=0.1)
    gpu = _read_gpu_metrics()

    return {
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
