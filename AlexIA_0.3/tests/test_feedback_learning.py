import sqlite3
import unittest

from backend.core.feedback import ensure_feedback_schema, record_feedback
from backend.core.feedback_learning import (
    build_feedback_context,
    ensure_feedback_learning_schema,
    get_feedback_learning_summary,
    record_explicit_correction,
    record_feedback_learning,
    record_feedback_learning_application,
    record_feedback_learning_outcome,
)


class FeedbackLearningTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.executescript(
            """
            CREATE TABLE conversations (
                id INTEGER PRIMARY KEY,
                title TEXT NOT NULL,
                updated_at TEXT NOT NULL DEFAULT 'now'
            );
            CREATE TABLE messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id INTEGER NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT 'now',
                FOREIGN KEY(conversation_id)
                    REFERENCES conversations(id) ON DELETE CASCADE
            );
            INSERT INTO conversations(id, title) VALUES
                (1, 'Primeira conversa'),
                (2, 'Outra conversa');
            """
        )
        ensure_feedback_schema(self.db)
        ensure_feedback_learning_schema(self.db)

    def tearDown(self):
        self.db.close()

    def add_turn(self, conversation_id, question, answer):
        user_id = self.db.execute(
            "INSERT INTO messages(conversation_id,role,content) VALUES(?,?,?)",
            (conversation_id, "user", question),
        ).lastrowid
        assistant_id = self.db.execute(
            "INSERT INTO messages(conversation_id,role,content) VALUES(?,?,?)",
            (conversation_id, "assistant", answer),
        ).lastrowid
        return user_id, assistant_id

    def test_negative_feedback_comment_creates_topic_lesson_for_other_chats(self):
        _, assistant_id = self.add_turn(
            1,
            "Você conhece este canal do YouTube?",
            "Resposta com identificação incorreta.",
        )
        feedback = record_feedback(
            self.db,
            assistant_id,
            -1,
            "Você associou vídeos de outro canal. Precisa conferir o canal correto.",
        )
        lessons = record_feedback_learning(
            self.db,
            feedback["feedback_id"],
            assistant_id,
            -1,
            "Você associou vídeos de outro canal. Precisa conferir o canal correto.",
        )

        self.assertIn("youtube.channel_identity", lessons)
        context = build_feedback_context(
            self.db, "Pesquise este canal no YouTube."
        )
        self.assertIn("APRENDIZADO LOCAL DA ALEXIA", context)
        self.assertIn("canais homônimos", context)
        self.assertNotIn("Resposta com identificação incorreta", context)

        unrelated_context = build_feedback_context(
            self.db, "Como faço uma lista em Python?"
        )
        self.assertNotIn("canais homônimos", unrelated_context)

    def test_explicit_correction_creates_lessons_without_rating_button(self):
        history = [
            {"id": 1, "role": "user", "content": "Você conhece o canal Alexandre Galdino do YouTube?"},
            {"id": 2, "role": "assistant", "content": "É um canal sobre programação."},
        ]
        correction_id = self.db.execute(
            "INSERT INTO messages(conversation_id,role,content) VALUES(1,'user',?)",
            ("O canal do link que te mandei fala de Path of Exile e de computador.",),
        ).lastrowid

        lessons = record_explicit_correction(
            self.db,
            1,
            correction_id,
            "O canal do link que te mandei fala de Path of Exile e de computador.",
            history,
        )

        self.assertIn("youtube.channel_identity", lessons)
        self.assertIn("global.correction_reconciliation", lessons)
        context = build_feedback_context(self.db, "Outra pesquisa de canal no YouTube")
        self.assertIn("canais homônimos", context)
        self.assertIn("Quando o usuário corrigir", context)

    def test_correction_is_not_attached_to_an_older_answer(self):
        history = [
            {"id": 1, "role": "user", "content": "Pergunta original sobre um canal."},
            {"id": 2, "role": "assistant", "content": "Resposta original."},
            {"id": 3, "role": "user", "content": "Outra pergunta ainda sem resposta."},
        ]
        correction_id = self.db.execute(
            "INSERT INTO messages(conversation_id,role,content) VALUES(1,'user',?)",
            ("Na verdade, não era isso que eu perguntei.",),
        ).lastrowid

        lessons = record_explicit_correction(
            self.db,
            1,
            correction_id,
            "Na verdade, não era isso que eu perguntei.",
            history,
        )

        self.assertEqual(lessons, [])
        self.assertEqual(
            build_feedback_context(self.db, "Outra pergunta sobre o canal."),
            "",
        )

    def test_learning_evidence_is_bounded_per_rule(self):
        from backend.core.feedback_learning import (
            MAX_EVIDENCE_PER_LESSON,
            _store_evidence,
        )

        for index in range(MAX_EVIDENCE_PER_LESSON + 7):
            message_id = self.db.execute(
                "INSERT INTO messages(conversation_id,role,content) "
                "VALUES(1,'user',?)",
                (f"Correção {index}",),
            ).lastrowid
            source_key = f"test-correction:{message_id}"
            from backend.core.feedback_learning import _upsert_learning_signal
            _upsert_learning_signal(
                self.db,
                source_key,
                "explicit_correction",
                "general",
                None,
                "explicit_correction",
                has_explanation=True,
            )
            _store_evidence(
                self.db,
                "global.correction_reconciliation",
                1,
                "explicit_correction",
                f"Correção {index}",
                source_key=source_key,
                correction_message_id=message_id,
            )

        count = self.db.execute(
            "SELECT COUNT(*) FROM assistant_feedback_learning_evidence "
            "WHERE lesson_key='global.correction_reconciliation'"
        ).fetchone()[0]
        self.assertEqual(count, MAX_EVIDENCE_PER_LESSON)

    def test_negative_vote_without_explanation_is_not_promoted_to_a_rule(self):
        _, assistant_id = self.add_turn(
            1, "Pesquise um canal do YouTube.", "Resposta."
        )
        feedback = record_feedback(self.db, assistant_id, -1)
        lessons = record_feedback_learning(
            self.db, feedback["feedback_id"], assistant_id, -1, ""
        )

        self.assertEqual(lessons, [])
        context = build_feedback_context(self.db, "Pesquise outro canal do YouTube.")
        self.assertNotIn("canais homônimos", context)
        self.assertNotIn("APRENDIZADO LOCAL DA ALEXIA", context)

    def test_repeated_negative_votes_create_topic_caution_without_guessing_a_rule(self):
        for index in range(2):
            _, assistant_id = self.add_turn(
                1 if index == 0 else 2,
                "Encontre este canal no YouTube.",
                f"Resposta {index}.",
            )
            feedback = record_feedback(self.db, assistant_id, -1)
            record_feedback_learning(
                self.db, feedback["feedback_id"], assistant_id, -1, ""
            )

        context = build_feedback_context(
            self.db, "Pesquise outro canal no YouTube."
        )
        self.assertIn("SINAL DE QUALIDADE DESTE ASSUNTO", context)
        self.assertIn("2 resposta(s) marcada(s) como não útil", context)

    def test_changing_negative_rating_to_positive_removes_its_learned_evidence(self):
        _, assistant_id = self.add_turn(
            1, "Pesquise um canal do YouTube.", "Resposta."
        )
        negative = record_feedback(
            self.db,
            assistant_id,
            -1,
            "Os vídeos são de outro canal; confira a identidade do canal.",
        )
        record_feedback_learning(
            self.db,
            negative["feedback_id"],
            assistant_id,
            -1,
            "Os vídeos são de outro canal; confira a identidade do canal.",
        )
        self.assertIn(
            "canais homônimos",
            build_feedback_context(self.db, "Pesquise no YouTube."),
        )

        positive = record_feedback(self.db, assistant_id, 1, "")
        record_feedback_learning(
            self.db, positive["feedback_id"], assistant_id, 1, ""
        )
        context = build_feedback_context(self.db, "Pesquise no YouTube.")
        self.assertNotIn("canais homônimos", context)
        self.assertIn("SINAL DE SATISFAÇÃO", context)
        self.assertNotIn("ORIENTAÇÕES APRENDIDAS", context)

    def test_single_category_only_vote_waits_for_independent_confirmation(self):
        _, first_assistant_id = self.add_turn(
            1, "Pesquise este canal no YouTube.", "Resposta."
        )
        first_feedback = record_feedback(
            self.db, first_assistant_id, -1, "", "wrong_youtube_channel"
        )
        first_lessons = record_feedback_learning(
            self.db, first_feedback["feedback_id"], first_assistant_id,
            -1, "", "wrong_youtube_channel",
        )

        self.assertEqual(first_lessons, [])
        self.assertNotIn(
            "canais homônimos",
            build_feedback_context(self.db, "Pesquise outro canal no YouTube."),
        )

        _, second_assistant_id = self.add_turn(
            2, "Pesquise outro canal no YouTube.", "Outra resposta."
        )
        second_feedback = record_feedback(
            self.db, second_assistant_id, -1, "", "wrong_youtube_channel"
        )
        second_lessons = record_feedback_learning(
            self.db, second_feedback["feedback_id"], second_assistant_id,
            -1, "", "wrong_youtube_channel",
        )

        self.assertEqual(second_lessons, ["youtube.channel_identity"])
        self.assertIn(
            "canais homônimos",
            build_feedback_context(self.db, "Pesquise mais um canal no YouTube."),
        )


    def test_reset_removes_learned_rules_but_preserves_original_ratings(self):
        _, assistant_id = self.add_turn(
            1, "Pesquise um canal do YouTube.", "Resposta."
        )
        feedback = record_feedback(
            self.db,
            assistant_id,
            -1,
            "",
            "wrong_youtube_channel",
        )
        record_feedback_learning(
            self.db,
            feedback["feedback_id"],
            assistant_id,
            -1,
            "",
            "wrong_youtube_channel",
        )

        from backend.core.feedback_learning import clear_feedback_learning
        clear_feedback_learning(self.db)

        summary = get_feedback_learning_summary(self.db)
        self.assertEqual(summary["feedback"]["total"], 1)
        self.assertEqual(summary["feedback"]["negative"], 1)
        self.assertEqual(summary["lessons"], [])
        self.assertEqual(
            build_feedback_context(self.db, "Pesquise outro canal no YouTube."),
            "",
        )

    def test_applied_lessons_are_linked_to_later_positive_and_negative_ratings(self):
        _, first_answer_id = self.add_turn(
            1,
            "Pesquise um canal no YouTube.",
            "Resposta inicial incorreta.",
        )
        initial_feedback = record_feedback(
            self.db,
            first_answer_id,
            -1,
            "Os vídeos são de outro canal; confira a identidade.",
        )
        record_feedback_learning(
            self.db,
            initial_feedback["feedback_id"],
            first_answer_id,
            -1,
            "Os vídeos são de outro canal; confira a identidade.",
        )

        _, second_answer_id = self.add_turn(
            2,
            "Pesquise outro canal no YouTube.",
            "Resposta revisada com a identidade correta.",
        )
        record_feedback_learning_application(
            self.db,
            second_answer_id,
            ["youtube.channel_identity"],
        )
        positive = record_feedback(self.db, second_answer_id, 1)
        self.assertEqual(
            record_feedback_learning_outcome(
                self.db,
                positive["feedback_id"],
                second_answer_id,
                1,
            ),
            1,
        )

        _, third_answer_id = self.add_turn(
            2,
            "Pesquise mais um canal no YouTube.",
            "Resposta ainda associou um vídeo ao canal errado.",
        )
        record_feedback_learning_application(
            self.db,
            third_answer_id,
            ["youtube.channel_identity"],
        )
        negative = record_feedback(
            self.db,
            third_answer_id,
            -1,
            "Um vídeo ainda veio de outro canal.",
        )
        self.assertEqual(
            record_feedback_learning_outcome(
                self.db,
                negative["feedback_id"],
                third_answer_id,
                -1,
            ),
            1,
        )

        summary = get_feedback_learning_summary(self.db)
        lesson = next(
            item for item in summary["lessons"]
            if item["lesson_key"] == "youtube.channel_identity"
        )
        self.assertEqual(lesson["application_count"], 2)
        self.assertEqual(lesson["positive_outcomes"], 1)
        self.assertEqual(lesson["negative_outcomes"], 1)
        self.assertEqual(summary["applications"]["total"], 2)
        self.assertEqual(summary["applications"]["rated"], 2)

    def test_learning_summary_is_auditable_without_exposing_raw_evidence(self):
        _, assistant_id = self.add_turn(
            1, "Pesquise um canal do YouTube.", "Resposta."
        )
        feedback = record_feedback(
            self.db,
            assistant_id,
            -1,
            "Os vídeos são de outro canal; não mostre o dado pessoal privado 123456.",
        )
        record_feedback_learning(
            self.db,
            feedback["feedback_id"],
            assistant_id,
            -1,
            "Os vídeos são de outro canal; não mostre o dado pessoal privado 123456.",
        )

        summary = get_feedback_learning_summary(self.db)
        self.assertEqual(summary["feedback"]["total"], 1)
        self.assertEqual(summary["feedback"]["negative"], 1)
        serialized = str(summary)
        self.assertNotIn("123456", serialized)
        self.assertTrue(summary["lessons"])


    def test_positive_feedback_is_persisted_as_satisfaction_not_as_a_fact(self):
        _, assistant_id = self.add_turn(
            1, "Como funciona uma função em Python?", "Explicação clara."
        )
        feedback = record_feedback(self.db, assistant_id, 1)
        lessons = record_feedback_learning(
            self.db, feedback["feedback_id"], assistant_id, 1, ""
        )

        self.assertEqual(lessons, [])
        summary = get_feedback_learning_summary(self.db)
        self.assertEqual(summary["feedback"]["total"], 1)
        self.assertEqual(summary["feedback"]["positive"], 1)
        self.assertEqual(summary["lessons"], [])
        context = build_feedback_context(
            self.db, "Como criar uma classe em Python?"
        )
        self.assertIn("SINAL DE SATISFAÇÃO", context)
        self.assertIn("não comprova correção factual", context)

    def test_learning_memory_and_aggregates_survive_source_chat_deletion(self):
        _, source_answer_id = self.add_turn(
            1,
            "Pesquise este canal no YouTube.",
            "Resposta associando vídeos de outro canal.",
        )
        source_feedback = record_feedback(
            self.db,
            source_answer_id,
            -1,
            "Os vídeos são de outro canal; confira a identidade do canal.",
            "wrong_youtube_channel",
        )
        record_feedback_learning(
            self.db,
            source_feedback["feedback_id"],
            source_answer_id,
            -1,
            "Os vídeos são de outro canal; confira a identidade do canal.",
            "wrong_youtube_channel",
        )

        _, applied_answer_id = self.add_turn(
            2,
            "Pesquise outro canal no YouTube.",
            "Resposta corrigida.",
        )
        record_feedback_learning_application(
            self.db, applied_answer_id, ["youtube.channel_identity"]
        )
        applied_feedback = record_feedback(self.db, applied_answer_id, 1)
        record_feedback_learning(
            self.db, applied_feedback["feedback_id"], applied_answer_id, 1, ""
        )
        record_feedback_learning_outcome(
            self.db,
            applied_feedback["feedback_id"],
            applied_answer_id,
            1,
        )

        self.db.execute("DELETE FROM assistant_feedback WHERE conversation_id=1")
        self.db.execute("DELETE FROM conversations WHERE id=1")
        self.db.execute("DELETE FROM assistant_feedback WHERE conversation_id=2")
        self.db.execute("DELETE FROM conversations WHERE id=2")

        summary = get_feedback_learning_summary(self.db)
        lesson = next(
            item for item in summary["lessons"]
            if item["lesson_key"] == "youtube.channel_identity"
        )
        self.assertEqual(summary["feedback"]["total"], 2)
        self.assertEqual(summary["feedback"]["positive"], 1)
        self.assertEqual(summary["feedback"]["negative"], 1)
        self.assertEqual(lesson["evidence_count"], 1)
        self.assertEqual(lesson["application_count"], 1)
        self.assertEqual(lesson["positive_outcomes"], 1)
        self.assertIn(
            "canais homônimos",
            build_feedback_context(self.db, "Pesquise mais um canal no YouTube."),
        )
        self.assertEqual(
            self.db.execute(
                "SELECT COUNT(*) FROM assistant_feedback_learning_evidence"
            ).fetchone()[0],
            0,
        )
        self.assertEqual(
            self.db.execute(
                "SELECT COUNT(*) FROM assistant_feedback_learning_applications"
            ).fetchone()[0],
            0,
        )
        self.assertEqual(
            self.db.execute("SELECT COUNT(*) FROM assistant_feedback").fetchone()[0],
            0,
        )

    def test_learning_schema_migration_is_idempotent_and_preserves_positive_votes(self):
        _, assistant_id = self.add_turn(
            1, "Pergunta simples.", "Resposta."
        )
        feedback = record_feedback(self.db, assistant_id, 1)
        record_feedback_learning(
            self.db, feedback["feedback_id"], assistant_id, 1, ""
        )

        ensure_feedback_learning_schema(self.db)
        ensure_feedback_learning_schema(self.db)

        summary = get_feedback_learning_summary(self.db)
        self.assertEqual(summary["feedback"]["total"], 1)
        self.assertEqual(summary["feedback"]["positive"], 1)
        self.assertEqual(summary["feedback"]["negative"], 0)



if __name__ == "__main__":
    unittest.main()
