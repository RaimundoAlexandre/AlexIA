import sqlite3
import unittest

from backend.core.feedback import ensure_feedback_schema, record_feedback
from backend.core.feedback_learning import (
    LESSON_CATALOG,
    build_feedback_context,
    detect_feedback_topic,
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

    def test_explicit_repetition_feedback_uses_a_bounded_style_lesson(self):
        _, assistant_id = self.add_turn(1, "Por que o espelho embaça?", "Resposta simulada.")
        comment = "Repetiu a mesma ideia várias vezes. Exemplo privado ABC123."
        feedback = record_feedback(self.db, assistant_id, -1, comment)
        lessons = record_feedback_learning(self.db, feedback["feedback_id"], assistant_id, -1, comment)
        self.assertIn("global.avoid_repetition", lessons)
        self.assertNotIn("global.concise_answers", lessons)
        context = build_feedback_context(self.db, "Como funciona uma lente?")
        self.assertIn("sem repetir", context)
        self.assertNotIn("ABC123", context)

    def test_feedback_distinguishes_length_from_redundancy(self):
        for comment, expected in (
            ("O tamanho do texto não incomodou. A resposta foi repetitiva.", {"global.avoid_repetition"}),
            ("A resposta foi muito longa.", {"global.concise_answers"}),
            ("Não repetiu a mesma ideia. Faltou contexto.", set()),
            ("Não achei repetitiva.", set()),
            ("Muito longa e muito repetitiva.", {"global.concise_answers", "global.avoid_repetition"}),
        ):
            with self.subTest(comment=comment):
                _, assistant_id = self.add_turn(1, "Como funciona uma lente?", "Resposta.")
                feedback = record_feedback(self.db, assistant_id, -1, comment)
                lessons = record_feedback_learning(self.db, feedback["feedback_id"], assistant_id, -1, comment)
                self.assertEqual(set(lessons), expected)

    def test_short_answer_complaint_or_original_question_cannot_request_more_brevity(self):
        for comment in ("A resposta ficou curta demais.", "Resposta curta demais.",
                        "Não gostei da resposta curta.", "Faltou um exemplo.",
                        "A resposta não foi muito longa.", "Não quero uma resposta curta.",
                        "Não repetiu a mesma ideia, mas faltou contexto."):
            with self.subTest(comment=comment):
                _, assistant_id = self.add_turn(1, "Quero uma resposta curta sobre o ar.", "Ok.")
                feedback = record_feedback(self.db, assistant_id, -1, comment)
                lessons = record_feedback_learning(self.db, feedback["feedback_id"], assistant_id, -1, comment)
                self.assertNotIn("global.concise_answers", lessons)

    def test_support_and_tv_channels_are_not_classified_as_youtube(self):
        self.assertEqual(
            detect_feedback_topic("Você conhece o canal de suporte da empresa?"),
            "general",
        )
        self.assertEqual(
            detect_feedback_topic("Como funciona o canal de atendimento?"),
            "general",
        )
        self.assertEqual(
            detect_feedback_topic("Você conhece o canal de TV por assinatura?"),
            "general",
        )
        self.assertEqual(
            detect_feedback_topic("Você conhece o canal Curso em Vídeo?"),
            "youtube",
        )
        self.assertEqual(
            detect_feedback_topic("Este vídeo é do YouTube?"),
            "youtube",
        )

    def test_video_hardware_and_generic_video_are_not_youtube_feedback(self):
        for question, expected in (
            ("Qual é a minha placa de vídeo?", "technology"),
            ("Como funciona um canal de memória RAM?", "technology"),
            ("Como converter um vídeo?", "general"),
            ("Como funciona o canal de drenagem?", "general"),
            ("Como funciona o canal do Panamá?", "general"),
            ("Qual é o canal de comunicação de uma placa-mãe?", "general"),
            ("Como editar vídeo em Python?", "programming"),
            ("Você conhece o canal Curso em Vídeo?", "youtube"),
            ("Qual placa de vídeo o canal do YouTube utiliza?", "youtube"),
        ):
            with self.subTest(question=question):
                self.assertEqual(detect_feedback_topic(question), expected)

    def test_negated_criticism_is_not_learned_as_error(self):
        for comment, expected in (
            ("Não inventou informações. Faltou um exemplo.", set()),
            ("Não apresentou informação falsa; ficou muito longa.", {"global.concise_answers"}),
            ("Não ficou fora do assunto. Faltou um exemplo.", set()),
            ("Não indicou o canal errado. Faltou um exemplo.", set()),
            ("Não inventou dados, mas não verificou as fontes.", {"global.fact_verification"}),
            ("Não ficou fora do assunto, mas repetiu a mesma ideia.", {"global.avoid_repetition"}),
            ("Não verificou as fontes e fugiu da pergunta.", {"global.fact_verification", "global.answer_relevance"}),
        ):
            with self.subTest(comment=comment):
                _, assistant_id = self.add_turn(1, "Pesquise o YouTube.", "Resposta.")
                feedback = record_feedback(self.db, assistant_id, -1, comment)
                lessons = record_feedback_learning(
                    self.db, feedback["feedback_id"], assistant_id, -1, comment
                )
                self.assertEqual(set(lessons), expected)

    def test_original_question_does_not_supply_feedback_reason(self):
        for question, category in (
            ("Como identificar uma informação falsa?", "factual_accuracy"),
            ("O que significa fugir da pergunta ou ficar fora do assunto?", "off_topic"),
            ("Qual é o handle do canal correto no YouTube?", "wrong_youtube_channel"),
        ):
            with self.subTest(question=question):
                _, assistant_id = self.add_turn(1, question, "Resposta.")
                comment = "Cliquei por engano; a resposta estava correta."
                feedback = record_feedback(self.db, assistant_id, -1, comment, category)
                lessons = record_feedback_learning(
                    self.db, feedback["feedback_id"], assistant_id, -1, comment, category
                )
                self.assertEqual(lessons, [])
                self.assertEqual(get_feedback_learning_summary(self.db)["lessons"], [])

    def test_unrelated_correction_on_youtube_does_not_teach_channel_identity(self):
        question = "Quando o YouTube foi fundado?"
        user_id, assistant_id = self.add_turn(1, question, "Resposta.")
        correction = "Na verdade, você errou o ano."
        correction_id = self.db.execute(
            "INSERT INTO messages(conversation_id,role,content) VALUES(1,'user',?)",
            (correction,),
        ).lastrowid
        lessons = record_explicit_correction(
            self.db, 1, correction_id, correction,
            [{"id": user_id, "role": "user", "content": question},
             {"id": assistant_id, "role": "assistant", "content": "Resposta."}],
        )
        self.assertEqual(lessons, ["global.correction_reconciliation"])

    def test_existing_rule_is_not_reported_as_learned_from_unrelated_feedback(self):
        _, first_id = self.add_turn(1, "Qual é o canal no YouTube?", "Resposta.")
        comment = "Você indicou o canal errado."
        first = record_feedback(self.db, first_id, -1, comment)
        self.assertIn("youtube.channel_identity", record_feedback_learning(
            self.db, first["feedback_id"], first_id, -1, comment
        ))
        _, second_id = self.add_turn(2, "Qual é o canal no YouTube?", "Resposta.")
        comment = "Cliquei por engano."
        second = record_feedback(self.db, second_id, -1, comment, "wrong_youtube_channel")
        self.assertEqual(record_feedback_learning(
            self.db, second["feedback_id"], second_id, -1, comment, "wrong_youtube_channel"
        ), [])
        summary = get_feedback_learning_summary(self.db)
        lesson = next(row for row in summary["lessons"] if row["lesson_key"] == "youtube.channel_identity")
        self.assertEqual(lesson["evidence_count"], 1)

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
        self.assertNotIn("Quando o usuário corrigir", context)
        correction_context = build_feedback_context(
            self.db, "Na verdade, você identificou o canal errado."
        )
        self.assertIn("Quando o usuário corrigir", correction_context)

    def test_followup_without_correction_does_not_receive_reconciliation_rule(self):
        _, aid = self.add_turn(1, "O que é uma bússola?", "Resposta.")
        comment = "Você errou. Informação errada."
        feedback = record_feedback(self.db, aid, -1, comment)
        record_feedback_learning(self.db, feedback["feedback_id"], aid, -1, comment)
        for question, standalone in (
            ("Como funciona uma garrafa térmica?", True),
            ("E se eu colocar água gelada nela, também funciona?", False),
            ("Pode explicar melhor?", False),
        ):
            with self.subTest(question=question):
                context = build_feedback_context(
                    self.db, question, standalone_explanation=standalone
                )
                self.assertIn("Ao apresentar fatos", context)
                self.assertNotIn("Quando o usuário corrigir", context)
        context = build_feedback_context(
            self.db, "Na verdade, a explicação anterior está errada.", standalone_explanation=False
        )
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

    def test_positive_majority_prevents_negative_feedback_warning(self):
        for index in range(2):
            _, assistant_id = self.add_turn(
                1 if index == 0 else 2,
                "Pesquise um canal no YouTube.",
                f"Resposta marcada como não útil {index}.",
            )
            feedback = record_feedback(self.db, assistant_id, -1)
            record_feedback_learning(
                self.db, feedback["feedback_id"], assistant_id, -1, ""
            )

        for index in range(3):
            _, assistant_id = self.add_turn(
                2 if index % 2 else 1,
                "Pesquise outro canal no YouTube.",
                f"Resposta marcada como útil {index}.",
            )
            feedback = record_feedback(self.db, assistant_id, 1)
            record_feedback_learning(
                self.db, feedback["feedback_id"], assistant_id, 1, ""
            )

        context = build_feedback_context(
            self.db, "Pesquise mais um canal no YouTube."
        )
        self.assertIn("SINAL DE SATISFAÇÃO", context)
        self.assertNotIn("SINAL DE QUALIDADE DESTE ASSUNTO", context)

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

    def test_misclicked_category_with_contradictory_comment_does_not_create_rule(self):
        _, assistant_id = self.add_turn(
            1,
            "Pesquise este canal no YouTube.",
            "Resposta correta sobre o canal.",
        )
        feedback = record_feedback(
            self.db,
            assistant_id,
            -1,
            "Cliquei por engano; a resposta estava correta.",
            "wrong_youtube_channel",
        )
        lessons = record_feedback_learning(
            self.db,
            feedback["feedback_id"],
            assistant_id,
            -1,
            "Cliquei por engano; a resposta estava correta.",
            "wrong_youtube_channel",
        )

        self.assertEqual(lessons, [])
        summary = get_feedback_learning_summary(self.db)
        self.assertEqual(summary["feedback"]["negative"], 1)
        self.assertEqual(summary["lessons"], [])
        context = build_feedback_context(
            self.db, "Pesquise outro canal no YouTube."
        )
        self.assertNotIn("canais homônimos", context)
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
        _, applied_answer_id = self.add_turn(
            2, "Pesquise outro canal do YouTube.", "Resposta corrigida."
        )
        record_feedback_learning_application(
            self.db, applied_answer_id, ["youtube.channel_identity"]
        )
        positive = record_feedback(self.db, applied_answer_id, 1)
        record_feedback_learning(
            self.db, positive["feedback_id"], applied_answer_id, 1, ""
        )
        record_feedback_learning_outcome(
            self.db, positive["feedback_id"], applied_answer_id, 1
        )

        from backend.core.feedback_learning import clear_feedback_learning
        clear_feedback_learning(self.db)

        summary = get_feedback_learning_summary(self.db)
        self.assertEqual(summary["feedback"]["total"], 2)
        self.assertEqual(summary["feedback"]["negative"], 1)
        self.assertEqual(summary["feedback"]["positive"], 1)
        self.assertEqual(summary["lessons"], [])
        self.assertEqual(summary["applications"]["total"], 0)
        self.assertEqual(
            self.db.execute(
                "SELECT COUNT(*) FROM assistant_feedback_learning_applications"
            ).fetchone()[0],
            0,
        )
        self.assertEqual(
            build_feedback_context(self.db, "Pesquise outro canal no YouTube."),
            "APRENDIZADO LOCAL DA ALEXIA (compartilhado entre conversas):\n"
            "SINAL DE SATISFAÇÃO: o usuário marcou 1 resposta(s) deste assunto como útil. "
            "Isso indica satisfação subjetiva, mas não comprova correção factual nem revela, "
            "por si só, qual característica específica agradou.",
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

    def test_revoked_lesson_with_application_does_not_return_after_restart(self):
        _, source_id = self.add_turn(1, "Pesquise o YouTube.", "Resposta.")
        comment = "Você indicou o canal errado."
        negative = record_feedback(self.db, source_id, -1, comment)
        record_feedback_learning(self.db, negative["feedback_id"], source_id, -1, comment)
        _, applied_id = self.add_turn(2, "Pesquise outro canal no YouTube.", "Resposta.")
        record_feedback_learning_application(self.db, applied_id, ["youtube.channel_identity"])
        positive = record_feedback(self.db, source_id, 1)
        record_feedback_learning(self.db, positive["feedback_id"], source_id, 1)
        self.assertEqual(get_feedback_learning_summary(self.db)["lessons"], [])
        for _ in range(2):
            ensure_feedback_learning_schema(self.db)
            summary = get_feedback_learning_summary(self.db)
            self.assertEqual(summary["lessons"], [])
            self.assertEqual(summary["applications"]["total"], 1)
            self.assertNotIn("canais homônimos", build_feedback_context(self.db, "Pesquise o YouTube."))
            self.assertEqual(self.db.execute(
                "SELECT COUNT(*) FROM assistant_feedback_learning_signals WHERE source_key LIKE 'legacy:%'"
            ).fetchone()[0], 0)

    def test_restart_preserves_original_feedback_topic(self):
        _, source_id = self.add_turn(1, "Como funciona uma lista em Python?", "Resposta.")
        comment = "Você inventou informações."
        negative = record_feedback(self.db, source_id, -1, comment)
        record_feedback_learning(self.db, negative["feedback_id"], source_id, -1, comment)
        for _ in range(2):
            ensure_feedback_learning_schema(self.db)
            signal = self.db.execute(
                "SELECT topic FROM assistant_feedback_learning_signals WHERE source_key=?",
                (f"feedback:{negative['feedback_id']}",),
            ).fetchone()
            self.assertEqual(signal["topic"], "programming")

    def test_restart_rejects_unsupported_legacy_feedback_without_deleting_votes(self):
        key = "global.fact_verification"
        lesson = LESSON_CATALOG[key]
        self.db.execute(
            "INSERT INTO assistant_feedback_lessons(lesson_key,scope,instruction) VALUES(?,?,?)",
            (key, lesson["scope"], lesson["instruction"]),
        )
        for rating, comment, category in (
            (-1, "Cliquei por engano.", "factual_accuracy"),
            (-1, "Não inventou informações.", "factual_accuracy"),
            (-1, "", "off_topic"),
            (1, "Informação errada.", "factual_accuracy"),
        ):
            _, aid = self.add_turn(1, "Como identificar informação falsa?", "Resposta.")
            feedback = record_feedback(self.db, aid, rating, comment, category)
            fid = feedback["feedback_id"]
            self.db.execute(
                "INSERT INTO assistant_feedback_learning_evidence"
                "(lesson_key,feedback_id,conversation_id,signal,evidence_excerpt)"
                " VALUES(?,?,1,'negative_feedback',?)", (key, fid, comment),
            )
            self.db.execute(
                "INSERT INTO assistant_feedback_learning_signals"
                "(source_key,signal_type,topic,rating,category,has_explanation)"
                " VALUES(?,'feedback','general',?,?,?)",
                (f"feedback:{fid}", rating, category, int(bool(comment))),
            )
            self.db.execute(
                "INSERT INTO assistant_feedback_learning_signal_lessons"
                "(source_key,lesson_key,explanation_support) VALUES(?,?,1)",
                (f"feedback:{fid}", key),
            )
        for _ in range(2):
            ensure_feedback_learning_schema(self.db)
            summary = get_feedback_learning_summary(self.db)
            self.assertEqual(summary["lessons"], [])
            self.assertEqual(summary["feedback"], {"total": 4, "positive": 1, "negative": 3})
            self.assertEqual(self.db.execute("SELECT COUNT(*) FROM assistant_feedback").fetchone()[0], 4)
            self.assertEqual(self.db.execute(
                "SELECT COUNT(*) FROM assistant_feedback_learning_signal_lessons"
            ).fetchone()[0], 0)
        # Uma primeira migração também não pode resgatar a regra rejeitada
        # pelo caminho de recuperação de orientações sem origem.
        self.db.execute("DROP TABLE assistant_feedback_learning_signal_lessons")
        self.db.execute("DROP TABLE assistant_feedback_learning_signals")
        ensure_feedback_learning_schema(self.db)
        self.assertEqual(get_feedback_learning_summary(self.db)["lessons"], [])

    def test_editing_same_feedback_keeps_conversation_and_application_counts(self):
        key = "global.fact_verification"
        _, aid = self.add_turn(1, "Explique Python.", "Resposta.")
        comment = "Você inventou informações."
        feedback = record_feedback(self.db, aid, -1, comment)
        fid = feedback["feedback_id"]
        record_feedback_learning(self.db, fid, aid, -1, comment)
        _, applied = self.add_turn(2, "Explique SQL.", "Resposta.")
        record_feedback_learning_application(self.db, applied, [key])
        for comment in ("Você inventou informações.", "Informação falsa.", "Informação falsa."):
            feedback = record_feedback(self.db, aid, -1, comment)
            self.assertEqual(feedback["feedback_id"], fid)
            self.assertEqual(record_feedback_learning(self.db, fid, aid, -1, comment), [key])
            row = get_feedback_learning_summary(self.db)["lessons"][0]
            self.assertEqual(row["conversation_count"], 1)
            self.assertEqual(row["evidence_count"], 1)
            self.assertEqual(row["application_count"], 1)
            excerpt = self.db.execute(
                "SELECT evidence_excerpt FROM assistant_feedback_learning_evidence WHERE feedback_id=?",
                (fid,),
            ).fetchone()[0]
            self.assertEqual(excerpt, comment)
        ensure_feedback_learning_schema(self.db)
        self.assertEqual(get_feedback_learning_summary(self.db)["lessons"][0]["conversation_count"], 1)

    def test_editing_feedback_replaces_only_unsupported_rules(self):
        _, aid = self.add_turn(1, "Explique Python.", "Resposta.")
        comment = "Informação falsa e resposta muito longa."
        feedback = record_feedback(self.db, aid, -1, comment)
        fid = feedback["feedback_id"]
        record_feedback_learning(self.db, fid, aid, -1, comment)
        self.assertEqual(len(get_feedback_learning_summary(self.db)["lessons"]), 2)
        comment = "Informação falsa."
        record_feedback(self.db, aid, -1, comment)
        self.assertEqual(record_feedback_learning(self.db, fid, aid, -1, comment), ["global.fact_verification"])
        rows = get_feedback_learning_summary(self.db)["lessons"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["conversation_count"], 1)
        self.assertEqual(rows[0]["evidence_count"], 1)

    def test_restart_preserves_supported_comment_and_category_only_votes(self):
        for category, comment in (
            ("factual_accuracy", ""),
            ("unverified_source", ""),
            ("other", "Você inventou informações."),
        ):
            _, aid = self.add_turn(1, "Explique Python.", "Resposta.")
            feedback = record_feedback(self.db, aid, -1, comment, category)
            record_feedback_learning(self.db, feedback["feedback_id"], aid, -1, comment, category)
        for _ in range(2):
            ensure_feedback_learning_schema(self.db)
            rows = get_feedback_learning_summary(self.db)["lessons"]
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["lesson_key"], "global.fact_verification")
            self.assertEqual(rows[0]["evidence_count"], 3)

    def test_first_legacy_migration_still_recovers_orphaned_lesson(self):
        self.db.execute("DROP TABLE assistant_feedback_learning_signal_lessons")
        self.db.execute("DROP TABLE assistant_feedback_learning_signals")
        lesson = LESSON_CATALOG["global.fact_verification"]
        self.db.execute(
            "INSERT INTO assistant_feedback_lessons(lesson_key,scope,instruction) VALUES(?,?,?)",
            ("global.fact_verification", lesson["scope"], lesson["instruction"]),
        )
        ensure_feedback_learning_schema(self.db)
        ensure_feedback_learning_schema(self.db)
        rows = get_feedback_learning_summary(self.db)["lessons"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["lesson_key"], "global.fact_verification")
        self.assertEqual(rows[0]["evidence_count"], 1)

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



    def test_migration_from_legacy_schema_preserves_lessons_and_aggregates_after_delete(self):
        legacy = sqlite3.connect(":memory:")
        legacy.row_factory = sqlite3.Row
        legacy.execute("PRAGMA foreign_keys = ON")
        try:
            legacy.executescript(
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
                INSERT INTO conversations(id,title) VALUES (1,'Conversa antiga');
                """
            )
            ensure_feedback_schema(legacy)
            legacy.execute(
                "INSERT INTO messages(conversation_id,role,content) "
                "VALUES(1,'user','Pesquise este canal no YouTube.')"
            )
            source_answer_id = legacy.execute(
                "INSERT INTO messages(conversation_id,role,content) "
                "VALUES(1,'assistant','Resposta com vídeos de outro canal.')"
            ).lastrowid
            feedback = record_feedback(
                legacy,
                source_answer_id,
                -1,
                "Os vídeos são de outro canal; confira a identidade do canal.",
                "wrong_youtube_channel",
            )
            legacy.execute(
                "INSERT INTO messages(conversation_id,role,content) "
                "VALUES(1,'user','Pesquise mais um canal no YouTube.')"
            )
            applied_answer_id = legacy.execute(
                "INSERT INTO messages(conversation_id,role,content) "
                "VALUES(1,'assistant','Resposta revisada.')"
            ).lastrowid

            legacy.executescript(
                """
                CREATE TABLE assistant_feedback_lessons (
                    lesson_key TEXT PRIMARY KEY,
                    scope TEXT NOT NULL,
                    instruction TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
                    updated_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
                );
                CREATE TABLE assistant_feedback_learning_evidence (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    lesson_key TEXT NOT NULL,
                    feedback_id INTEGER,
                    correction_message_id INTEGER,
                    conversation_id INTEGER NOT NULL,
                    signal TEXT NOT NULL CHECK(
                        signal IN ('negative_feedback','explicit_correction')
                    ),
                    evidence_excerpt TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
                    FOREIGN KEY(lesson_key)
                        REFERENCES assistant_feedback_lessons(lesson_key) ON DELETE CASCADE,
                    FOREIGN KEY(feedback_id)
                        REFERENCES assistant_feedback(id) ON DELETE CASCADE,
                    FOREIGN KEY(correction_message_id)
                        REFERENCES messages(id) ON DELETE CASCADE,
                    FOREIGN KEY(conversation_id)
                        REFERENCES conversations(id) ON DELETE CASCADE,
                    CHECK(feedback_id IS NOT NULL OR correction_message_id IS NOT NULL)
                );
                CREATE TABLE assistant_feedback_learning_applications (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    assistant_message_id INTEGER NOT NULL,
                    lesson_key TEXT NOT NULL,
                    applied_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
                    outcome_feedback_id INTEGER,
                    outcome_rating INTEGER CHECK(outcome_rating IN (-1,1)),
                    outcome_category TEXT NOT NULL DEFAULT 'other',
                    outcome_at TEXT,
                    UNIQUE(assistant_message_id,lesson_key),
                    FOREIGN KEY(assistant_message_id)
                        REFERENCES messages(id) ON DELETE CASCADE,
                    FOREIGN KEY(outcome_feedback_id)
                        REFERENCES assistant_feedback(id) ON DELETE SET NULL
                );
                """
            )
            lesson = LESSON_CATALOG["youtube.channel_identity"]
            legacy.execute(
                """
                INSERT INTO assistant_feedback_lessons(lesson_key,scope,instruction)
                VALUES(?,?,?)
                """,
                (
                    "youtube.channel_identity",
                    lesson["scope"],
                    lesson["instruction"],
                ),
            )
            legacy.execute(
                """
                INSERT INTO assistant_feedback_learning_evidence(
                    lesson_key,feedback_id,conversation_id,signal,evidence_excerpt
                ) VALUES('youtube.channel_identity',?,1,'negative_feedback',?)
                """,
                (
                    feedback["feedback_id"],
                    "Comentário privado que não deve sobreviver à exclusão.",
                ),
            )
            legacy.execute(
                """
                INSERT INTO assistant_feedback_learning_applications(
                    assistant_message_id,lesson_key,outcome_rating
                ) VALUES(?,'youtube.channel_identity',1)
                """,
                (applied_answer_id,),
            )
            legacy.commit()

            ensure_feedback_learning_schema(legacy)
            ensure_feedback_learning_schema(legacy)
            summary_before_delete = get_feedback_learning_summary(legacy)
            lesson_before_delete = summary_before_delete["lessons"][0]
            self.assertEqual(summary_before_delete["feedback"]["negative"], 1)
            self.assertEqual(lesson_before_delete["evidence_count"], 1)
            self.assertEqual(lesson_before_delete["conversation_count"], 1)
            self.assertEqual(lesson_before_delete["application_count"], 1)
            self.assertEqual(lesson_before_delete["positive_outcomes"], 1)

            legacy.execute(
                "DELETE FROM assistant_feedback WHERE conversation_id=1"
            )
            legacy.execute("DELETE FROM conversations WHERE id=1")
            migrated_summary = get_feedback_learning_summary(legacy)
            migrated_lesson = migrated_summary["lessons"][0]
            self.assertEqual(migrated_summary["feedback"]["negative"], 1)
            self.assertEqual(migrated_lesson["evidence_count"], 1)
            self.assertEqual(migrated_lesson["conversation_count"], 1)
            self.assertEqual(migrated_lesson["application_count"], 1)
            self.assertEqual(migrated_lesson["positive_outcomes"], 1)
            self.assertIn(
                "canais homônimos",
                build_feedback_context(legacy, "Pesquise outro canal no YouTube."),
            )
            self.assertEqual(
                legacy.execute(
                    "SELECT COUNT(*) FROM assistant_feedback_learning_evidence"
                ).fetchone()[0],
                0,
            )
            self.assertEqual(
                legacy.execute(
                    "SELECT COUNT(*) FROM assistant_feedback_learning_applications"
                ).fetchone()[0],
                0,
            )
        finally:
            legacy.close()



if __name__ == "__main__":
    unittest.main()
