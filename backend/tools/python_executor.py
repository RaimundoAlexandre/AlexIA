"""Experimental manual Python execution; no native execution fallback."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
from threading import Lock

from backend.core.paths import ROOT_DIR

MAX_SOURCE = 16000
HOST_TIMEOUT = 150
_lock = Lock()


class ExecutorUnavailable(RuntimeError):
    pass


class ExecutorBusy(RuntimeError):
    pass


def interpreter(root: Path) -> Path:
    return root / ".venv-wasi" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def status(root: Path = ROOT_DIR) -> dict:
    enabled = os.environ.get("ALEXIA_ENABLE_EXPERIMENTAL_PYTHON") == "1"
    installed = interpreter(root).is_file() and (root / "scripts/python_wasi_worker.py").is_file()
    return {"enabled": enabled, "installed": installed, "available": enabled and installed,
            "experimental": True, "max_source": MAX_SOURCE}


def execute(source: str, root: Path = ROOT_DIR) -> dict:
    if not isinstance(source, str) or not source.strip() or len(source) > MAX_SOURCE:
        raise ValueError("Código vazio ou acima do limite.")
    if not status(root)["available"]:
        raise ExecutorUnavailable("Executor experimental desativado ou não preparado.")
    if not _lock.acquire(blocking=False):
        raise ExecutorBusy("Já existe uma execução de código.")
    try:
        try:
            result = subprocess.run(
                [str(interpreter(root)), "-I", str(root / "scripts/python_wasi_worker.py")],
                input=json.dumps({"source": source}, ensure_ascii=True),
                text=True, encoding="utf-8", capture_output=True, cwd=root,
                timeout=HOST_TIMEOUT, check=False,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except subprocess.TimeoutExpired as exc:
            raise ExecutorUnavailable("Tempo máximo do processo excedido.") from exc
        except OSError as exc:
            raise ExecutorUnavailable("Não foi possível iniciar o executor isolado.") from exc
        if result.returncode != 0 or len(result.stdout) > 250000:
            raise ExecutorUnavailable("Executor não retornou um resultado válido.")
        try:
            data = json.loads(result.stdout)
            if (not isinstance(data, dict) or
                    not all(isinstance(data.get(k), str) and len(data[k]) <= 16384
                            for k in ("stdout", "stderr")) or
                    data.get("exit_code") is not None and type(data["exit_code"]) is not int or
                    data.get("trapped") is not None and not isinstance(data["trapped"], str) or
                    not isinstance(data.get("truncated"), bool)):
                raise ValueError("Formato inválido")
        except (ValueError, TypeError) as exc:
            raise ExecutorUnavailable("Resultado do executor inválido.") from exc
        return data
    finally:
        _lock.release()
