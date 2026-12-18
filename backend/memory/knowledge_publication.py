"""Publish explicitly curated, immutable SINAPSE collection revisions offline."""
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile

from backend.memory.knowledge_audit import audit_collection

MAX_REVISIONS = 8
MAX_RETAINED_BYTES = 64 * 1024 * 1024
_REQUIRED_CONTENT = b"sinapse-published-v1\n"


class PublicationError(ValueError):
    """An invalid candidate, revision, or publication precondition."""


def _areas(areas):
    names = tuple(sorted(set(areas)))
    if not names or not all(re.fullmatch(r"[a-z][a-z0-9_-]{0,63}", name) for name in names):
        raise PublicationError("Áreas inválidas.")
    return names


def _revision_id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-f0-9]{64}", value):
        raise PublicationError("Identificador de revisão inválido.")
    return value


def _sync_dir(path):
    # Directory fsync is available on POSIX, not via portable stdlib on Windows.
    if os.name != "nt":
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def _write_file(path, data):
    with path.open("xb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())


def _read_collection(directory, names):
    if directory.is_symlink() or not directory.is_dir():
        raise PublicationError("Pasta da revisão inválida ou ausente.")
    expected = {f"{name}.json" for name in names}
    if {p.name for p in directory.iterdir()} != expected:
        raise PublicationError("A coleção deve conter exatamente os pacotes configurados.")
    contents = {}
    remaining = MAX_RETAINED_BYTES
    for name in names:
        file = directory / f"{name}.json"
        if file.is_symlink() or not file.is_file():
            raise PublicationError("Pacote inválido.")
        with file.open("rb") as handle:
            size = os.fstat(handle.fileno()).st_size
            if size > remaining:
                raise PublicationError("Coleção excede o limite de armazenamento.")
            raw = handle.read(size + 1)
        if len(raw) != size:
            raise PublicationError("Pacote alterado durante a leitura.")
        contents[name] = raw
        remaining -= len(raw)
    return contents


def _snapshot_revision(contents):
    hashes = {name: hashlib.sha256(raw).hexdigest() for name, raw in contents.items()}
    return hashlib.sha256(json.dumps(hashes, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _collection_revision(directory, names):
    return _snapshot_revision(_read_collection(directory, names))

def _validated_revision(directory, names):
    revision = _collection_revision(directory, names)
    report = audit_collection(directory, names)
    if not report["ok"]:
        raise PublicationError("Coleção reprovada na auditoria estrutural ou de conflitos.")
    if _collection_revision(directory, names) != revision:
        raise PublicationError("Coleção alterada durante a auditoria.")
    return revision


def _required_path(store):
    return store.with_name(store.name + ".required")


def _publication_required(store):
    marker = _required_path(store)
    if marker.is_symlink():
        raise PublicationError("Marcador de publicação inválido.")
    try:
        with marker.open("rb") as handle:
            value = handle.read(len(_REQUIRED_CONTENT) + 1)
    except FileNotFoundError:
        return False
    if value != _REQUIRED_CONTENT:
        raise PublicationError("Marcador de publicação inválido.")
    return True


def _ensure_publication_required(store):
    # Persist before activation, outside the revision directory. A partial
    # marker after interruption fails closed; never remove it automatically.
    if not _publication_required(store):
        _write_file(_required_path(store), _REQUIRED_CONTENT)
    _sync_dir(store.parent)


def _active_id(store):
    pointer = store / "active"
    if pointer.is_symlink():
        raise PublicationError("Indicador de revisão inválido.")
    try:
        value = pointer.read_bytes()
    except FileNotFoundError:
        return None
    try:
        return _revision_id(value.decode("ascii"))
    except UnicodeError as exc:
        raise PublicationError("Indicador de revisão inválido.") from exc


def inspect_active(store, areas):
    """Return the verified active revision, or None for an uninitialized store."""
    store = Path(store)
    names = _areas(areas)
    revision = _active_id(store)
    if revision is None and _publication_required(store):
        raise PublicationError("Revisão publicada ausente; restauração necessária.")
    if revision is not None:
        if _validated_revision(store / "revisions" / revision, names) != revision:
            raise PublicationError("A revisão ativa não corresponde ao conteúdo.")
    return revision


def read_active_snapshot(store, areas):
    """Pin and verify the exact bytes of one published collection.

    Only a nonexistent store without a publication marker permits use of the
    bundled collection. An
    incomplete or damaged store must not silently reactivate older facts.
    The publisher has already audited the collection; its digest is not
    a signature or proof of the accuracy of its claims.
    """
    store = Path(store)
    try:
        store.lstat()
    except FileNotFoundError:
        if _publication_required(store):
            raise PublicationError("Repositório publicado ausente; restauração necessária.")
        return None
    if store.is_symlink() or not store.is_dir():
        raise PublicationError("Repositório de revisões inválido.")
    revision = _active_id(store)
    if revision is None:
        raise PublicationError("Repositório sem revisão ativa.")
    contents = _read_collection(store / "revisions" / revision, _areas(areas))
    if _snapshot_revision(contents) != revision:
        raise PublicationError("A revisão ativa não corresponde ao conteúdo.")
    return contents


@contextmanager
def _writer(store):
    store.mkdir(parents=True, exist_ok=True)
    lock = store / "publication.lock"
    try:
        lock.mkdir()
    except FileExistsError as exc:
        raise PublicationError("Publicação ocupada ou interrompida; verificar o bloqueio.") from exc
    try:
        yield
    finally:
        lock.rmdir()


def _check_expected(store, names, expected):
    if expected is not None:
        _revision_id(expected)
    if inspect_active(store, names) != expected:
        raise PublicationError("A revisão ativa mudou; publicação recusada.")


def retention_status(store, areas):
    """Report retained revision counts and logical bytes, without deleting files."""
    store = Path(store)
    names = _areas(areas)
    active = inspect_active(store, names)
    directory = store / "revisions"
    if directory.is_symlink():
        raise PublicationError("Pasta de revisões inválida.")
    revisions = []
    if directory.exists():
        for entry in sorted(directory.iterdir()):
            revision = _revision_id(entry.name)
            if entry.is_symlink() or not entry.is_dir():
                raise PublicationError("Revisão retida inválida.")
            if {p.name for p in entry.iterdir()} != {f"{name}.json" for name in names}:
                raise PublicationError("Revisão retida incompleta.")
            size = 0
            for name in names:
                file = entry / f"{name}.json"
                if file.is_symlink() or not file.is_file():
                    raise PublicationError("Pacote retido inválido.")
                size += file.stat().st_size
            revisions.append({"revision": revision, "bytes": size, "active": revision == active})
    return {"active_revision": active, "revisions": revisions,
            "retained_bytes": sum(item["bytes"] for item in revisions),
            "max_revisions": MAX_REVISIONS, "max_bytes": MAX_RETAINED_BYTES}


def _check_capacity(store, names, revision, size):
    status = retention_status(store, names)
    if any(item["revision"] == revision for item in status["revisions"]):
        return
    if (len(status["revisions"]) >= MAX_REVISIONS
            or status["retained_bytes"] + size > MAX_RETAINED_BYTES):
        raise PublicationError("Limite de revisões atingido; manutenção offline necessária.")


def _activate(store, revision):
    # A failed replacement leaves the old pointer intact. A failure after
    # replacement is indeterminate to the caller: inspect before retrying.
    with tempfile.TemporaryDirectory(prefix="pointer-", dir=store) as tmp:
        staged = Path(tmp) / "active"
        _write_file(staged, revision.encode("ascii"))
        os.replace(staged, store / "active")
        _sync_dir(store)


def publish_collection(store, candidate, areas, *, expected):
    """Publish a complete curated snapshot with compare-and-swap activation.

    Never edit a published revision or silently restore an old one. The
    caller supplies the expected active ID (None only for initial setup).
    """
    store, candidate = Path(store).resolve(), Path(candidate).resolve()
    names = _areas(areas)
    if store == candidate or store in candidate.parents or candidate in store.parents:
        raise PublicationError("Separe a coleção candidata do repositório de revisões.")
    with _writer(store):
        _check_expected(store, names, expected)
        source = _read_collection(candidate, names)
        source_revision = _snapshot_revision(source)
        _check_capacity(store, names, source_revision, sum(map(len, source.values())))
        revisions = store / "revisions"
        revisions.mkdir(exist_ok=True)
        _sync_dir(store)
        with tempfile.TemporaryDirectory(prefix="staging-", dir=store) as tmp:
            staged = Path(tmp) / "collection"
            staged.mkdir()
            for name in names:
                _write_file(staged / f"{name}.json", source[name])
            revision = _validated_revision(staged, names)
            if revision != source_revision or _collection_revision(candidate, names) != source_revision:
                raise PublicationError("A coleção candidata mudou durante a cópia.")
            destination = revisions / revision
            if destination.exists() or destination.is_symlink():
                if _validated_revision(destination, names) != revision:
                    raise PublicationError("Revisão existente adulterada.")
            else:
                _sync_dir(staged)
                staged.rename(destination)
                _sync_dir(revisions)
            _ensure_publication_required(store)
            if revision != expected:
                _activate(store, revision)
            return revision


def activate_revision(store, revision, areas, *, expected):
    """Explicitly reactivate a previously published and revalidated revision."""
    store = Path(store).resolve()
    names = _areas(areas)
    revision = _revision_id(revision)
    with _writer(store):
        _check_expected(store, names, expected)
        if _validated_revision(store / "revisions" / revision, names) != revision:
            raise PublicationError("Revisão selecionada não corresponde ao conteúdo.")
        _ensure_publication_required(store)
        if revision != expected:
            _activate(store, revision)
        return revision
