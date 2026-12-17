"""Optional WASI wheelhouse and automatic offline environment repair."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import uuid

ROOT = Path(__file__).resolve().parents[1]
LIMIT = 1024**3
VERSIONS = {"wasi-python": "0.1.8", "wasmtime": "51.0.0", "psutil": "7.2.2"}


def sha(path):
    with path.open("rb") as stream:
        h = hashlib.sha256()
        for block in iter(lambda: stream.read(1024**2), b""):
            h.update(block)
        return h.hexdigest()


def marker(root):
    return root / "Configuracoes/python_executor.json"


def opted_in(root):
    try:
        return json.loads(marker(root).read_text(encoding="utf-8")) == {"format": 1, "enabled": True}
    except (OSError, ValueError):
        return False


def wheelhouse(root):
    return root / "Aplicativo/Runtime/PythonWASI/wheels"


def interpreter(root):
    return root / ".venv-wasi" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def validate_wheels(folder, requirements):
    """Integrity of a locally prepared bundle, not a publisher signature."""
    try:
        if folder.is_symlink() or not folder.is_dir():
            return False
        manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        if manifest["requirements"] != sha(requirements):
            return False
        files = manifest["wheels"]
        if not isinstance(files, dict) or not 1 <= len(files) <= 32:
            return False
        paths = list(folder.iterdir())
        if {p.name for p in paths} != {"manifest.json", *files}:
            return False
        total = 0
        for name, expected in files.items():
            if Path(name).name != name or not name.endswith(".whl") or "\\" in name:
                return False
            path = folder / name
            if path.is_symlink() or not path.is_file():
                return False
            total += path.stat().st_size
            if total > LIMIT or sha(path) != expected:
                return False
        return True
    except (OSError, ValueError, KeyError, TypeError):
        return False


def pip_env():
    # Prevent machine-specific pip configuration from introducing extra indexes.
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("PIP_")}
    env["PIP_CONFIG_FILE"] = os.devnull
    return env


def pip_run(python, args):
    subprocess.run([str(python), "-I", "-m", "pip", "--disable-pip-version-check",
                    *args], env=pip_env(), check=True, timeout=300)


def download(root):
    requirements = root / "requirements-wasi-lab.txt"
    folder = wheelhouse(root)
    if validate_wheels(folder, requirements):
        return
    if folder.exists() or folder.is_symlink():
        raise RuntimeError("Pacotes locais inválidos. Preserve a pasta e revise-a antes de preparar novamente.")
    folder.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="wasi-wheels-", dir=folder.parent) as temp:
        staging = Path(temp)
        pip_run(sys.executable, ["download", "--only-binary=:all:", "--index-url",
                                 "https://pypi.org/simple", "-d", str(staging),
                                 "-r", str(requirements)])
        wheels = list(staging.glob("*.whl"))
        if not wheels or len(wheels) > 32 or sum(p.stat().st_size for p in wheels) > LIMIT:
            raise RuntimeError("Pacotes excedem os limites ou estão ausentes.")
        (staging / "manifest.json").write_text(json.dumps({
            "requirements": sha(requirements), "wheels": {p.name: sha(p) for p in wheels},
        }), encoding="utf-8")
        if not validate_wheels(staging, requirements):
            raise RuntimeError("Falha ao validar pacotes locais.")
        staging.rename(folder)


def ready(root):
    """Check the actual interpreter, base Python and exact pinned versions."""
    python = interpreter(root)
    if not python.is_file() or python.is_symlink() and os.name == "nt":
        return False
    probe = (
        "import importlib.metadata as m, json, sys;"
        "print(json.dumps([sys.prefix,sys.base_prefix,list(sys.version_info[:3]),"
        "{n:m.version(n) for n in ('wasi-python','wasmtime','psutil')}]))"
    )
    try:
        p = subprocess.run([str(python), "-I", "-c", probe], capture_output=True,
                           text=True, encoding="utf-8", timeout=15, check=True)
        prefix, base, version, installed = json.loads(p.stdout)
        return (Path(prefix).resolve() == (root / ".venv-wasi").resolve()
                and Path(base).resolve() == Path(sys.base_prefix).resolve()
                and version == list(sys.version_info[:3]) and installed == VERSIONS)
    except (OSError, ValueError, TypeError, subprocess.SubprocessError):
        return False


def check_closed():
    # Do not repair the environment while an existing server may use it.
    with socket.socket() as sock:
        sock.settimeout(0.3)
        if sock.connect_ex(("127.0.0.1", 8765)) == 0:
            raise RuntimeError("Encerre a AlexIA antes de preparar o executor.")


def fixed_probe(root):
    # Exercise the same worker and settings as actual execution, without guest files.
    p = subprocess.run([str(interpreter(root)), "-I", str(root / "scripts/python_wasi_worker.py")],
                       input=json.dumps({"source": "print(sum(range(101)))"}),
                       text=True, encoding="utf-8", capture_output=True, cwd=root,
                       timeout=150, check=True)
    result = json.loads(p.stdout)
    if (result.get("stdout") != "5050\n" or result.get("exit_code") != 0
            or result.get("trapped") or result.get("truncated")):
        raise RuntimeError("O worker não confirmou o cálculo de verificação.")


def ensure(root):
    if ready(root):
        return False
    check_closed()
    requirements = root / "requirements-wasi-lab.txt"
    folder = wheelhouse(root)
    if not validate_wheels(folder, requirements):
        raise RuntimeError("Pacotes offline ausentes ou inválidos; preparação explícita necessária.")
    env = root / ".venv-wasi"
    if env.is_symlink() or (env.exists() and not (env / "pyvenv.cfg").is_file()):
        raise RuntimeError("Ambiente anterior não reconhecido.")
    previous = root / (".venv-wasi-anterior-" + uuid.uuid4().hex)
    if env.exists():
        env.rename(previous)
    try:
        subprocess.run([sys.executable, "-I", "-m", "venv", str(env)], check=True, timeout=120)
        pip_run(interpreter(root), ["install", "--no-index", "--only-binary=:all:",
                                    "--find-links", str(folder), "-r", str(requirements)])
        pip_run(interpreter(root), ["check"])
        if not ready(root):
            raise RuntimeError("Ambiente reconstruído incompatível.")
        fixed_probe(root)
    except BaseException:
        if env.exists():
            env.rename(root / (".venv-wasi-incompleta-" + uuid.uuid4().hex))
        if previous.exists():
            previous.rename(env)
        raise
    if previous.exists():
        # Preserve the former environment rather than deleting user files.
        print("[AlexIA] Ambiente anterior preservado:", previous.name, flush=True)
    return True


def enable(root, *, offline=False):
    check_closed()
    if not offline:
        download(root)
    elif not validate_wheels(wheelhouse(root), root / "requirements-wasi-lab.txt"):
        raise RuntimeError("Pacotes offline ausentes ou inválidos.")
    rebuilt = ensure(root)
    if not rebuilt:
        fixed_probe(root)
    path = marker(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
    try:
        temporary.write_text(json.dumps({"format": 1, "enabled": True}), encoding="utf-8")
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def startup(root):
    # Never download at application startup; failure disables only this tool.
    if not opted_in(root):
        return False
    ensure(root)
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("enable", "startup"))
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    try:
        if args.action == "enable":
            enable(ROOT, offline=args.offline)
            print("[AlexIA] Executor experimental preparado para os próximos inícios.")
        elif not startup(ROOT):
            return 2
        return 0
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        print("[AlexIA] Executor indisponível:", str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
