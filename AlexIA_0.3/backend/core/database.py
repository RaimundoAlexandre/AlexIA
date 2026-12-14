import sqlite3
from contextlib import contextmanager

from backend.core.paths import DB_PATH, ensure_directories
from backend.memory.conversation_memory import ensure_memory_schema


@contextmanager
def connect():
    ensure_directories()
    db = sqlite3.connect(DB_PATH, timeout=15)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def initialize_database() -> None:
    with connect() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS conversations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
            updated_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
        );
        CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            conversation_id INTEGER NOT NULL,
            role TEXT NOT NULL CHECK(role IN ('user','assistant')),
            content TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
            FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );
        """)
        # Supports conversation history and latest-message lookups without
        # scanning the entire messages table for each conversation.
        db.execute(
            "CREATE INDEX IF NOT EXISTS idx_messages_conversation_id_id "
            "ON messages(conversation_id, id)"
        )
        defaults = {
            "mode": "hybrid",
            "provider": "demo",
            "model": "Qwen3-8B-Q4_K_M",
        }
        for key, value in defaults.items():
            db.execute(
                "INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)",
                (key, value),
            )
        ensure_memory_schema(db)
