"""Arquivos locais do console. Só a preparação explícita pode baixar o pacote."""
from __future__ import annotations

import argparse
import base64
import hashlib
import io
from pathlib import Path
import tarfile
import tempfile
import urllib.request

ROOT = Path(__file__).resolve().parents[2]
VERSION = "314.0.8"
URL = f"https://registry.npmjs.org/pyodide/-/pyodide-{VERSION}.tgz"
INTEGRITY = "74Wq1kXOC+CCEzAfxuRAO701nAcCMLjf8NrwvWpu8S41dVMXwXmLQ05dYB+F4e46AdnGo0oq7YHSVUpHsoarLQ=="
FILES = {
    "pyodide.mjs": "1bb8cc14f9405aaa7cd4e00c12edd0a8539de9cc026618d6ee5a9663f367dc70",
    "pyodide.asm.mjs": "22514b8be6980e28a02c8b1d6387ce8dfe666fc4edf8d547cff5dce29ff4d972",
    "pyodide.asm.wasm": "e14d49ceca9b4a0e274ea918f3a898de2d3880b6e5573a6cfe1a2267ecc70329",
    "python_stdlib.zip": "2bd3394a145bfbbe5bbc9d9d6ab9136abbb986c6fef6c142b3a2962227aa5c28",
    "pyodide-lock.json": "5dc2fc119108bc148c7457dc86e7675b5c87e1cafd420b9c34c1eaef7b36c010",
}
LIMIT = 12 * 1024**2


def folder(root=ROOT):
    return root / "Aplicativo" / "Runtime" / "Pyodide" / VERSION


def checked_file(directory, name):
    if name not in FILES:
        raise ValueError("Arquivo desconhecido.")
    path = directory / name
    if directory.is_symlink() or path.is_symlink() or not path.is_file():
        raise ValueError("Arquivo do console ausente.")
    with path.open("rb") as stream:
        data = stream.read(LIMIT + 1)
    if hashlib.sha256(data).hexdigest() != FILES[name]:
        raise ValueError(f"Falha de integridade em {name}.")
    return data


def prepare(root=ROOT, *, offline=False):
    target = folder(root)
    if target.exists() or target.is_symlink() or offline:
        for name in FILES:
            checked_file(target, name)
        return
    with urllib.request.urlopen(URL, timeout=60) as response:
        package = response.read(LIMIT + 1)
    if hashlib.sha512(package).digest() != base64.b64decode(INTEGRITY):
        raise ValueError("Pacote Pyodide inválido.")
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        stage = Path(tmp) / VERSION
        stage.mkdir()
        with tarfile.open(fileobj=io.BytesIO(package), mode="r:gz") as archive:
            for name in FILES:
                entry = archive.getmember("package/" + name)
                if not entry.isfile() or not 0 < entry.size <= LIMIT:
                    raise ValueError("Item inválido.")
                with archive.extractfile(entry) as stream:
                    (stage / name).write_bytes(stream.read(LIMIT))
                checked_file(stage, name)
        stage.rename(target)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--offline", action="store_true")
    try:
        prepare(offline=parser.parse_args().offline)
    except (OSError, ValueError, KeyError, tarfile.TarError) as error:
        raise SystemExit(f"Console Python indisponível. {error}") from error
    print("Console Python pronto para uso offline.")
