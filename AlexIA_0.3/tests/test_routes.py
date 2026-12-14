import sqlite3
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException

from backend.api import routes
from backend.api.routes import MessageInput
from backend.providers.local import LocalModelError


class MessagePersistenceTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test.sqlite3"
        db = sqlite3.connect(self.db_path)
        try:
            db.executescript("""
                CREATE TABLE conversations (id INTEGER PRIMARY KEY, title TEXT, updated_at TEXT);
                CREATE TABLE messages (id INTEGER PRIMARY KEY AUTOINCREMENT, conversation_id INTEGER, role TEXT, content TEXT);
                INSERT INTO conversations(id,title,updated_at) VALUES(1,'Teste','now');
            """)
            db.commit()
        finally:
            db.close()

    def tearDown(self):
        self.temp_dir.cleanup()

    @contextmanager
    def connect_test_db(self):
        db = sqlite3.connect(self.db_path)
        db.row_factory = sqlite3.Row
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def message_count(self):
        db = sqlite3.connect(self.db_path)
        try:
            return db.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
        finally:
            db.close()

    def test_failed_local_model_does_not_persist_orphan_user_message(self):
        with patch.object(routes, "connect", self.connect_test_db), \
             patch.object(routes, "get_config", return_value={"provider": "local"}), \
             patch.object(routes, "generate_local_reply", side_effect=LocalModelError("modelo indisponível")):
            with self.assertRaises(HTTPException) as caught:
                routes.send_message(1, MessageInput(content="Teste de falha"))
        self.assertEqual(caught.exception.status_code, 503)
        self.assertEqual(self.message_count(), 0)

    def test_successful_demo_response_persists_both_messages(self):
        with patch.object(routes, "connect", self.connect_test_db), \
             patch.object(routes, "get_config", return_value={"provider": "demo"}), \
             patch.object(routes, "generate_demo_reply", return_value="Resposta de teste"):
            result = routes.send_message(1, MessageInput(content="Olá"))
        self.assertEqual(result["assistant_message"], "Resposta de teste")
        self.assertEqual(self.message_count(), 2)


if __name__ == "__main__":
    unittest.main()
