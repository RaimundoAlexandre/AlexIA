"""Regression coverage for local, literal recall and historical send counts."""
import tempfile
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from offline_routes import OfflineRouteTestCase
from backend.analysis.question_analyzer import analyze_question
from backend.api import routes
from backend.core import database
from backend.main import app
from backend.memory.message_retrieval import build_history_reply, history_request


class HistoryRecallTests(OfflineRouteTestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.path = Path(stack.enter_context(tempfile.TemporaryDirectory())) / "history.sqlite3"
        database.initialize_database(self.path)
        stack.enter_context(patch.object(routes, "connect", lambda: database.connect(self.path)))
        config = {"provider": "local", "mode": "hybrid", "sinapse_enabled": "true"}
        stack.enter_context(patch.object(routes, "get_config", return_value=config))
        self.model = stack.enter_context(patch.object(routes, "generate_local_reply",
                                                    side_effect=AssertionError("unexpected generation")))
        self.web = stack.enter_context(patch.object(routes, "execute_research",
                                                  side_effect=AssertionError("unexpected web search")))
        self.sinapse = stack.enter_context(patch.object(routes.sinapse, "consult",
                                                      side_effect=AssertionError("unexpected consultation")))
        self.client = TestClient(app, base_url="http://127.0.0.1:8765")
        self.addCleanup(self.client.close)
        with database.connect(self.path) as db:
            db.execute("INSERT INTO conversations(id,title) VALUES(1,'A'),(2,'B'),(3,'C')")

    def insert(self, cid, entries):
        with database.connect(self.path) as db:
            return [
                db.execute("INSERT INTO messages(conversation_id,role,content,generation_status) VALUES(?,?,?,?)",
                           (cid, role, text, state)).lastrowid
                for role, text, state in entries
            ]

    def user(self, cid, *contents):
        return self.insert(cid, [("user", content, "completed") for content in contents])

    def ask(self, question, cid=1):
        response = self.client.post(f"/api/conversations/{cid}/messages", json={"content": question})
        response.raise_for_status()
        result = response.json()
        self.assertEqual(result["source"], "application")
        self.assertIsNone(result["research_metadata"])
        self.model.assert_not_called()
        self.web.assert_not_called()
        self.sinapse.assert_not_called()
        return result["assistant_message"]

    def test_t105_t106_long_history_and_exact_count(self):
        first = "Pode me falar mais sobre vc?"
        last = "mostre pra mim 4 palavras aleatorias e cada uma em uma cor diferente?"
        self.user(2, "Qual é o segredo de outra conversa?")
        self.user(1, "bom dia", "Boa noite!")
        first_id = self.user(1, first)[0]
        for i in range(100):
            # Repeated user messages count individually; assistant answers
            # never increment the count or qualify as first/last user questions.
            self.insert(1, [("assistant", "Qual é a próxima pergunta?", "completed"),
                            ("user", "Mensagem repetida.", "completed")])
        last_id = self.user(1, last)[0]
        question = "qual a ultima e a primeira pergunta que te mandei? só lembrando que saldação n é pergunta"
        answer = self.ask(question)
        self.assertIn(f"Última pergunta — mensagem #{last_id}", answer)
        self.assertIn(f"Primeira pergunta — mensagem #{first_id}", answer)
        self.assertIn(f"```\n{first}\n```", answer)
        self.assertIn(f"```\n{last}\n```", answer)
        self.assertNotIn(question, answer)
        self.assertNotIn("segredo", answer)
        count = self.ask("e quantas perguntas(inclua as saldações) que te mandei ate agora sem contar essa que estou fazendo agora?")
        self.assertIn("**105 mensagens**", count)
        self.assertIn("declarações e pedidos", count)
        self.assertIn("não contei esta mensagem", count)
        self.assertIn("**1 mensagem**", self.ask("Quantas mensagens eu enviei?", 2))

    def test_empty_history_and_only_greetings(self):
        self.assertIn("Não encontrei", self.ask("Qual foi minha primeira pergunta?", 3))
        self.assertIn("**0 mensagens**", self.ask("Quantas mensagens eu enviei?", 2))
        self.user(1, "Olá!", "Oi, tudo bem?", "Boa noite, AlexIA.")
        self.assertIn("Não encontrei", self.ask("Qual foi minha última pergunta?"))

    def test_cutoff_failed_submissions_whitespace_and_exact_fence(self):
        original = "  Qual é o valor de `x`?\n```\nÁrvore  🐍\n```\n"
        first = self.user(1, original)[0]
        self.insert(1, [("assistant", "Uma resposta?", "completed"),
                        ("user", "Qual é o estado da geração?", "failed")])
        before = self.user(1, "Qual a minha primeira pergunta?")[0]
        self.user(1, "Qual mensagem chegou depois do limite?")
        with database.connect(self.path) as db:
            answer = build_history_reply(db, 1, "Qual foi minha primeira pergunta?", before)
            self.assertIn(f"mensagem #{first}", answer)
            self.assertIn("````\n" + original + "\n````", answer)
            last = build_history_reply(db, 1, "Qual foi minha última pergunta?", before)
            self.assertIn("Qual é o estado da geração?", last)
            self.assertNotIn("depois do limite", last)
            count = build_history_reply(db, 1, "Quantas mensagens eu enviei?", before)
            self.assertIn("**2 mensagens**", count)

    def test_question_heuristic_and_inclusive_count_are_distinct(self):
        self.user(1, "Oi?", "https://example.invalid/path?", "Como combinado, farei isso.",
                  "Quem escreveu o livro", "Explique isso.", "Você sabe?", "Obrigado!")
        answer = self.ask("Quantas perguntas eu fiz sem contar esta?")
        self.assertIn("**2 mensagens com forma de pergunta**", answer)
        self.assertIn("classificação textual", answer)
        # Previous query counts as one submission; greeting inclusion is
        # explicitly defined as all sends, not just grammatical questions.
        answer = self.ask("Quantas perguntas te fiz até agora, incluindo as saudações?")
        self.assertIn("**8 mensagens**", answer)

    def test_local_request_patterns_do_not_capture_other_questions(self):
        for question in (
            "Qual a primeira pergunta do ENEM?",
            "Quantas perguntas tem a prova?",
            "Quantas perguntas eu fiz incluindo esta?",
            "Quantas mensagens enviei em outras conversas?",
            "Qual foi a última pergunta que te fiz e explique a resposta?",
            "Pesquise quantas perguntas o candidato respondeu.",
        ):
            with self.subTest(question=question):
                self.assertIsNone(history_request(question))
                self.assertNotEqual(analyze_question(question).intent, "history_recall")
        for question in (
            "Qual a primeira pergunta que te mandei?",
            "Quais foram minhas primeira e última perguntas nesta conversa?",
            "Qual foi minha última mensagem?",
            "Quantas mensagens eu enviei?",
            "Quantos envios fiz neste chat?",
            "Quantas mensagens enviei nesta conversa até agora?",
            "Quantas mensagens eu enviei sem contar saudações?",
        ):
            with self.subTest(question=question):
                self.assertIsNotNone(history_request(question))
                analysis = analyze_question(question)
                self.assertEqual(analysis.intent, "history_recall")
                self.assertFalse(analysis.requires_web_search)
