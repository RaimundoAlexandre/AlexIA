"""Offline, manually approved incremental updates. No download or execution of packages."""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import re
import socket
import stat
import tempfile
import uuid
import zipfile

ROOT = Path(__file__).resolve().parents[1]
LIMIT = 32 * 1024**2
MAX_FILES = 128
ALLOWED = {"backend": {".py", ".json"}, "frontend": {".html", ".js", ".css", ".svg"},
           "scripts": {".py", ".ps1"}, "docs": {".md"}}
HEX = re.compile(r"[0-9a-f]{64}")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def version(data):
    match = re.search(rb'(?m)^version\s*=\s*"([0-9]+\.[0-9]+\.[0-9]+)"\s*$', data)
    if not match:
        raise ValueError("Versão inválida")
    return tuple(int(x) for x in match[1].split(b"."))


def checked_path(root, name):
    parts = name.split("/")
    if (not all(re.fullmatch(r"[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*", part)
                and part.split(".")[0].upper() not in
                {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
                 *(f"LPT{i}" for i in range(1, 10))} for part in parts)
            or (name not in {"requirements.txt", "pyproject.toml"} and
                (len(parts) < 2 or Path(name).suffix not in ALLOWED.get(parts[0], set())))
            or name == "scripts/update_package.py"):
        raise ValueError("Caminho fora do escopo: " + name)
    path = root
    for part in parts:
        path = path / part
        try:
            info = path.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 1024:
            raise ValueError("Link ou ponto de reanálise não permitido")
    if not path.parent.is_dir() or (path.exists() and not path.is_file()):
        raise ValueError("Destino não é arquivo em pasta existente")
    return path


def current(path):
    if not path.exists():
        return None
    if path.stat().st_size > LIMIT:
        raise ValueError("Arquivo original acima do limite")
    return path.read_bytes()


def plan(root, package, trusted_sha):
    if not HEX.fullmatch(trusted_sha) or package.stat().st_size > LIMIT:
        raise ValueError("Hash ou tamanho inválido")
    blob = package.read_bytes()
    if len(blob) > LIMIT or digest(blob) != trusted_sha:
        raise ValueError("Hash do pacote divergente")
    with zipfile.ZipFile(io.BytesIO(blob)) as archive:
        infos = archive.infolist()
        names = [x.filename for x in infos]
        if (len(infos) > MAX_FILES + 1 or len(set(n.casefold() for n in names)) != len(names)
                or sum(x.file_size for x in infos) > LIMIT
                or any(x.is_dir() or x.flag_bits & 1 or
                       stat.S_IFMT(x.external_attr >> 16) not in (0, stat.S_IFREG) for x in infos)
                or "manifest.json" not in names):
            raise ValueError("Pacote inválido")
        manifest = json.loads(archive.read("manifest.json"))
        if not isinstance(manifest, dict) or manifest.get("format") != 1:
            raise ValueError("Manifesto inválido")
        entries = manifest.get("files")
        if not isinstance(entries, list) or not 1 <= len(entries) <= MAX_FILES:
            raise ValueError("Lista de arquivos inválida")
        if any(not isinstance(e, dict) or not isinstance(e.get("path"), str) for e in entries):
            raise ValueError("Entrada inválida")
        paths = [e["path"] for e in entries]
        if (len(set(x.casefold() for x in paths)) != len(paths)
                or set(names) != {"manifest.json", *("files/" + n for n in paths)}
                or "pyproject.toml" not in paths):
            raise ValueError("Manifesto e pacote não correspondem")
        old_version = version(checked_path(root, "pyproject.toml").read_bytes())
        old = manifest.get("from")
        new = manifest.get("to")
        if not all(isinstance(v, str) and re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", v)
                   for v in (old, new)):
            raise ValueError("Versão inválida")
        if tuple(map(int, old.split("."))) != old_version or tuple(map(int, new.split("."))) <= old_version:
            raise ValueError("Versão de origem ou destino incompatível")
        result = []
        for e in entries:
            name = e["path"]
            path = checked_path(root, name)
            before = current(path)
            after = archive.read("files/" + name)
            if (e.get("before") != (None if before is None else digest(before))
                    or e.get("sha256") != digest(after)):
                raise ValueError("Arquivo modificado ou hash divergente: " + name)
            if name == "pyproject.toml" and version(after) != tuple(map(int, new.split("."))):
                raise ValueError("Versão de destino não corresponde")
            result.append((name, before, after))
        return result


