import sqlite3
import unittest

from backend.memory.message_retrieval import (
    build_literal_message_reply,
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



    def test_literal_retrieval_returns_exact_stored_content_and_metadata(self):
        original = "Linha 1\nSugestões ainda pendentes\nFinal: Pend"
        self.db.execute(
            "UPDATE messages SET content=? WHERE id=72",
            (original,),
        )
        reply = build_literal_message_reply(
            self.db,
            1,
            "Recupere a mensagem #72 e apresente o conteúdo integral exatamente como está armazenado.",
        )

        self.assertIsNotNone(reply)
        self.assertIn("MENSAGEM #72 | AUTOR=assistant", reply)
        self.assertIn(f"CARACTERES_ORIGINAIS={len(original)}", reply)
        self.assertIn(original, reply)

    def test_literal_retrieval_returns_only_requested_last_characters(self):
        original = "INÍCIO-" + ("x" * 150) + "-FIM"
        self.db.execute(
            "UPDATE messages SET content=? WHERE id=72",
            (original,),
        )
        reply = build_literal_message_reply(
            self.db,
            1,
            "Recupere a mensagem #72 e apresente somente os últimos 12 caracteres exatamente como estão armazenados.",
        )

        self.assertIsNotNone(reply)
        self.assertIn(original[-12:], reply)
        self.assertNotIn(original[:-12], reply)
        self.assertIn("CARACTERES_ORIGINAIS=", reply)
        self.assertIn("CARACTERES_EXIBIDOS=12", reply)

    def test_literal_retrieval_reports_missing_ids_without_cross_conversation_content(self):
        reply = build_literal_message_reply(
            self.db,
            1,
            "Recupere a mensagem #76 e apresente o conteúdo integral.",
        )

        self.assertIn("MENSAGEM #76 | NÃO ENCONTRADA NESTA CONVERSA", reply)
        self.assertNotIn("Conteúdo privado de outra conversa.", reply)

    def test_literal_retrieval_does_not_activate_for_analysis_requests(self):
        reply = build_literal_message_reply(
            self.db,
            1,
            "Analise a mensagem #72 e explique o que ela significa.",
        )

        self.assertIsNone(reply)

    def test_literal_retrieval_uses_a_safe_fence_for_content_with_backticks(self):
        original = "Texto com " + chr(96) * 3 + " dentro do conteúdo."
        self.db.execute(
            "UPDATE messages SET content=? WHERE id=72",
            (original,),
        )
        reply = build_literal_message_reply(
            self.db,
            1,
            "Recupere a mensagem #72 e reproduza o conteúdo literalmente.",
        )

        self.assertIn(original, reply)
        self.assertIn(chr(96) * 4, reply)



    def test_extracts_message_ids_when_request_uses_portuguese_plural_without_retrieval_verb(self):
        self.assertEqual(
            extract_requested_message_ids(
                "Analise as mensagens #72 e #76 e compare o conteúdo entre elas."
            ),
            (72, 76),
        )

    def test_analysis_with_original_content_does_not_activate_literal_retrieval(self):
        requests = (
            "Compare o texto original das mensagens #72 e #76.",
            "Analise as mensagens #72 e #76 e compare o conteúdo original de cada uma.",
            "Analise o conteúdo integral da mensagem #72 e explique seu significado.",
            "Analise os últimos 12 caracteres da mensagem #72.",
        )

        for request in requests:
            with self.subTest(request=request):
                self.assertIsNone(
                    build_literal_message_reply(self.db, 1, request)
                )

    def test_literal_retrieval_requires_output_action_and_fidelity_request(self):
        request = (
            "Recupere a mensagem #72 diretamente do banco de dados desta conversa. "
            "Apresente o conteúdo integral, o autor e o número de caracteres, "
            "sem resumir ou alterar."
        )
        reply = build_literal_message_reply(self.db, 1, request)

        self.assertIsNotNone(reply)
        self.assertIn("Conteúdo integral da mensagem setenta e dois.", reply)


    def test_negated_summarization_is_a_fidelity_instruction_not_analysis_intent(self):
        request = (
            "Recupere a mensagem #72 diretamente do banco de dados desta conversa. "
            "Apresente o conteúdo integral, o autor e o número de caracteres, "
            "sem resumir ou alterar."
        )
        reply = build_literal_message_reply(self.db, 1, request)

        self.assertIsNotNone(reply)
        self.assertIn("RECUPERAÇÃO LITERAL DO HISTÓRICO", reply)
        self.assertIn("CARACTERES_ORIGINAIS=", reply)
        self.assertIn("Conteúdo integral da mensagem setenta e dois.", reply)

    def test_literal_retrieval_does_not_override_analysis_when_literal_output_is_negated(self):
        request = (
            "Analise as mensagens #72 e #76. Compare os assuntos abordados, "
            "identifique as diferenças entre elas e explique como uma complementa "
            "a outra. Não reproduza os textos integralmente. Faça uma análise "
            "interpretativa baseada no conteúdo original das duas mensagens."
        )

        reply = build_literal_message_reply(self.db, 1, request)

        self.assertIsNone(reply)
        self.assertEqual(extract_requested_message_ids(request), (72, 76))

if __name__ == "__main__":
    unittest.main()
