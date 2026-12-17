"""Backup e ensaio de restauração local. Nunca substitui uma base existente."""
from __future__ import annotations

import argparse
from contextlib import closing
from datetime import datetime
from pathlib import Path
import sqlite3
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.core.database import initialize_database  # noqa: E402
from backend.core.paths import DB_PATH  # noqa: E402

BACKUPS = DB_PATH.parent / "backups"


def _check(db):
    if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
        raise ValueError("Falha de integridade.")
    if db.execute("PRAGMA foreign_key_check").fetchone():
        raise ValueError("Referências inconsistentes.")
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if not {"conversations", "messages"} <= tables:
        raise ValueError("Banco incompatível com AlexIA.")
    # Uma chave estrangeira válida pode apontar para uma mensagem de outro chat.
    # O SQLite não conhece essa restrição lógica da aplicação.
    if "conversation_memory" in tables:
        invalid = db.execute(
            "SELECT 1 FROM conversation_memory AS cm "
            "JOIN messages AS m ON m.id=cm.source_message_id "
            "WHERE m.conversation_id<>cm.conversation_id LIMIT 1"
        ).fetchone()
        if invalid:
            raise ValueError("Memória com fonte pertencente a outra conversa.")
    return {name: db.execute(f"SELECT count(*) FROM {name}").fetchone()[0]
            for name in ("messages", "conversations", "user_preferences",
                         "assistant_feedback_learning_signals", "assistant_feedback_lessons")
            if name in tables}


def _copy(source: Path, target: Path):
    deadline = time.monotonic() + 120

    def bounded(status, remaining, total):
        if remaining and time.monotonic() > deadline:
            raise TimeoutError("Tempo limite da cópia excedido.")

    with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        with closing(sqlite3.connect(target)) as dst:
            db.backup(dst, pages=256, progress=bounded, sleep=.05)
            return _check(dst)


def verify(source: Path, folder: Path, *, keep=False):
    """Exercitar migrações numa segunda cópia. A primeira permanece intacta."""
    if not source.is_file():
        raise FileNotFoundError(source)
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        backup = Path(tmp) / "backup.sqlite3"
        restored = Path(tmp) / "alexia.sqlite3"
        initial = _copy(source, backup)
        _copy(backup, restored)
        initialize_database(restored)
        initialize_database(restored)
        with closing(sqlite3.connect(restored)) as db:
            after = _check(db)
        if any(after[name] < n for name, n in initial.items()):
            raise ValueError("A restauração perdeu registros.")
        if keep:
            # Um diretório novo impede sobrescrever qualquer cópia existente.
            dest = folder / datetime.now().strftime("ensaio-%Y%m%d-%H%M%S-%f")
            dest.mkdir(exist_ok=False)
            backup.rename(dest / backup.name)
            restored.rename(dest / restored.name)
            return after, dest
        return after, None


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=DB_PATH)
    parser.add_argument("--keep", action="store_true",
                        help="Preservar as duas cópias privadas em data/backups.")
    args = parser.parse_args()
    counts, destination = verify(args.source, BACKUPS, keep=args.keep)
    print("Restauração validada em cópia separada.", counts)
    if destination:
        print("Cópias locais com dados privados em", destination)
