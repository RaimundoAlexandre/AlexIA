import sqlite3
from contextlib import contextmanager

from backend.core.paths import DB_PATH, ensure_directories
from backend.memory.conversation_memory import ensure_memory_schema
from backend.memory.knowledge_learning import ensure_learning_schema
from backend.memory.user_preferences import ensure_user_preferences_schema
from backend.core.feedback import ensure_feedback_schema
from backend.core.feedback_learning import ensure_feedback_learning_schema


@contextmanager
def connect(path=None):
    if path is None:
        ensure_directories()
        path = DB_PATH
    db = sqlite3.connect(path, timeout=15)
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


def initialize_database(path=None) -> None:
    with connect(path) as db:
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
            generation_status TEXT NOT NULL DEFAULT 'completed',
            generation_error TEXT,
            research_metadata TEXT,
            FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );
        """)
        # Migração aditiva: preserva todas as mensagens já existentes.
        message_columns = {
            row["name"] for row in db.execute("PRAGMA table_info('messages')")
        }
        if "generation_status" not in message_columns:
            db.execute(
                "ALTER TABLE messages ADD COLUMN "
                "generation_status TEXT NOT NULL DEFAULT 'completed'"
            )
        if "generation_error" not in message_columns:
            db.execute(
                "ALTER TABLE messages ADD COLUMN generation_error TEXT"
            )
        if "research_metadata" not in message_columns:
            db.execute(
                "ALTER TABLE messages ADD COLUMN research_metadata TEXT"
            )

        # Uma geração pendente após reinicialização foi interrompida.
        db.execute(
            "UPDATE messages SET generation_status='failed', "
            "generation_error=COALESCE("
            "generation_error, "
            "'A geração foi interrompida antes de ser concluída.'"
            ") WHERE role='user' AND generation_status='pending'"
        )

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
            "feedback_learning_enabled": "true",
        }
        for key, value in defaults.items():
            db.execute(
                "INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)",
                (key, value),
            )
        ensure_learning_schema(db)
        ensure_memory_schema(db)
        ensure_user_preferences_schema(db)
        ensure_feedback_schema(db)
        ensure_feedback_learning_schema(db)
