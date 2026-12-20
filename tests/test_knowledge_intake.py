"""Spontaneous intake regression: all evidence and Qwen responses are synthetic."""
from contextlib import ExitStack
import copy
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

from offline_routes import OfflineRouteTestCase
from backend.api import routes
from backend.core.database import connect, initialize_database
from backend.memory import knowledge_intake as intake
from test_knowledge_general import anime, metadata
from test_knowledge_learning import research_for


class IntakeDetectionTests(unittest.TestCase):
    def test_complete_statements_create_neutral_queries(self):
        cases = (
            ("Eu descobri que David Martinez é um personagem do anime Cyberpunk: Edgerunners.",
             "public_anime", "Cyberpunk: Edgerunners", "De qual anime é o personagem David Martinez?"),
            ("Você sabia que SQLite é um banco de dados?", "public_type", "banco de dados",
             "O que é SQLite?"),
            ("Na verdade, Brasília é a capital do Brasil.", "public_capital", "Brasília",
             "Qual é a capital de Brasil?"),
            ("Não, a LEGO foi fundada em 1932.", "foundation_year", 1932,
             "Quando a LEGO foi fundada?"),
            ("Pesquise se SQLite é um banco de dados.", "public_type", "banco de dados",
             "O que é SQLite?"),
        )
        for text, relation, value, query in cases:
            with self.subTest(text=text):
                claim = intake.detect(text, private=routes._private_text)
                self.assertIsNotNone(claim)
                self.assertEqual((claim.relation, claim.value, claim.query), (relation, value, query))

    def test_abstain_hypothetical_quotes_commands_private_and_mixed(self):
        for text in (
            "Acho que SQLite é um banco de dados.",
            "Se SQLite é um banco de dados, posso usar?",
            "Imagine que SQLite é um banco de dados.",
            '"SQLite é um banco de dados."',
            "O projeto Atlas é um banco de dados.",
            "Meu Atlas é um banco de dados.",
            "Nosso Atlas é um banco de dados.",
            "Meu CPF é 123.456.789-00. SQLite é um banco de dados.",
            "SQLite é um banco de dados. Python é uma linguagem de programação.",
            "SQLite é um banco de dados, mas não tenho certeza.",
            "Salve SQLite é um banco de dados.",
            "David Martinez é um personagem do anime Cyberpunk: Edgerunners. Sem pesquisar.",
            "A empresa desconhecida foi fundada em 1932.",
            "A LEGO foi fundada em 2999.",
            "SQLite não é um banco de dados.",
            "Disse que SQLite é um banco de dados.",
            "Meu contato é pessoa@example.org",
            "O que é SQLite?",
        ):
            with self.subTest(text=text):
                self.assertIsNone(intake.detect(text, private=routes._private_text))


