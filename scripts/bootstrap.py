"""Validação local antes de iniciar. Não depende dos pacotes da aplicação."""
from __future__ import annotations

import hashlib
import importlib.metadata
import os
from pathlib import Path
import socket
import subprocess
import sys
import uuid

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = Path(__file__).resolve()


def python_path(env):
    return env / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def check_install(requirements):
    """Use o leitor de requisitos do próprio pip, sem executar instalação."""
    from pip._vendor.packaging.requirements import Requirement
    for line in requirements.read_text(encoding="utf-8").splitlines():
        line = line.partition("#")[0].strip()
        if not line:
            continue
        item = Requirement(line)
        if item.marker is None or item.marker.evaluate():
            if importlib.metadata.version(item.name) not in item.specifier:
                return False
    for module in ("fastapi", "uvicorn", "psutil", "pydantic", "pyflakes.checker", "websockets"):
        __import__(module)
    return True


def ready(python, requirements):
    if not python.is_file():
        return False
    try:
        return subprocess.run([str(python), "-I", str(SCRIPT), "--check", str(requirements)],
                              stderr=subprocess.DEVNULL, timeout=60).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def wheel_folder(root, requirements):
    # Pip verifica as tags de ABI e plataforma ao selecionar os arquivos.
    digest = hashlib.sha256(requirements.read_bytes()).hexdigest()[:16]
    return root / "data" / "cache" / "wheels" / digest


def download(python, requirements, folder):
    folder.mkdir(parents=True, exist_ok=True)
    subprocess.run([str(python), "-I", "-m", "pip", "--disable-pip-version-check",
                    "download", "--only-binary=:all:", "-d", str(folder),
                    "-r", str(requirements)], check=True)


def install(python, requirements, folder, offline):
    pip = [str(python), "-I", "-m", "pip", "--disable-pip-version-check", "install"]
    args = ["-r", str(requirements)]
    if folder.is_dir():
        local = pip + ["--no-index", "--only-binary=:all:", "--find-links", str(folder)] + args
        if subprocess.run(local).returncode == 0:
            return
    if offline:
        raise RuntimeError("Pacotes locais insuficientes para este Python. Prepare o modo offline.")
    print("[AlexIA] Instalando dependências ausentes ou incompatíveis...", flush=True)
    subprocess.run(pip + args, check=True)


def prepare(root, *, offline=False, make_offline=False):
    requirements = root / "requirements.txt"
    folder = wheel_folder(root, requirements)
    env = root / ".venv"
    python = python_path(env)
    if make_offline:
        download(Path(sys.executable), requirements, folder)
        return "pacotes offline preparados"
    if ready(python, requirements):
        return "ambiente pronto"
    if sys.version_info < (3, 10):
        raise RuntimeError("Use Python 3.10 ou superior.")
    if env.is_symlink() or (env.exists() and not (env / "pyvenv.cfg").is_file()):
        raise RuntimeError("Pasta .venv não reconhecida. Nenhum arquivo foi movido.")
    if offline and not folder.is_dir():
        raise RuntimeError("Pacotes offline ausentes para esta versão.")
    # Uma instalação incompleta ou movida não pode inutilizar o ambiente anterior.
    # Criar no destino definitivo preserva os caminhos dos scripts gerados pelo pip.
    previous = root / (".venv-anterior-" + uuid.uuid4().hex)
    if env.exists():
        with socket.socket() as probe:
            probe.settimeout(0.5)
            if probe.connect_ex(("127.0.0.1", 8765)) == 0:
                raise RuntimeError("Encerre a AlexIA antes de reparar o ambiente.")
        env.rename(previous)
    try:
        subprocess.run([sys.executable, "-I", "-m", "venv", str(env)], check=True)
        install(python, requirements, folder, offline)
        if not ready(python, requirements):
            raise RuntimeError("O ambiente criado não passou pela verificação.")
    except BaseException:
        if env.exists():
            env.rename(root / (".venv-incompleta-" + uuid.uuid4().hex))
        if previous.exists():
            previous.rename(env)
        raise
    if previous.exists():
        print(f"Ambiente anterior preservado em {previous.name}")
    return "ambiente preparado"


if __name__ == "__main__":
    if sys.argv[1:2] == ["--check"]:
        raise SystemExit(0 if check_install(Path(sys.argv[2])) else 1)
    if sys.argv[1:] not in ([], ["--offline"], ["--prepare-offline"]):
        raise SystemExit("Argumento inválido.")
    print("[AlexIA]", prepare(ROOT, offline="--offline" in sys.argv,
                             make_offline="--prepare-offline" in sys.argv))
