import sqlite3
import unittest

from backend.memory.message_retrieval import (
    build_requested_message_context,
    extract_requested_message_ids,
)


class MessageRetrievalTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            CREATE TABLE conversations (
                id INTEGER PRIMARY KEY,
                title TEXT
            );
            CREATE TABLE messages (
                id INTEGER PRIMARY KEY,
                conversation_id INTEGER NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL
            );
            INSERT INTO conversations(id, title) VALUES
                (1, 'Conversa atual'),
                (2, 'Outra conversa');
            INSERT INTO messages(id, conversation_id, role, content) VALUES
                (72, 1, 'assistant', 'Conteúdo integral da mensagem setenta e dois.'),
                (76, 2, 'assistant', 'Conteúdo privado de outra conversa.');
        """)

    def tearDown(self):
        self.db.close()

    def test_extracts_explicit_message_ids_in_request_order(self):
        self.assertEqual(
            extract_requested_message_ids(
                "Recupere as mensagens #72 e #76, sem resumir."
            ),
            (72, 76),
        )

    def test_ignores_hash_numbers_without_message_reference_cue(self):
        self.assertEqual(
            extract_requested_message_ids("#72 é apenas o título de uma seção."),
            (),
        )

    def test_retrieval_is_scoped_to_the_current_conversation(self):
        context, characters = build_requested_message_context(
            self.db,
            1,
            "Recupere as mensagens #72 e #76.",
        )

        self.assertIn("Conteúdo integral da mensagem setenta e dois.", context)
        self.assertIn("MENSAGEM #72", context)
        self.assertIn("IDs não encontrados nesta conversa: #76", context)
        self.assertNotIn("Conteúdo privado de outra conversa.", context)
        self.assertEqual(
            characters,
            len("Conteúdo integral da mensagem setenta e dois."),
        )

    def test_returns_empty_context_when_no_explicit_message_ids_are_requested(self):
        context, characters = build_requested_message_context(
            self.db,
            1,
            "Vamos continuar o assunto anterior.",
        )
        self.assertEqual(context, "")
        self.assertEqual(characters, 0)


if __name__ == "__main__":
    unittest.main()
