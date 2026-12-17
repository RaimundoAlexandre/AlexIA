import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from backend.core import database
from scripts.verify_database import verify


class RestoreTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "Restauração #1"
        self.root.mkdir()
        self.source = self.root / "alexia.sqlite3"
        self.folder = self.root / "backups"

    def test_legacy_source_untouched_and_migration_idempotent(self):
        with closing(sqlite3.connect(self.source)) as db:
            db.executescript("""
                CREATE TABLE conversations(id INTEGER PRIMARY KEY,title TEXT,updated_at TEXT);
                CREATE TABLE messages(id INTEGER PRIMARY KEY,conversation_id INTEGER,
                    role TEXT,content TEXT,created_at TEXT);
                INSERT INTO conversations VALUES(1,'Teste','hoje');
                INSERT INTO messages VALUES(1,1,'user','olá','hoje');
            """)
        before = self.source.read_bytes()
        counts, dest = verify(self.source, self.folder, keep=True)
        self.assertEqual(before, self.source.read_bytes())
        self.assertEqual(counts["messages"], 1)
        with database.connect(dest / "alexia.sqlite3") as db:
            self.assertEqual(tuple(db.execute("SELECT content,generation_status FROM messages").fetchone()),
                             ("olá", "completed"))
        self.assertEqual(verify(dest / "backup.sqlite3", self.folder)[0], counts)

    def test_recovery_preserves_private_settings_and_pending_original(self):
        database.initialize_database(self.source)
        with database.connect(self.source) as db:
            db.execute("INSERT INTO conversations(title) VALUES('Teste')")
            db.execute("INSERT INTO messages(conversation_id,role,content,generation_status) "
                       "VALUES(1,'user','texto','pending')")
            db.execute("INSERT INTO user_preferences(preference_key,scope,instruction) "
                       "VALUES('global.response_style','global','breve')")
        counts, dest = verify(self.source, self.folder)
        self.assertEqual(counts["user_preferences"], 1)
        self.assertIsNone(dest)
        self.assertFalse(list(self.folder.iterdir()))
        with database.connect(self.source) as db:
            self.assertEqual(db.execute("SELECT generation_status FROM messages").fetchone()[0], "pending")

    def test_cross_conversation_memory_is_detected_without_changing_source(self):
        database.initialize_database(self.source)
        with database.connect(self.source) as db:
            db.execute("INSERT INTO conversations(title) VALUES('Primeira'),('Segunda')")
            source_id = db.execute(
                "INSERT INTO messages(conversation_id,role,content) VALUES(2,'user','Projeto privado')"
            ).lastrowid
            db.execute(
                "INSERT INTO conversation_memory(conversation_id,memory_key,category,content,origin,status,source_message_id) "
                "VALUES(1,'project.name','project','Projeto privado','user','confirmed',?)", (source_id,)
            )
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
        before = self.source.read_bytes()
        with self.assertRaisesRegex(ValueError, "outra conversa"):
            verify(self.source, self.folder, keep=True)
        self.assertEqual(self.source.read_bytes(), before)
        self.assertFalse(list(self.folder.iterdir()))

    def test_corrupt_source_is_not_replaced(self):
        self.source.write_bytes(b"corrompido" * 60)
        with self.assertRaises(sqlite3.DatabaseError):
            verify(self.source, self.folder, keep=True)
        self.assertFalse(list(self.folder.iterdir()))
        self.assertEqual(self.source.read_bytes(), b"corrompido" * 60)
