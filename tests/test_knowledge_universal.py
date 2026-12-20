"""Open relation integration: subjects/relations absent from the old catalog."""
import copy
import json
import unittest
from unittest.mock import patch
from urllib.parse import quote

from backend.api import routes
from backend.core.database import connect
from backend.memory import knowledge_universal as universal
import test_knowledge_intake as fixtures
from test_knowledge_general import metadata


def plan(subject="Half-Life 2", prop="motor gráfico", kind="question",
         category="entretenimento", subcategory="jogos_eletronicos"):
    return json.dumps(dict(subject=subject, property=prop, category=category,
                           subcategory=subcategory, kind=kind))


def packet(subject="Half-Life 2", prop="motor gráfico", value="Source"):
    a = f"O motor gráfico de {subject} é {value}."
    b = f"{subject} utiliza {value} como motor gráfico."
    data = metadata(subject, a, b)
    result = json.dumps([dict(subject=subject, property=prop, value=value,
                              evidence={"S01": a, "S02": b})])
    return data, result


class UniversalProtocol(unittest.TestCase):
    def test_accepts_arbitrary_relation_without_new_taxonomy(self):
        p = universal.parse_plan(plan(), "Qual o motor gráfico de Half-Life 2?")
        data, output = packet()
        facts = universal.verified_facts(p, output, universal.sources(data))
        self.assertEqual([fact.value for fact in facts], ["Source"])

    def test_same_protocol_for_new_domains(self):
        examples = [
            ("Encelado", "planeta orbitado", "Saturno", "ciencias", "astronomia",
             "Encelado orbita Saturno.", "Saturno é o planeta orbitado por Encelado."),
            ("Soneto", "número de versos", "14 versos", "educacao", "literatura",
             "Um soneto tradicional tem 14 versos.", "A estrutura do soneto contém 14 versos."),
            ("Cerâmica", "material", "argila", "artes_cultura", "tradicoes",
             "A cerâmica tradicional usa argila.", "Argila é matéria-prima usada na cerâmica."),
        ]
        for subject, prop, value, category, subcategory, a, b in examples:
            with self.subTest(subject=subject):
                p = universal.parse_plan(plan(subject, prop, category=category,
                                              subcategory=subcategory), "Fale de " + subject + "?")
                data = metadata(quote(subject), a, b)
                result = json.dumps([dict(subject=subject, property=prop, value=value,
                                           evidence={"S01": a, "S02": b})])
                self.assertEqual([f.value for f in universal.verified_facts(
                    p, result, universal.sources(data))], [value])

    def test_no_fabricated_quotes_or_unrelated_values(self):
        p = universal.parse_plan(plan(), "Qual o motor gráfico de Half-Life 2?")
        data, output = packet()
        evidence = universal.sources(data)
        for replacement in ("GoldSrc", "Source 2"):
            modified = json.loads(output)
            modified[0]["value"] = replacement
            self.assertEqual(universal.verified_facts(p, json.dumps(modified), evidence), ())
        bad = json.loads(output)
        bad[0]["evidence"]["S01"] += " inventado"
        self.assertEqual(universal.verified_facts(p, json.dumps(bad), evidence), ())

    def test_copy_same_publisher_and_private(self):
        p = universal.parse_plan(plan(), "Qual o motor gráfico de Half-Life 2?")
        data, output = packet()
        copied = copy.deepcopy(data)
        copied["sources"][1]["url"] = "https://en.wikipedia.org/wiki/Half-Life_2"
        # Both Wikipedia variants are one publisher.
        copied["sources"][0]["url"] = "https://pt.wikipedia.org/wiki/Half-Life_2"
        self.assertEqual(universal.verified_facts(p, output, universal.sources(copied)), ())
        self.assertIsNone(universal.parse_plan(plan(), "Meu projeto Half-Life 2"))
        self.assertIsNone(universal.parse_plan(plan(category="inventada"), "Motor gráfico de Half-Life 2"))


class UniversalRoute(unittest.TestCase):
    setUp = fixtures.IntakeRouteTests.setUp
    send = fixtures.IntakeRouteTests.send
    evidence = fixtures.IntakeRouteTests.evidence
    count = fixtures.IntakeRouteTests.count

    def test_new_relation_correction_and_cross_chat_recovery(self):
        question = "Qual o motor gráfico de Half-Life 2?"
        data, output = packet(value="GoldSrc")
        self.evidence(data)
        with patch.object(routes, "propose_universal", side_effect=[plan(), output]):
            first = self.send(question)
        self.assertIn("GoldSrc", first["assistant_message"])
        self.assertEqual(first["research_metadata"]["learning_decision"], "learned")
        data, output = packet()
        self.evidence(data)
        with patch.object(routes, "propose_universal", side_effect=[plan(), output]):
            second = self.send("Você errou.")
        self.assertIn("Source", second["assistant_message"])
        self.assertEqual(second["research_metadata"]["learning_decision"], "updated")
        self.assertEqual(second["research_metadata"]["correction_of"], first["assistant_message_id"])
        self.search.assert_called_with("Half-Life 2 motor gráfico", topic="general", fresh=True)
        routes.delete_conversation(1)
        self.search.reset_mock()
        self.config["mode"] = "local"
        with patch.object(routes, "propose_universal", return_value=plan()):
            third = self.send(question, 2)
        self.assertEqual(third["source"], "sinapse")
        self.assertIn("Source", third["assistant_message"])
        self.assertNotIn("GoldSrc", third["assistant_message"])
        self.search.assert_not_called()
        with connect(self.path) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM sinapse_learned_events").fetchone()[0], 2)

    def test_statement_never_accepts_user_value_without_evidence(self):
        data, output = packet()
        self.evidence(data)
        with patch.object(routes, "propose_universal", side_effect=[plan(kind="statement"), "[]"]):
            result = self.send("Half-Life 2 utiliza GoldSrc como motor gráfico.")
        self.assertIn("Não consegui confirmar", result["assistant_message"])
        self.assertEqual(self.count(), 0)
