import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.core import database


class DatabaseSchemaTests(unittest.TestCase):
    def test_message_conversation_index_is_created_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as directory:
            database_path = Path(directory) / "alexia-test.sqlite3"
            with patch.object(database, "DB_PATH", database_path), \
                 patch.object(database, "ensure_directories"):
                database.initialize_database()
                database.initialize_database()

                with database.connect() as db:
                    indexes = {
                        row["name"]
                        for row in db.execute("PRAGMA index_list('messages')")
                    }
                    self.assertIn("idx_messages_conversation_id_id", indexes)

                    columns = [
                        row["name"]
                        for row in db.execute(
                            "PRAGMA index_info('idx_messages_conversation_id_id')"
                        )
                    ]
                    self.assertEqual(columns, ["conversation_id", "id"])



    def test_legacy_messages_table_receives_generation_columns(self):
        with tempfile.TemporaryDirectory() as directory:
            database_path = Path(directory) / "legacy.sqlite3"
            db = sqlite3.connect(database_path)
            db.executescript("""
                CREATE TABLE conversations (
                    id INTEGER PRIMARY KEY,
                    title TEXT,
                    updated_at TEXT
                );
                CREATE TABLE messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    conversation_id INTEGER,
                    role TEXT,
                    content TEXT,
                    created_at TEXT NOT NULL DEFAULT 'now'
                );
                INSERT INTO conversations VALUES (1,'Antiga','now');
                INSERT INTO messages(conversation_id,role,content)
                VALUES (1,'user','Pergunta antiga');
            """)
            db.commit()
            db.close()

            with patch.object(database, "DB_PATH", database_path), \
                 patch.object(database, "ensure_directories"):
                database.initialize_database()
                with database.connect() as db:
                    columns = {
                        row["name"]
                        for row in db.execute("PRAGMA table_info('messages')")
                    }
                    self.assertIn("generation_status", columns)
                    self.assertIn("generation_error", columns)
                    self.assertIn("research_metadata", columns)
                    message = db.execute(
                        "SELECT generation_status,generation_error,research_metadata "
                        "FROM messages WHERE id=1"
                    ).fetchone()
                    self.assertEqual(message["generation_status"], "completed")
                    self.assertIsNone(message["generation_error"])
                    self.assertIsNone(message["research_metadata"])

    def test_pending_generation_is_recovered_as_failed_on_startup(self):
        with tempfile.TemporaryDirectory() as directory:
            database_path = Path(directory) / "pending.sqlite3"
            with patch.object(database, "DB_PATH", database_path), \
                 patch.object(database, "ensure_directories"):
                database.initialize_database()
                with database.connect() as db:
                    cursor = db.execute(
                        "INSERT INTO conversations(title) VALUES('Teste')"
                    )
                    conversation_id = cursor.lastrowid
                    db.execute(
                        "INSERT INTO messages("
                        "conversation_id,role,content,generation_status"
                        ") VALUES(?,?,?,'pending')",
                        (conversation_id, "user", "Pergunta interrompida"),
                    )
                database.initialize_database()
                with database.connect() as db:
                    message = db.execute(
                        "SELECT generation_status,generation_error "
                        "FROM messages WHERE conversation_id=?",
                        (conversation_id,),
                    ).fetchone()
                    self.assertEqual(message["generation_status"], "failed")
                    self.assertIn("interrompida", message["generation_error"].lower())

    def test_feedback_schema_is_created_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as directory:
            database_path = Path(directory) / "feedback.sqlite3"
            with patch.object(database, "DB_PATH", database_path), \
                 patch.object(database, "ensure_directories"):
                database.initialize_database()
                database.initialize_database()
                with database.connect() as db:
                    tables = {
                        row["name"]
                        for row in db.execute(
                            "SELECT name FROM sqlite_master WHERE type='table'"
                        )
                    }
                    self.assertIn("assistant_feedback", tables)
                    self.assertIn("assistant_feedback_events", tables)
                    self.assertIn("assistant_feedback_lessons", tables)
                    self.assertIn("assistant_feedback_learning_evidence", tables)
                    self.assertIn("assistant_feedback_learning_applications", tables)

                    feedback_columns = {
                        row["name"] for row in db.execute(
                            "PRAGMA table_info('assistant_feedback')"
                        )
                    }
                    self.assertIn("category", feedback_columns)
                    learning_setting = db.execute(
                        "SELECT value FROM settings WHERE key='feedback_learning_enabled'"
                    ).fetchone()
                    self.assertEqual(learning_setting["value"], "true")

if __name__ == "__main__":
    unittest.main()