class IntakeRouteTests(OfflineRouteTestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "alexia.sqlite3"
        initialize_database(self.path)
        with connect(self.path) as db:
            db.execute("INSERT INTO conversations(id,title) VALUES(1,'Primeira'),(2,'Outra'),(3,'Terceira')")
        self.config = dict(provider="local", mode="hybrid", sinapse_enabled="true",
                           feedback_learning_enabled="false")
        stack = ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(patch.object(routes, "connect", side_effect=lambda: connect(self.path)))
        stack.enter_context(patch.object(routes, "get_config", return_value=self.config))
        self.search = stack.enter_context(patch.object(routes, "execute_research"))
        self.model = stack.enter_context(patch.object(routes, "generate_local_reply",
                                                       return_value="Resposta simulada."))

    def evidence(self, data):
        context = "PESQUISA EXTERNA VERIFICÁVEL\n" + "\n".join(
            f"[[SRC:{s['citation_id']}]] {s['snippet']}" for s in data["sources"])
        self.search.return_value = context, copy.deepcopy(data)

    def send(self, text, conversation=1):
        return routes.send_message(conversation, routes.MessageInput(content=text))

    def count(self, table="sinapse_learned_facts"):
        with connect(self.path) as db:
            return db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]

    def test_learn_spontaneous_anime_neutral_search_and_reuse(self):
        self.evidence(anime())
        result = self.send("Descobri que David Martinez é um personagem do anime Cyberpunk: Edgerunners.")
        self.assertIn("corroboram", result["assistant_message"])
        self.assertIn("Cyberpunk: Edgerunners", result["assistant_message"])
        self.search.assert_called_once_with("De qual anime é o personagem David Martinez?", topic="general")
        self.assertEqual(self.count(), 1)
        self.model.assert_not_called()
        routes.delete_conversation(1)
        result = self.send("Você sabia que David Martinez é personagem do anime Cyberpunk: Edgerunners?", 2)
        self.assertEqual(result["source"], "sinapse")
        self.search.assert_called_once()
        self.model.assert_not_called()
        self.config["mode"] = "local"
        result = self.send("De qual anime é o personagem David Martinez?", 3)
        self.assertEqual(result["source"], "sinapse")
        self.assertEqual(self.count(), 1)

    def test_type_learned_from_statement_is_used_by_qwen_for_later_definition(self):
        self.evidence(metadata("SQLite", "SQLite is a database.", "SQLite é um banco de dados."))
        first = self.send("Eu descobri que SQLite é um banco de dados.")
        self.assertIn("corroboram", first["assistant_message"])
        self.search.assert_called_once_with("O que é SQLite?", topic="general")
        self.model.assert_not_called()
        self.config["mode"] = "local"
        self.send("O que é SQLite?", 2)
        self.search.assert_called_once()
        self.model.assert_called_once()
        evidence = self.model.call_args.kwargs["local_evidence"]
        self.assertIn("Classificação pública verificada", evidence)
        self.assertIn("banco de dados", evidence)

    def test_wrong_user_claim_never_becomes_knowledge(self):
        self.evidence(metadata("Brasil", "The capital of Brasil is Brasília.",
                               "Brasília é a capital do Brasil."))
        result = self.send("Li que a capital do Brasil é Salvador.")
        self.assertIn("outra informação", result["assistant_message"])
        self.assertIn("Brasília", result["assistant_message"])
        self.search.assert_called_once_with("Qual é a capital de Brasil?", topic="general")
        with connect(self.path) as db:
            values = db.execute("SELECT value FROM sinapse_learned_facts").fetchall()
            self.assertEqual([row[0] for row in values], ['"Brasília"'])

    def test_historical_uses_existing_official_verifier(self):
        self.evidence(research_for())
        result = self.send("Você sabia que a LEGO foi fundada em 1932?")
        self.assertIn("1932", result["assistant_message"])
        self.assertIn("corroboram", result["assistant_message"])
        self.search.assert_called_once_with("Quando a LEGO foi fundada?", topic="general")
        self.assertEqual(self.count(), 1)
        self.config["mode"] = "local"
        result = self.send("A LEGO foi fundada em 1932.", 2)
        self.assertEqual(result["source"], "sinapse")
        self.search.assert_called_once()

    def test_local_contradiction_does_not_overwrite(self):
        self.evidence(anime())
        self.send("David Martinez é personagem do anime Cyberpunk: Edgerunners.")
        self.config["mode"] = "local"
        result = self.send("Corrigindo: David Martinez é personagem do anime Outro Anime.", 2)
        self.assertIn("diverge", result["assistant_message"])
        self.assertIn("Cyberpunk: Edgerunners", result["assistant_message"])
        self.search.assert_called_once()
        self.assertEqual(self.count("sinapse_learned_events"), 1)

    def test_hybrid_contradiction_revalidates_and_quarantines_conflicting_sources(self):
        self.evidence(anime())
        self.send("David Martinez é personagem do anime Cyberpunk: Edgerunners.")
        self.evidence(anime("Outro Anime"))
        result = self.send("Corrigindo: David Martinez é personagem do anime Outro Anime.", 2)
        self.assertIn("divergentes", result["assistant_message"])
        self.assertEqual(self.search.call_count, 2)
        with connect(self.path) as db:
            row = db.execute("SELECT value,state FROM sinapse_learned_facts").fetchone()
            self.assertEqual(row[0], '"Cyberpunk: Edgerunners"')
            self.assertEqual(row[1], "contested")

    def test_unverified_claim_does_not_persist_or_trigger_second_inference(self):
        data = anime()
        data["sources"][1]["snippet"] = data["sources"][0]["snippet"]
        self.evidence(data)
        result = self.send("David Martinez é personagem do anime Cyberpunk: Edgerunners.")
        self.assertIn("Ainda não consegui corroborar", result["assistant_message"])
        self.assertEqual(self.count(), 0)
        self.assertEqual(self.count("sinapse_learned_events"), 0)
        self.model.assert_not_called()

    def test_local_unknown_and_disabled_sinapse_do_not_search(self):
        self.config["mode"] = "local"
        self.send("SQLite é um banco de dados.")
        self.search.assert_not_called()
        self.assertEqual(self.count(), 0)
        self.config.update(mode="hybrid", sinapse_enabled="false")
        self.send("SQLite é um banco de dados.", 2)
        self.search.assert_not_called()
        self.model.assert_called_once()

    def test_known_private_project_not_sent_to_research(self):
        with connect(self.path) as db:
            db.execute("""
                INSERT INTO conversation_memory(conversation_id,memory_key,category,content,origin,status)
                VALUES(1,'project.name','project','Nome do projeto: Atlas.','user','confirmed')
            """)
        self.send("Atlas é um banco de dados.")
        result = self.send("Pesquise se Atlas é um banco de dados.")
        self.assertIn("privacidade", result["assistant_message"].lower())
        self.send("Meu endereço: Rua das Flores, 123. SQLite é um banco de dados.")
        self.search.assert_not_called()
        self.assertEqual(self.count(), 0)

    def test_research_prohibition_and_hypothetical_do_not_trigger_intake(self):
        self.send("SQLite é um banco de dados. Sem pesquisar.")
        self.send("Acho que SQLite é um banco de dados.", 2)
        self.search.assert_not_called()
        self.assertEqual(self.count(), 0)
