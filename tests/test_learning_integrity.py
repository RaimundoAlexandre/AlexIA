"""End-to-end regression of the public fact lifecycle, using temporary SQLite."""
import json
from unittest.mock import patch

from offline_routes import OfflineRouteTestCase
from backend.api import routes
from backend.core.database import connect
from backend.memory import knowledge_universal as u
from test_knowledge_general import metadata
import test_knowledge_intake as fixtures
from test_learning_field import PAGE, PLAN, PROOF, official

P = dict(subject="Talassa", property="mineral dominante", category="ciencias",
         subcategory="quimica", kind="question")
Q = dict(subject="Vesper", property="satélite principal", category="ciencias",
         subcategory="astronomia", kind="question")
FIRST = "Qual é o mineral dominante de Talassa?"
SECOND = "Qual o satélite principal de Vesper?"


def proof(plan, value):
    return dict(subject=plan["subject"], property=plan["property"], value=value,
                evidence={"S01": 2, "S02": 1})


def packet(value):
    return metadata("Talassa", f"Resumo. O mineral dominante de Talassa é {value}.",
                    f"Em Talassa predomina {value} entre todos os minerais.")


class Integrity(OfflineRouteTestCase):
    setUp = fixtures.IntakeRouteTests.setUp
    send = fixtures.IntakeRouteTests.send
    evidence = fixtures.IntakeRouteTests.evidence
    count = fixtures.IntakeRouteTests.count

    def test_sentence_reference_preserves_original_and_rejects_trimming(self):
        plan = u.Plan(**P)
        evidence = u.sources(packet("quartzo"), plan=plan)
        row = proof(P, "quartzo")
        facts = u.verified_facts(plan, json.dumps([row]), evidence)
        self.assertEqual(len(facts), 1)
        self.assertEqual(facts[0].sources[0].text, "O mineral dominante de Talassa é quartzo.")
        for index in (0, -1, True, 3, "2", 1):
            row["evidence"]["S01"] = index
            self.assertFalse(u.verified_facts(plan, json.dumps([row]), evidence))

    def test_negation_cannot_be_cropped_out_of_a_quote(self):
        data = packet("quartzo")
        a = "O mineral dominante de Talassa é quartzo."
        data["sources"][0]["snippet"] = "Não é correto afirmar: " + a
        row = proof(P, "quartzo")
        row["evidence"] = {"S01": a, "S02": data["sources"][1]["snippet"]}
        self.assertFalse(u.verified_facts(u.Plan(**P), json.dumps([row]), u.sources(data)))

    def test_correct_one_fact_delete_chat_then_recover_both_without_qwen(self):
        qdata = metadata("Vesper", "Observação. O satélite principal de Vesper é Lua Azul.",
                         "Lua Azul é o maior satélite natural em órbita de Vesper.")
        self.search.side_effect = [("a", packet("quartzo")), ("b", qdata)]
        plans = [dict(P, span=FIRST), dict(Q, span=SECOND)]
        left, right = proof(P, "quartzo"), proof(Q, "Lua Azul")
        right["evidence"] = {"S03": 2, "S04": 1}
        result = [dict(slot=1, facts=[left]), dict(slot=2, facts=[right])]
        with patch.object(routes, "propose_universal", side_effect=[json.dumps(plans), json.dumps(result)]):
            self.send(FIRST + " " + SECOND)
        self.assertEqual(self.count(), 2)
        self.search.side_effect = None
        self.search.reset_mock()
        self.evidence(packet("calcita"))
        with patch.object(routes, "propose_universal", return_value=json.dumps([proof(P, "calcita")])):
            corrected = self.send("Você está errada sobre Talassa. Confira novamente.")
        self.search.assert_called_once_with("Talassa mineral dominante", topic="knowledge", fresh=True)
        self.assertIn("calcita", corrected["assistant_message"])
        self.assertEqual(self.count("sinapse_learned_events"), 3)
        routes.delete_conversation(1)
        self.search.reset_mock()
        self.config["mode"] = "local"
        with patch.object(routes, "propose_universal", side_effect=AssertionError("unexpected inference")):
            result = self.send(SECOND + " " + FIRST, 2)
            self.assertEqual(result["source"], "sinapse")
            self.assertIn("Lua Azul", result["assistant_message"])
            self.assertIn("calcita", result["assistant_message"])
            self.assertNotIn("quartzo", result["assistant_message"])
            self.assertIn("calcita", self.send(FIRST, 3)["assistant_message"])
        self.search.assert_not_called()
        self.model.assert_not_called()
        with connect(self.path) as db:
            self.assertIsNone(u.exact_questions(db, FIRST + " Qual a cor de Talassa?"))

    def test_exact_page_resolves_one_previously_unverified_batch_item(self):
        self.search.return_value = ("", {"status": "no_results", "sources": []})
        one = "Quem criou Python?"
        with patch.object(routes, "propose_universal", return_value=json.dumps(
                [dict(PLAN, span=one), dict(Q, span=SECOND)])):
            self.send(one + " " + SECOND)
        self.search.reset_mock()
        self.evidence(official())
        with patch.object(routes, "propose_universal", return_value=json.dumps([PROOF])):
            self.send("Verifique esta fonte oficial: " + PAGE)
        self.search.assert_called_once_with("Python criador", topic="knowledge", fresh=True, requested_page=PAGE)
        self.assertEqual(self.count(), 1)

    def test_singleton_list_correction_needs_no_clarification(self):
        self.evidence(packet("quartzo"))
        with patch.object(routes, "propose_universal", side_effect=[
                json.dumps([P]), json.dumps([proof(P, "quartzo")])]):
            initial = self.send(FIRST)
        self.assertIn("quartzo", initial["assistant_message"])
        self.search.reset_mock()
        self.evidence(packet("calcita"))
        with patch.object(routes, "propose_universal", return_value=json.dumps([proof(P, "calcita")])):
            reviewed = self.send("Você errou.")
        self.search.assert_called_once_with("Talassa mineral dominante", topic="knowledge", fresh=True)
        self.assertEqual(reviewed["research_metadata"]["learning_decision"], "updated")
        self.assertEqual(self.count(), 1)
        self.assertEqual(self.count("sinapse_learned_events"), 2)
