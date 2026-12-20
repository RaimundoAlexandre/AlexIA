"""Bounded multi-claim learning: temporary SQLite, synthetic research/Qwen."""
import copy
import json
import sqlite3
import unittest
from unittest.mock import patch

from offline_routes import OfflineRouteTestCase
from backend.api import routes
from backend.analysis.generation_budget import GenerationBudget, use_generation_budget
from backend.core.database import connect
from backend.memory import knowledge_batch as kb, knowledge_general as kg
from backend.providers import local
import test_knowledge_intake as fixtures
from test_knowledge_general import anime, metadata
from test_knowledge_learning import research_for

TWO = "SQLite é um banco de dados. A LEGO foi fundada em 1932."
ANIME = "David Martinez é personagem do anime Cyberpunk: Edgerunners."
COMPLEX = "Brasília ocupa o posto de capital do Brasil. SQLite pertence à categoria de banco de dados."
PROPOSAL = json.dumps([{"slot": 1, "subject": "Brasil", "value": "Brasília"},
                       {"slot": 2, "subject": "SQLite", "value": "banco de dados"}])


def database():
    return metadata("SQLite", "SQLite is a database.", "SQLite é um banco de dados.")


def capital():
    return metadata("Brasil", "The capital of Brasil is Brasília.", "Brasília é a capital do Brasil.")


def evidence(data):
    return ("PESQUISA EXTERNA VERIFICÁVEL\n" + "\n".join(
        f"[[SRC:{s['citation_id']}]] {s['snippet']}" for s in data["sources"]), copy.deepcopy(data))


class BatchGuardTests(unittest.TestCase):
    def test_split_sentences_semicolon_conjunction_and_lines(self):
        for separator in (". ", "; ", ", ", " e ", "\n"):
            window = kb.detect("SQLite é um banco de dados" + separator + "A LEGO foi fundada em 1932.")
            self.assertIsNotNone(window)
            self.assertEqual(len(window.parts), 2)
            self.assertFalse(window.semantic_slots)
        window = kb.detect(COMPLEX)
        self.assertEqual(set(window.semantic_slots), {1, 2})

    def test_refuse_mixed_tasks_private_hypothetical_and_over_limit(self):
        for text in (
            TWO + " Explique as diferenças.",
            TWO + " " + ANIME + " Python é uma linguagem de programação.",
            "SQLite é um banco de dados. Acho que LEGO foi fundada em 1932.",
            "Meu projeto Atlas é um banco de dados. " + ANIME,
            "Meu telefone é 85999991234. " + TWO,
            "SQLite é um banco de dados. A LEGO foi fundada em 1932?",
            '"SQLite é um banco de dados." ' + ANIME,
            "SQLite é um banco de dados, mas não quero pesquisar. " + ANIME,
        ):
            with self.subTest(text=text):
                self.assertIsNone(kb.detect(text, private=routes._private_text))

    def test_proposal_is_bound_to_specific_slot_and_duplicates_refused(self):
        window = kb.detect(COMPLEX)
        self.assertEqual([c.subject for c in kb.candidates_from_proposal(window, PROPOSAL)], ["Brasil", "SQLite"])
        swapped = json.dumps([{"slot": 1, "subject": "SQLite", "value": "banco de dados"},
                              {"slot": 2, "subject": "SQLite", "value": "banco de dados"}])
        first, second = kb.candidates_from_proposal(window, swapped)
        self.assertIsNone(first)
        self.assertEqual(second.subject, "SQLite")
        duplicate = json.dumps([{"slot": 1, "subject": "Brasil", "value": "Brasília"}] * 2)
        self.assertEqual(kb.candidates_from_proposal(window, duplicate), (None, None))