def atomic_write(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as file:
        temp = Path(file.name)
        file.write(data)
        file.flush()
        os.fsync(file.fileno())
    try:
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def require_closed(root):
    if (root / "Logs/server.pid").exists():
        raise ValueError("Encerre a AlexIA e verifique o PID antes da atualização")
    for port in (8765, 8081):
        with socket.socket() as sock:
            sock.settimeout(0.2)
            if sock.connect_ex(("127.0.0.1", port)) == 0:
                raise ValueError("Serviço local ainda ativo")


def apply(root, package, sha):
    # The operator must keep the application closed throughout maintenance.
    require_closed(root)
    backup_root = root / "Update/Backups"
    backup_root.mkdir(parents=True, exist_ok=True)
    if backup_root.resolve() != backup_root.absolute() or any(
        getattr(p.lstat(), "st_file_attributes", 0) & 1024
        for p in (root / "Update", backup_root)):
        raise ValueError("Diretório de backup inválido")
    lock = backup_root / ".maintenance.lock"
    lock.mkdir()
    try:
        entries = plan(root, package, sha)
        transaction = backup_root / uuid.uuid4().hex
        transaction.mkdir()
        journal = []
        for i, (name, before, after) in enumerate(entries):
            if before is not None:
                atomic_write(transaction / f"{i}.bak", before)
            journal.append({"path": name, "before": None if before is None else digest(before),
                            "after": digest(after), "backup": f"{i}.bak"})
        atomic_write(transaction / "journal.json", json.dumps(journal).encode())
        atomic_write(transaction / "state", b"applying")
        try:
            for name, before, after in entries:
                path = checked_path(root, name)
                if current(path) != before:
                    raise ValueError("Arquivo mudou durante a atualização")
                atomic_write(path, after)
        except Exception:
            restore(root, transaction)
            raise
        atomic_write(transaction / "state", b"applied")
        return transaction
    finally:
        lock.rmdir()


def restore(root, transaction):
    if transaction.resolve().parent != (root / "Update/Backups").resolve():
        raise ValueError("Backup fora da instalação")
    if transaction.is_symlink() or not re.fullmatch(r"[a-f0-9]{32}", transaction.name):
        raise ValueError("Identificador de backup inválido")
    journal = json.loads((transaction / "journal.json").read_bytes())
    items = []
    for i, e in enumerate(journal):
        path = checked_path(root, e["path"])
        original = None if e["before"] is None else (transaction / f"{i}.bak").read_bytes()
        if original is not None and digest(original) != e["before"]:
            raise ValueError("Backup corrompido")
        existing = current(path)
        if (None if existing is None else digest(existing)) not in (e["before"], e["after"]):
            raise ValueError("Arquivo alterado após atualização: " + e["path"])
        items.append((path, original))
    for path, original in reversed(items):
        if original is None:
            path.unlink(missing_ok=True)
        else:
            atomic_write(path, original)
    atomic_write(transaction / "state", b"restored")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("verify", "apply", "rollback"))
    parser.add_argument("item")
    parser.add_argument("--sha256")
    parser.add_argument("--approve", action="store_true")
    args = parser.parse_args()
    if args.action == "rollback":
        if not args.approve or not re.fullmatch(r"[a-f0-9]{32}", args.item):
            parser.error("Rollback exige ID e --approve")
        require_closed(ROOT)
        # An interrupted apply may leave a maintenance lock. Recover only
        # after the operator confirms that no other updater is running.
        backup = ROOT / "Update/Backups"
        lock = backup / ".maintenance.lock"
        lock.mkdir()
        try:
            restore(ROOT, backup / args.item)
        finally:
            lock.rmdir()
        print("Rollback concluído.")
        return
    if not args.sha256:
        parser.error("Informe SHA-256 obtido de uma fonte confiável e independente do pacote")
    package = Path(args.item)
    changes = plan(ROOT, package, args.sha256.lower())
    for name, old, new in changes:
        print(("NOVO" if old is None else "ALTERAR"), name, len(new), "bytes")
    if args.action == "apply":
        if not args.approve:
            parser.error("Aplicação exige --approve e AlexIA fechada")
        print("Backup:", apply(ROOT, package, args.sha256.lower()).name)


if __name__ == "__main__":
    main()
