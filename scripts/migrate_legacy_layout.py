"""One-time migration from the versioned AlexIA_0.3 subfolder to the stable app root.

The script has no third-party dependencies so it can run before the virtualenv
is moved or created. It never overwrites conflicting user data.
"""
from __future__ import annotations

import argparse
import socket
import sys
from pathlib import Path
from typing import Callable

LEGACY_DIRECTORY = "AlexIA_0.3"
PROTECTED_PORTS = (8765, 8081)
CHUNK_SIZE = 1024 * 1024
MAX_COMPARE_SIZE = 32 * 1024 * 1024


def _port_is_open(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.25):
            return True
    except OSError:
        return False


def _same_file_content(source: Path, destination: Path) -> bool:
    if source.stat().st_size != destination.stat().st_size:
        return False
    if source.stat().st_size > MAX_COMPARE_SIZE:
        return False

    with source.open("rb") as left, destination.open("rb") as right:
        while True:
            left_chunk = left.read(CHUNK_SIZE)
            right_chunk = right.read(CHUNK_SIZE)
            if left_chunk != right_chunk:
                return False
            if not left_chunk:
                return True


def _reject_unsafe_entries(legacy_root: Path) -> None:
    for item in legacy_root.rglob("*"):
        if item.is_symlink():
            raise RuntimeError(
                f"A migração encontrou um link simbólico e foi interrompida: {item}"
            )
        if item.name.casefold() == ".git":
            raise RuntimeError(
                f"A migração encontrou uma pasta .git dentro da estrutura antiga: {item}"
            )


def _build_plan(
    source: Path,
    destination: Path,
    moves: list[tuple[Path, Path]],
    duplicates: list[Path],
    root: Path,
) -> None:
    cursor = destination
    while cursor != root:
        if cursor.is_symlink():
            raise RuntimeError(
                f"O destino contém um link simbólico; nenhum arquivo foi movido: {cursor}"
            )
        cursor = cursor.parent

    if destination.is_symlink():
        raise RuntimeError(
            f"O destino contém um link simbólico; nenhum arquivo foi movido: {destination}"
        )

    if not destination.exists():
        moves.append((source, destination))
        return

    if source.is_dir() and destination.is_dir():
        for child in sorted(source.iterdir(), key=lambda item: item.name.casefold()):
            _build_plan(child, destination / child.name, moves, duplicates, root)
        return

    if source.is_file() and destination.is_file():
        if _same_file_content(source, destination):
            duplicates.append(source)
            return

    raise FileExistsError(
        "Conflito de migração: o destino já existe com conteúdo diferente. "
        f"Nenhum arquivo foi movido. Origem: {source} | Destino: {destination}"
    )


def _remove_empty_legacy_directories(legacy_root: Path) -> None:
    directories = [
        item for item in legacy_root.rglob("*")
        if item.is_dir() and not item.is_symlink()
    ]
    directories.sort(key=lambda item: len(item.parts), reverse=True)

    for directory in directories:
        try:
            directory.rmdir()
        except OSError:
            pass

    try:
        legacy_root.rmdir()
    except OSError:
        pass


def migrate_legacy_layout(
    root: Path,
    *,
    port_checker: Callable[[int], bool] | None = None,
) -> dict[str, object]:
    """Move local, non-versioned files from AlexIA_0.3 into the stable root."""
    root = root.resolve()
    legacy_root = root / LEGACY_DIRECTORY

    if not legacy_root.exists():
        return {
            "status": "not_needed",
            "moved_items": 0,
            "deduplicated_items": 0,
            "legacy_remaining": False,
        }
    if legacy_root.is_symlink() or not legacy_root.is_dir():
        raise RuntimeError(f"A origem antiga não é uma pasta segura: {legacy_root}")

    check_port = port_checker or _port_is_open
    busy_ports = [port for port in PROTECTED_PORTS if check_port(port)]
    if busy_ports:
        ports = ", ".join(str(port) for port in busy_ports)
        raise RuntimeError(
            "A migração foi cancelada porque há serviços ativos nas portas "
            f"{ports}. Encerre a AlexIA e tente novamente."
        )

    _reject_unsafe_entries(legacy_root)

    moves: list[tuple[Path, Path]] = []
    duplicates: list[Path] = []
    for child in sorted(legacy_root.iterdir(), key=lambda item: item.name.casefold()):
        _build_plan(child, root / child.name, moves, duplicates, root)

    # All conflicts are found before the first move. Same-volume rename keeps
    # large GGUF/runtime files from being copied or downloaded again.
    for source, destination in moves:
        destination.parent.mkdir(parents=True, exist_ok=True)
        source.rename(destination)

    for duplicate in duplicates:
        duplicate.unlink()

    _remove_empty_legacy_directories(legacy_root)

    return {
        "status": "migrated",
        "moved_items": len(moves),
        "deduplicated_items": len(duplicates),
        "legacy_remaining": legacy_root.exists(),
        "legacy_path": str(legacy_root),
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Migra dados locais da antiga pasta AlexIA_0.3 para a raiz AlexIA."
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parents[1],
        help="Raiz estável da aplicação (uso avançado/testes).",
    )
    args = parser.parse_args()

    try:
        result = migrate_legacy_layout(args.root)
    except (OSError, RuntimeError) as exc:
        print(f"[AlexIA] Migração não concluída: {exc}", file=sys.stderr)
        return 1

    if result["status"] == "not_needed":
        print("[AlexIA] Estrutura da aplicação já está na raiz estável.")
        return 0

    print(
        "[AlexIA] Migração concluída: "
        f"{result['moved_items']} item(ns) movido(s), "
        f"{result['deduplicated_items']} duplicado(s) idêntico(s) consolidado(s)."
    )
    if result["legacy_remaining"]:
        print(
            "[AlexIA] A pasta antiga ainda contém itens não vazios. "
            "Eles foram preservados para inspeção: "
            f"{result['legacy_path']}"
        )
    else:
        print("[AlexIA] A pasta antiga ficou vazia e foi removida.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
