import sqlite3
import unittest

from backend.learning.store import (
    build_learning_context,
    ensure_learning_schema,
    record_feedback,
    record_research_event,
    record_user_observation,
)


class LearningStoreTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.executescript(
            """
            CREATE TABLE conversations (
                id INTEGER PRIMARY KEY,
                title TEXT NOT NULL
            );
            CREATE TABLE messages (
                id INTEGER PRIMARY KEY,
                conversation_id INTEGER NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
            );
            INSERT INTO conversations(id,title) VALUES(1,'Learning test');
            INSERT INTO messages(id,conversation_id,role,content)
                VALUES(10,1,'assistant','Resposta de teste.');
            INSERT INTO messages(id,conversation_id,role,content)
                VALUES(11,1,'user','Prefiro respostas com exemplos práticos.');
            INSERT INTO messages(id,conversation_id,role,content)
                VALUES(12,1,'user','Na verdade, o correto é Canberra.');
            """
        )
        ensure_learning_schema(self.db)

    def tearDown(self):
        self.db.close()

    def test_feedback_is_saved_and_can_be_changed(self):
        first = record_feedback(self.db, 10, 1, "Resposta útil.")
        second = record_feedback(self.db, 10, -1, "Mudei minha avaliação.")

        self.assertFalse(first["updated"])
        self.assertTrue(second["updated"])
        row = self.db.execute(
            "SELECT rating,comment FROM assistant_feedback WHERE assistant_message_id=10"
        ).fetchone()
        self.assertEqual(row["rating"], -1)
        self.assertEqual(row["comment"], "Mudei minha avaliação.")

        events = self.db.execute(
            "SELECT rating FROM assistant_feedback_events ORDER BY id"
        ).fetchall()
        self.assertEqual([row["rating"] for row in events], [1, -1])

    def test_feedback_rejects_user_messages(self):
        with self.assertRaises(LookupError):
            record_feedback(self.db, 11, 1)

    def test_explicit_preference_is_available_across_conversations(self):
        record_user_observation(
            self.db, 1, 11, "Prefiro respostas com exemplos práticos."
        )
        context = build_learning_context(self.db)

        self.assertIn("PREFERÊNCIAS GERAIS", context)
        self.assertIn("exemplos práticos", context)

    def test_correction_is_recorded_as_pending_not_as_fact(self):
        record_user_observation(
            self.db,
            1,
            12,
            "Na verdade, o correto é Canberra.",
            related_assistant_message_id=10,
        )
        row = self.db.execute(
            "SELECT observation_type,status,related_assistant_message_id "
            "FROM learning_observations"
        ).fetchone()
        self.assertEqual(row["observation_type"], "correction_candidate")
        self.assertEqual(row["status"], "pending")
        self.assertEqual(row["related_assistant_message_id"], 10)
        self.assertEqual(build_learning_context(self.db), "")

    def test_research_performance_is_recorded_without_query_text(self):
        record_research_event(
            self.db, 1, 11, 10, "web", "ddgs", 5, True, 840
        )
        row = self.db.execute(
            "SELECT category,provider,result_count,success,latency_ms "
            "FROM research_events"
        ).fetchone()
        self.assertEqual(
            (row["category"], row["provider"], row["result_count"], row["success"], row["latency_ms"]),
            ("web", "ddgs", 5, 1, 840),
        )


if __name__ == "__main__":
    unittest.main()
