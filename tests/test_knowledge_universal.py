"""Open relation integration: subjects/relations absent from the old catalog."""
import copy
import json
import unittest
from datetime import date, timedelta
from dataclasses import replace
from unittest.mock import patch
from urllib.parse import quote

from offline_routes import OfflineRouteTestCase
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


    def test_official_single_requires_real_configured_domain_and_relevance(self):
        p = universal.Plan("LEGO", "fundação", "historia", "acontecimentos", "question")
        snippet = "A LEGO foi fundada em 1932."
        data = metadata("LEGO", snippet, "")
        data["sources"] = [dict(url="https://www.lego.com/aboutus/history", snippet=snippet,
                              title="LEGO fundação e história", source_role="official_entity_domain",
                              official_page_match=True, shown_to_model=True, citation_id="S01")]
        data["model_source_ids"] = ["S01"]
        data["status"] = "insufficient_sources"
        result = json.dumps([dict(subject="LEGO", property="fundação", value="1932",
                                  evidence={"S01": snippet})])
        self.assertEqual(len(universal.verified_facts(p, result, universal.sources(data, plan=p))), 1)
        data["sources"][0]["url"] = "https://fake-lego.example/history"
        self.assertEqual(universal.verified_facts(p, result, universal.sources(data, plan=p)), ())

    def test_negated_and_ambiguous_quotes_not_promoted(self):
        p = universal.parse_plan(plan(), "Qual o motor gráfico de Half-Life 2?")
        data, output = packet()
        row = json.loads(output)[0]
        for source in data["sources"]:
            old = source["snippet"]
            source["snippet"] = "Não é correto afirmar: " + old
            row["evidence"][source["citation_id"]] = source["snippet"]
        self.assertEqual(universal.verified_facts(p, json.dumps([row]), universal.sources(data)), ())

    def test_stable_facts_have_longer_validity_and_journal_is_required(self):
        from backend.core.database import initialize_database
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "memory.sqlite3"
            initialize_database(path)
            data, response = packet()
            p = replace(universal.parse_plan(plan(), "Qual o motor gráfico de Half-Life 2?"), volatility="stable")
            facts = universal.verified_facts(p, response, universal.sources(data))
            day = date(2026, 1, 1)
            with connect(path) as db:
                universal.persist(db, facts, today=day)
                self.assertTrue(universal.lookup(db, p, today=day + timedelta(days=90)))
                self.assertFalse(universal.lookup(db, p, today=day + timedelta(days=366)))
                prompt = universal.interpretation_prompt(db, "Qual engine do Half-Life 2?")
                self.assertIn("motor grafico", prompt)
                self.assertNotIn("Source", prompt)
                db.execute("DELETE FROM sinapse_learned_events")
                self.assertFalse(universal.lookup(db, p, today=day))


class UniversalRoute(OfflineRouteTestCase):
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
        with patch.object(routes, "propose_universal", return_value=output) as model:
            second = self.send("Você errou.")
        self.assertEqual(model.call_count, 1)
        self.assertIn("Source", second["assistant_message"])
        self.assertEqual(second["research_metadata"]["learning_decision"], "updated")
        self.assertEqual(second["research_metadata"]["correction_of"], first["assistant_message_id"])
        self.search.assert_called_with("Half-Life 2 motor gráfico", topic="knowledge", fresh=True)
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

    def test_legacy_relation_migrates_on_open_verification_and_reuses_without_model(self):
        question = "Qual é a capital de Noveria?"
        first_data = metadata("Noveria", "The capital of Noveria is Arca.",
                              "Arca é a capital de Noveria.")
        self.evidence(first_data)
        first = self.send(question)
        self.assertIn("Arca", first["assistant_message"])
        a = "Noveria tem Luma como sua capital federal."
        b = "Luma abriga o governo de Noveria e é sua capital."
        verified = json.dumps([dict(subject="Noveria", property="capital", value="Luma",
                                    evidence={"S01": a, "S02": b})])
        self.evidence(metadata("Noveria", a, b))
        self.search.reset_mock()
        with patch.object(routes, "propose_universal", return_value=verified) as model:
            corrected = self.send("Você errou.")
        self.assertEqual(model.call_count, 1)
        self.assertEqual(self.search.call_count, 1)
        self.assertIn("Luma", corrected["assistant_message"])
        self.assertEqual(corrected["research_metadata"]["learning_decision"], "updated")
        with connect(self.path) as db:
            self.assertEqual([r[0] for r in db.execute("SELECT relation FROM sinapse_learned_facts")],
                             ["universal:capital"])
            self.assertGreaterEqual(db.execute("SELECT COUNT(*) FROM sinapse_learned_events").fetchone()[0], 2)
        self.config["mode"] = "local"
        self.search.reset_mock()
        with patch.object(routes, "propose_universal") as model:
            retrieved = self.send(question, 2)
        model.assert_not_called()
        self.search.assert_not_called()
        self.assertIn("Luma", retrieved["assistant_message"])
        self.assertNotIn("Arca", retrieved["assistant_message"])
        self.assertEqual(retrieved["source"], "sinapse")
        # An unresolved fresh dispute suspends the old open claim, not
        # unrelated properties or the historical observation journal.
        self.config["mode"] = "hybrid"
        with patch.object(routes, "propose_universal", return_value="[]"):
            disputed = self.send("Você errou.", 2)
        self.assertEqual(disputed["research_metadata"]["learning_decision"], "contested")
        with connect(self.path) as db:
            self.assertEqual(db.execute("SELECT state FROM sinapse_learned_facts").fetchone()[0], "contested")

    def test_profile_question_previously_trapped_in_type_verifier(self):
        q = "O que é Half-Life 2?"
        p = plan(prop="perfil")
        data, answer = packet()
        self.evidence(data)
        with patch.object(routes, "propose_universal", side_effect=[p, answer]):
            result = self.send(q)
        self.assertIn("Source", result["assistant_message"])
        self.assertEqual(result["research_metadata"]["learning_decision"], "learned")
        self.search.reset_mock()
        with patch.object(routes, "propose_universal", return_value=p):
            cached = self.send(q, 2)
        self.assertIn("Source", cached["assistant_message"])
        self.search.assert_not_called()

    def test_contextual_correction_uses_previous_audited_property(self):
        data, output = packet(value="GoldSrc")
        self.evidence(data)
        with patch.object(routes, "propose_universal", side_effect=[plan(), output]):
            first = self.send("Qual o motor gráfico de Half-Life 2?")
        data, output = packet()
        self.evidence(data)
        self.search.reset_mock()
        with patch.object(routes, "propose_universal", return_value=output) as model:
            corrected = self.send("Não, ele utiliza Source.")
        self.assertEqual(model.call_count, 1)
        self.search.assert_called_once_with("Half-Life 2 motor gráfico", topic="knowledge", fresh=True)
        self.assertEqual(corrected["research_metadata"]["correction_of"], first["assistant_message_id"])
        self.assertIn("Source", corrected["assistant_message"])