class BatchRouteTests(OfflineRouteTestCase):
    setUp = fixtures.IntakeRouteTests.setUp
    send = fixtures.IntakeRouteTests.send
    count = fixtures.IntakeRouteTests.count

    def test_two_facts_independently_validated_and_reused(self):
        self.search.side_effect = [evidence(database()), evidence(research_for())]
        with patch.object(routes, "propose_public_claim") as proposal:
            result = self.send(TWO)
            self.assertIn("banco de dados", result["assistant_message"])
            self.assertIn("1932", result["assistant_message"])
            self.assertEqual(self.count(), 2)
            self.assertEqual(self.search.call_count, 2)
            self.assertEqual(self.search.call_args_list[0].args[0], "O que é SQLite?")
            self.assertEqual(self.search.call_args_list[1].args[0], "Quando A LEGO foi fundada?")
            self.assertIn("https://", result["assistant_message"])
            self.assertEqual(result["research_metadata"]["batch"]["searches"], 2)
            self.assertEqual(len(result["research_metadata"]["sources"]), 3)
            self.config["mode"] = "local"
            result = self.send(TWO, 2)
            self.assertEqual(result["source"], "sinapse")
            self.assertEqual(self.search.call_count, 2)
            self.assertEqual(self.count(), 2)
            self.model.assert_not_called()
            proposal.assert_not_called()

    def test_semantic_batch_one_qwen_call_and_two_queries(self):
        self.search.side_effect = [evidence(capital()), evidence(database())]
        with patch.object(routes, "propose_public_claim", return_value=PROPOSAL) as proposal:
            result = self.send(COMPLEX)
            proposal.assert_called_once()
            self.assertTrue(proposal.call_args.kwargs["batch"])
            self.assertIn("Brasília", result["assistant_message"])
            self.assertIn("banco de dados", result["assistant_message"])
            self.assertEqual(self.search.call_count, 2)
            self.model.assert_not_called()
            self.assertEqual(self.count(), 2)

    def test_search_cap_dedup_and_partial_success(self):
        self.search.side_effect = [evidence(database()), evidence(research_for())]
        result = self.send(TWO + " " + ANIME)
        self.assertEqual(self.search.call_count, 2)
        self.assertEqual(self.count(), 2)
        self.assertIn("adiada", result["assistant_message"])
        self.search.reset_mock()
        self.search.side_effect = None
        result = self.send("SQLite é um banco de dados. SQLite é um banco de dados.", 2)
        self.search.assert_not_called()
        self.assertEqual(self.count(), 2)
        self.assertEqual(result["assistant_message"].count("banco de dados"), 1)

    def test_conflicting_input_is_not_promoted(self):
        self.search.side_effect = [evidence(anime())]
        result = self.send("SQLite é um banco de dados. SQLite é uma linguagem de programação. " + ANIME)
        self.assertIn("afirmações diferentes", result["assistant_message"])
        self.assertIn("Cyberpunk: Edgerunners", result["assistant_message"])
        self.search.assert_called_once()
        self.assertEqual(self.count(), 1)

    def test_failed_one_does_not_contaminate_other(self):
        self.search.side_effect = [RuntimeError("offline"), evidence(research_for())]
        result = self.send(TWO)
        self.assertIn("não consegui obter confirmação", result["assistant_message"])
        self.assertIn("1932", result["assistant_message"])
        self.assertEqual(self.count(), 1)

    def test_savepoint_rollback_preserves_second_fact(self):
        self.search.side_effect = [evidence(database()), evidence(research_for())]
        with patch.object(kg, "learn", side_effect=sqlite3.IntegrityError("synthetic")):
            result = self.send(TWO)
        self.assertIn("não consegui consolidar", result["assistant_message"])
        self.assertIn("1932", result["assistant_message"])
        self.assertEqual(self.count(), 1)

    def test_quota_stops_remaining_calls(self):
        self.search.return_value = ("", {"status": "quota_exhausted"})
        result = self.send(TWO)
        self.search.assert_called_once()
        self.assertIn("adiada", result["assistant_message"])
        self.assertEqual(self.count(), 0)

    def test_known_private_project_never_sent(self):
        with connect(self.path) as db:
            db.execute("""
                INSERT INTO conversation_memory(conversation_id,memory_key,category,content,origin,status)
                VALUES(1,'project.name','project','Nome do projeto: Atlas.','user','confirmed')
            """)
        self.search.side_effect = [evidence(research_for())]
        result = self.send("Atlas é um banco de dados. A LEGO foi fundada em 1932.")
        self.search.assert_called_once_with("Quando A LEGO foi fundada?", topic="general")
        self.assertIn("contexto privado", result["assistant_message"])
        self.assertEqual(self.count(), 1)

    def test_conflicting_revalidation_isolated_from_other_fact(self):
        self.search.return_value = evidence(database())
        self.send("SQLite é um banco de dados.")
        self.search.reset_mock()
        alternative = metadata("SQLite", "SQLite is a programming language.",
                               "SQLite é uma linguagem de programação.")
        self.search.side_effect = [evidence(alternative), evidence(research_for())]
        result = self.send("SQLite é uma linguagem de programação. A LEGO foi fundada em 1932.", 2)
        self.assertIn("fontes divergentes", result["assistant_message"])
        self.assertIn("1932", result["assistant_message"])
        self.assertEqual(self.count(), 2)
        self.assertEqual(len(result["research_metadata"]["sources"]), 1)
        with connect(self.path) as db:
            row = db.execute("SELECT state FROM sinapse_learned_facts WHERE subject='sqlite'").fetchone()
            self.assertEqual(row[0], "contested")

    def test_local_and_disabled_sinapse_respect_mode(self):
        self.config["mode"] = "local"
        result = self.send(TWO)
        self.assertIn("sem confirmação local", result["assistant_message"])
        self.search.assert_not_called()
        self.model.assert_not_called()
        self.config.update(mode="hybrid", sinapse_enabled="false")
        self.send(TWO, 2)
        self.search.assert_not_called()
        self.model.assert_called_once()
        self.assertEqual(self.count(), 0)

    def test_model_abstention_does_not_discard_deterministic_slot(self):
        self.search.side_effect = [evidence(database())]
        with patch.object(routes, "propose_public_claim", return_value="[]") as proposal:
            result = self.send("SQLite é um banco de dados. Brasília ocupa o posto de capital do Brasil.")
        proposal.assert_called_once()
        self.search.assert_called_once()
        self.assertIn("não puderam ser interpretadas", result["assistant_message"])
        self.assertEqual(self.count(), 1)


class BatchProviderTests(unittest.TestCase):
    def test_one_bounded_completion_shared_budget(self):
        budget = GenerationBudget()
        response = {"choices": [{"finish_reason": "stop", "message": {"content": PROPOSAL}}]}
        with (patch.object(local, "load_local_config", return_value=dict(local._DEFAULTS)),
              patch.object(local, "ensure_local_server"),
              patch.object(local, "_count_prompt_tokens", return_value=300),
              patch.object(local, "_post_server_json", return_value=response) as post,
              use_generation_budget(budget)):
            self.assertEqual(local.propose_public_claim("Extraia", COMPLEX, batch=True), PROPOSAL)
            post.assert_called_once()
            self.assertEqual(post.call_args.args[2]["max_tokens"], 256)
            self.assertEqual(budget.remaining, 2)
