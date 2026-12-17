"""Pré-compilação opcional do interpretador. Nenhum código externo é aceito."""
from __future__ import annotations

import importlib.metadata
import json
import os
from pathlib import Path
import subprocess
import sys
import time

VERSIONS = {"wasi-python": "0.1.8", "wasmtime": "51.0.0", "psutil": "7.2.2"}


def installed():
    try:
        return all(importlib.metadata.version(name) == version for name, version in VERSIONS.items())
    except importlib.metadata.PackageNotFoundError:
        return False


def probe():
    if not installed():
        raise RuntimeError("Dependências opcionais incompatíveis.")
    # O cache contém código nativo. Manter o padrão privado do perfil local,
    # sem compartilhar entre máquinas nem importar o cache do pendrive.
    os.environ.pop("WASI_PYTHON_CACHE", None)
    from wasi_python import run
    result = run(["-c", "print(sum(i*i for i in range(10000)))"], root=False,
                 grants=(), mounts=(), import_path=(), env={}, stdin=b"", host=None,
                 tools=None, memory_bytes=256 * 1024**2, deadline_s=10, output_bytes=1024)
    if result.trapped or result.exit_code != 0 or result.stdout != b"333283335000\n":
        raise RuntimeError("O executor não confirmou o cálculo de verificação.")


def measure():
    start = time.perf_counter()
    subprocess.run([sys.executable, "-I", str(Path(__file__).resolve()), "--fixed-probe"],
                   timeout=420, check=True)
    return round((time.perf_counter() - start) * 1000, 2)


def prepare():
    if not installed():
        raise SystemExit("Instale requirements-wasi-lab.txt no ambiente opcional.")
    print("Preparando o interpretador para este computador...", flush=True)
    setup = measure()
    launches = [measure() for _ in range(3)]
    report = {"setup_ms": setup, "new_process_ms": launches,
              "target_5000_ms": max(launches) <= 5000}
    print("WASI_PREPARED " + json.dumps(report), flush=True)
    if not report["target_5000_ms"]:
        print("Aviso: a meta de 5 segundos não foi atingida em todas as tentativas.")
    return report


if __name__ == "__main__":
    if sys.argv[1:] == ["--fixed-probe"]:
        probe()
    elif sys.argv[1:] == ["--installed"]:
        raise SystemExit(0 if installed() else 1)
    elif not sys.argv[1:]:
        prepare()
    else:
        raise SystemExit("Argumento inválido.")
