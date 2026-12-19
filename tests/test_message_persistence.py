import sqlite3
import unittest

from backend.core.message_persistence import insert_completed_reply, mark_pending_failed


class MessagePersistenceStateTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.executescript("""
            PRAGMA foreign_keys=ON;
            CREATE TABLE conversations(id INTEGER PRIMARY KEY);
            CREATE TABLE messages(id INTEGER PRIMARY KEY, conversation_id INTEGER NOT NULL
                REFERENCES conversations(id), role TEXT NOT NULL, content TEXT NOT NULL,
                generation_status TEXT NOT NULL DEFAULT 'completed', generation_error TEXT,
                research_metadata TEXT);
            CREATE TABLE derived(message_id INTEGER REFERENCES messages(id), kind TEXT);
            INSERT INTO conversations VALUES(1),(2);
            INSERT INTO messages(id,conversation_id,role,content,generation_status)
                VALUES(1,1,'user','Pergunta','pending');
        """)

    def state(self):
        return self.db.execute("SELECT generation_status,generation_error FROM messages WHERE id=1").fetchone()

    def test_completion_requires_transaction(self):
        with self.assertRaisesRegex(RuntimeError, "transação"):
            insert_completed_reply(self.db, 1, 1, "Resposta")
        self.assertEqual(self.state(), ("pending", None))

    def test_success_preserves_metadata_and_cannot_be_completed_twice(self):
        self.db.execute("BEGIN IMMEDIATE")
        aid = insert_completed_reply(self.db, 1, 1, "Resposta", '{"status":"ok"}')
        self.assertIsNotNone(aid)
        self.assertIsNone(insert_completed_reply(self.db, 1, 1, "Duplicada"))
        self.db.commit()
        self.assertEqual(self.state(), ("completed", None))
        self.assertEqual(self.db.execute("SELECT content,research_metadata FROM messages WHERE id=?", (aid,)).fetchone(),
                         ("Resposta", '{"status":"ok"}'))
        self.assertEqual(self.db.execute("SELECT count(*) FROM messages").fetchone()[0], 2)

    def test_wrong_conversation_missing_id_and_assistant_are_rejected(self):
        self.db.execute("BEGIN IMMEDIATE")
        self.db.execute("INSERT INTO messages(id,conversation_id,role,content,generation_status) VALUES(2,1,'assistant','x','pending')")
        for cid, mid in ((2, 1), (1, 99), (1, 2)):
            self.assertIsNone(insert_completed_reply(self.db, cid, mid, "Resposta"))
        self.assertEqual(self.state(), ("pending", None))
        self.assertEqual(self.db.execute("SELECT count(*) FROM messages").fetchone()[0], 2)

    def test_late_failure_does_not_downgrade_committed_reply(self):
        self.db.execute("BEGIN IMMEDIATE")
        insert_completed_reply(self.db, 1, 1, "Resposta")
        self.db.commit()
        with self.db:
            self.assertFalse(mark_pending_failed(self.db, 1, "Erro tardio"))
        self.assertEqual(self.state(), ("completed", None))

    def test_failed_request_requires_explicit_retry_and_preserves_error(self):
        with self.db:
            self.assertTrue(mark_pending_failed(self.db, 1, "Falha original"))
            self.assertFalse(mark_pending_failed(self.db, 1, "Outra falha"))
        self.assertEqual(self.state(), ("failed", "Falha original"))
        self.db.execute("BEGIN IMMEDIATE")
        self.assertIsNone(insert_completed_reply(self.db, 1, 1, "Resposta"))
        self.db.execute("UPDATE messages SET generation_status='pending',generation_error=NULL WHERE id=1")
        self.assertIsNotNone(insert_completed_reply(self.db, 1, 1, "Resposta recuperada"))
        self.db.commit()
        self.assertEqual(self.state(), ("completed", None))

    def test_rollback_after_insert_or_derived_write_is_atomic(self):
        for fail_after in (0, 1, 2, 3):
            with self.subTest(fail_after=fail_after), self.assertRaisesRegex(RuntimeError, "injetada"):
                with self.db:
                    self.db.execute("BEGIN IMMEDIATE")
                    aid = insert_completed_reply(self.db, 1, 1, "Resposta")
                    for i, kind in enumerate(("memory", "event", "turn")):
                        if i == fail_after:
                            raise RuntimeError("Falha injetada")
                        self.db.execute("INSERT INTO derived VALUES(?,?)", (aid, kind))
                    raise RuntimeError("Falha injetada")
            self.assertEqual(self.state(), ("pending", None))
            self.assertEqual(self.db.execute("SELECT count(*) FROM messages").fetchone()[0], 1)
            self.assertEqual(self.db.execute("SELECT count(*) FROM derived").fetchone()[0], 0)
            self.assertEqual(self.db.execute("PRAGMA integrity_check").fetchall(), [("ok",)])
            self.assertEqual(self.db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_insert_failure_rolls_back_completion(self):
        self.db.execute("CREATE TRIGGER reject_answer BEFORE INSERT ON messages WHEN NEW.role='assistant' BEGIN SELECT RAISE(ABORT, 'injected'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            with self.db:
                self.db.execute("BEGIN IMMEDIATE")
                insert_completed_reply(self.db, 1, 1, "Resposta")
        self.assertEqual(self.state(), ("pending", None))
        self.assertEqual(self.db.execute("SELECT count(*) FROM messages").fetchone()[0], 1)


if __name__ == "__main__":
    unittest.main()
