"""Console portátil. O servidor só lê recursos locais com integridade fixada."""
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


def bundle(root=ROOT):
    return root / "Aplicativo" / "Pacotes" / f"pyodide-{VERSION}.tgz"


def available(root=ROOT):
    package = bundle(root)
    if package.exists() or package.is_symlink():
        return not package.is_symlink() and package.is_file()
    directory = folder(root)
    return not directory.is_symlink() and all(
        (directory / name).is_file() and not (directory / name).is_symlink() for name in FILES
    )


def _verified(data, name):
    if hashlib.sha256(data).hexdigest() != FILES[name]:
        raise ValueError(f"Falha de integridade em {name}.")
    return data


def checked_file(directory, name):
    if name not in FILES:
        raise ValueError("Arquivo desconhecido.")
    path = directory / name
    if directory.is_symlink() or path.is_symlink() or not path.is_file():
        raise ValueError("Arquivo do console ausente.")
    with path.open("rb") as stream:
        return _verified(stream.read(LIMIT + 1), name)


def _read_package(stream, names):
    package = stream.read(LIMIT + 1)
    if hashlib.sha512(package).digest() != base64.b64decode(INTEGRITY):
        raise ValueError("Pacote Pyodide inválido. Restaure a cópia original da AlexIA.")
    wanted = {"package/" + name: name for name in names}
    result = {}
    with tarfile.open(fileobj=io.BytesIO(package), mode="r:gz") as archive:
        for entry in archive:
            name = wanted.pop(entry.name, None)
            if name is None:
                continue
            if not entry.isfile() or not 0 < entry.size <= LIMIT:
                raise ValueError("Item inválido.")
            with archive.extractfile(entry) as item:
                result[name] = _verified(item.read(LIMIT + 1), name)
            if not wanted:
                return result
    raise ValueError("Pacote Pyodide incompleto.")


def _local_files(root, names):
    path = bundle(root)
    if path.is_symlink():
        raise ValueError("Caminho inválido para o pacote Pyodide.")
    if path.exists():
        if not path.is_file():
            raise ValueError("Arquivo do console ausente.")
        with path.open("rb") as stream:
            return _read_package(stream, names)
    # Suporte às instalações anteriores, preparadas antes da inclusão do pacote.
    return {name: checked_file(folder(root), name) for name in names}


def runtime_file(name, root=ROOT):
    if name not in FILES:
        raise ValueError("Arquivo desconhecido.")
    return _local_files(root, (name,))[name]


def prepare(root=ROOT, *, offline=False):
    target = folder(root)
    path = bundle(root)
    if offline or path.exists() or path.is_symlink() or target.exists() or target.is_symlink():
        _local_files(root, FILES)
        return
    with urllib.request.urlopen(URL, timeout=60) as response:
        files = _read_package(response, FILES)
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        stage = Path(tmp) / VERSION
        stage.mkdir()
        for name, data in files.items():
            (stage / name).write_bytes(data)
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
