import sqlite3
import unittest

from backend.analysis.question_analyzer import analyze_question
from backend.memory.user_preferences import (
    build_user_preferences_context,
    ensure_user_preferences_schema,
    get_active_user_preferences,
    persist_explicit_user_preference,
)


class UserPreferenceTests(unittest.TestCase):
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
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id INTEGER NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
            );
            INSERT INTO conversations(id, title) VALUES(1, 'Primeira conversa');
            INSERT INTO conversations(id, title) VALUES(2, 'Segunda conversa');
            """
        )
        ensure_user_preferences_schema(self.db)

    def tearDown(self):
        self.db.close()

    def add_user_message(self, conversation_id, content):
        cursor = self.db.execute(
            "INSERT INTO messages(conversation_id, role, content) VALUES(?, 'user', ?)",
            (conversation_id, content),
        )
        return cursor.lastrowid

    def test_explicit_youtube_preference_is_persisted_with_source(self):
        content = (
            "Quero estabelecer uma preferência: quando eu perguntar se você conhece "
            "um canal do YouTube, responda de maneira breve, explique o tema principal "
            "e apresente o link oficial."
        )
        message_id = self.add_user_message(1, content)

        self.assertTrue(
            persist_explicit_user_preference(self.db, message_id, content)
        )

        saved = get_active_user_preferences(self.db)
        self.assertEqual(len(saved), 1)
        self.assertEqual(saved[0]["scope"], "youtube_channel")
        self.assertEqual(saved[0]["source_message_id"], message_id)
        self.assertIn("link oficial", saved[0]["instruction"])

    def test_preference_is_retrieved_in_another_conversation_for_matching_topic(self):
        content = (
            "Quero estabelecer uma preferência: quando eu perguntar sobre um canal "
            "do YouTube, responda brevemente e apresente o link oficial."
        )
        message_id = self.add_user_message(1, content)
        persist_explicit_user_preference(self.db, message_id, content)

        analysis = analyze_question("Você conhece o canal Curso em Vídeo?")
        context = build_user_preferences_context(self.db, analysis)

        self.assertIn("youtube_channel", context)
        self.assertIn("link oficial", context)

    def test_youtube_preference_is_not_injected_into_unrelated_topics(self):
        content = (
            "Quero estabelecer uma preferência: quando eu perguntar sobre um canal "
            "do YouTube, responda brevemente e apresente o link oficial."
        )
        message_id = self.add_user_message(1, content)
        persist_explicit_user_preference(self.db, message_id, content)

        analysis = analyze_question("Como funciona uma conexão USB?")
        context = build_user_preferences_context(self.db, analysis)

        self.assertEqual(context, "")

    def test_latest_explicit_preference_replaces_previous_rule_in_same_scope(self):
        first = (
            "Quero estabelecer uma preferência: quando eu perguntar sobre canais "
            "do YouTube, responda brevemente."
        )
        second = (
            "Quero estabelecer uma preferência: quando eu perguntar sobre canais "
            "do YouTube, explique o tema principal e inclua o link oficial."
        )
        first_id = self.add_user_message(1, first)
        second_id = self.add_user_message(2, second)

        persist_explicit_user_preference(self.db, first_id, first)
        persist_explicit_user_preference(self.db, second_id, second)

        saved = get_active_user_preferences(self.db)
        self.assertEqual(len(saved), 1)
        self.assertEqual(saved[0]["source_message_id"], second_id)
        self.assertIn("tema principal", saved[0]["instruction"])

    def test_preference_is_not_guessed_from_an_ordinary_statement(self):
        content = "Gosto de respostas breves quando pergunto sobre canais do YouTube."
        message_id = self.add_user_message(1, content)

        self.assertFalse(
            persist_explicit_user_preference(self.db, message_id, content)
        )
        self.assertEqual(get_active_user_preferences(self.db), [])

    def test_unknown_preference_scope_is_not_saved_as_active(self):
        content = (
            "Quero estabelecer uma preferência: quando eu perguntar sobre astronomia, "
            "explique com analogias visuais."
        )
        message_id = self.add_user_message(1, content)

        self.assertFalse(
            persist_explicit_user_preference(self.db, message_id, content)
        )
        self.assertEqual(get_active_user_preferences(self.db), [])


    def test_budget_prefers_specific_scope_even_after_source_chat_deletion(self):
        for rule in ("Em Python, explique com exemplos. " + "A" * 560,
                     "Em todas as respostas, seja breve. " + "B" * 560):
            content = "Quero estabelecer uma preferência: " + rule
            mid = self.add_user_message(1, content)
            self.assertTrue(persist_explicit_user_preference(self.db, mid, content))
        self.db.execute("DELETE FROM conversations WHERE id=1")
        analysis = analyze_question("Como usar listas em Python?")
        context = build_user_preferences_context(self.db, analysis, max_chars=1200)
        self.assertLessEqual(len(context), 1200)
        self.assertIn("Em Python", context)
        self.assertIn("origem não disponível", context)
        self.assertNotIn("Em todas", context)
        self.assertEqual(len(get_active_user_preferences(self.db)), 2)

    def test_quoted_example_is_not_a_declaration(self):
        text = "Exemplo: Quero estabelecer uma preferência: sempre responda em inglês."
        mid = self.add_user_message(1, text)
        self.assertFalse(persist_explicit_user_preference(self.db, mid, text))

    def test_overlong_preference_is_rejected_instead_of_silently_truncated(self):
        content = "Quero estabelecer uma preferência: " + ("x" * 1300)
        message_id = self.add_user_message(1, content)

        self.assertFalse(
            persist_explicit_user_preference(self.db, message_id, content)
        )
        self.assertEqual(get_active_user_preferences(self.db), [])


if __name__ == "__main__":
    unittest.main()
