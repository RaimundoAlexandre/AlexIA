import sqlite3
import unittest

from backend.learning.store import (
    build_learning_context,
    ensure_learning_schema,
    record_feedback,
    record_research_event,
    record_user_observation,
    get_preferred_search_backend,
    review_learning_observation,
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

    def test_behavior_note_is_pending_and_included_as_a_caution(self):
        note = "Você pediu para aguardar, mas não pesquisou; vou anotar para futuras correções."
        record_user_observation(self.db, 1, 12, note, related_assistant_message_id=10)

        row = self.db.execute(
            "SELECT observation_type,status FROM learning_observations"
        ).fetchone()
        self.assertEqual(row["observation_type"], "quality_note")
        self.assertEqual(row["status"], "pending")

        context = build_learning_context(self.db)
        self.assertIn("OBSERVAÇÕES PENDENTES", context)
        self.assertIn("futuras correções", context)

    def test_pending_correction_requires_explicit_review(self):
        record_user_observation(
            self.db, 1, 12, "Na verdade, o correto é Canberra.",
            related_assistant_message_id=10,
        )
        pending_context = build_learning_context(self.db)
        self.assertNotIn("CORREÇÕES CONFIRMADAS", pending_context)

        reviewed = review_learning_observation(self.db, 1, "confirmed")
        self.assertEqual(reviewed["status"], "confirmed")
        confirmed_context = build_learning_context(self.db)
        self.assertIn("CORREÇÕES CONFIRMADAS", confirmed_context)
        self.assertIn("Canberra", confirmed_context)

    def test_global_answer_feedback_is_not_misattributed_to_backends(self):
        for message_id in (20, 21, 22):
            self.db.execute(
                "INSERT INTO messages(id,conversation_id,role,content) "
                "VALUES(?,1,'assistant','Pesquisa avaliada')",
                (message_id,),
            )
            record_research_event(
                self.db, 1, 11, message_id, "culinaria", "ddgs:auto", 5, True, 250
            )
            record_feedback(self.db, message_id, -1)

        for message_id in (23, 24, 25):
            self.db.execute(
                "INSERT INTO messages(id,conversation_id,role,content) "
                "VALUES(?,1,'assistant','Pesquisa avaliada')",
                (message_id,),
            )
            record_research_event(
                self.db, 1, 11, message_id, "culinaria", "ddgs:google", 5, True, 900
            )
            record_feedback(self.db, message_id, 1)

        # Uma avaliação da resposta completa não identifica qual mecanismo
        # produziu cada trecho; a escolha usa métricas operacionais por mecanismo.
        self.assertEqual(
            get_preferred_search_backend(self.db, "culinaria", "web"),
            "auto",
        )

    def test_backend_selection_uses_success_rate_before_latency(self):
        for _ in range(3):
            record_research_event(
                self.db, 1, 11, None, "programacao", "ddgs:google",
                5, True, 900,
            )
        for _ in range(3):
            record_research_event(
                self.db, 1, 11, None, "programacao", "ddgs:bing",
                0, False, 100,
            )
        self.assertEqual(
            get_preferred_search_backend(self.db, "programacao", "web"),
            "google",
        )

    def test_learned_memory_and_performance_survive_source_chat_deletion(self):
        record_user_observation(
            self.db, 1, 11, "Prefiro respostas com exemplos práticos."
        )
        record_user_observation(
            self.db, 1, 12, "Vou anotar para futuras correções."
        )
        record_feedback(self.db, 10, 1)
        record_research_event(self.db, 1, 11, 10, "culinaria", "ddgs:auto", 4, True, 500)

        self.db.execute("DELETE FROM conversations WHERE id=1")

        self.assertEqual(
            self.db.execute("SELECT COUNT(*) FROM learned_preferences").fetchone()[0],
            1,
        )
        self.assertEqual(
            self.db.execute("SELECT COUNT(*) FROM learning_observations").fetchone()[0],
            1,
        )
        self.assertEqual(
            self.db.execute("SELECT COUNT(*) FROM assistant_feedback").fetchone()[0],
            1,
        )
        self.assertEqual(
            self.db.execute("SELECT COUNT(*) FROM research_events").fetchone()[0],
            1,
        )

    def test_repeated_backend_failures_trigger_exploration_without_user_rating(self):
        for message_id in (30, 31, 32):
            record_research_event(
                self.db,
                1,
                11,
                None,
                "culinaria",
                "ddgs:auto",
                0,
                False,
                900,
            )

        self.assertEqual(
            get_preferred_search_backend(self.db, "culinaria", "web"),
            "google",
        )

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
