"""Open relations across unrelated domains in a single turn; simulated Qwen/web."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock

from offline_routes import OfflineRouteTestCase
from backend.api import routes
from backend.core.database import initialize_database, connect
from backend.memory import knowledge_universal as universal, knowledge_open_batch as batch
import test_knowledge_intake as fixtures
from test_knowledge_general import metadata


A = "Half-Life 2 utiliza Source como motor gráfico."
B = "Encelado orbita Saturno."
C = "Um soneto tem 14 versos."
TEXT = A + " " + B


def plan(subject, prop, category, subcategory, value, span):
    return dict(subject=subject, property=prop, category=category, subcategory=subcategory,
                kind="statement", claimed_value=value, span=span, volatility="stable")


PA = plan("Half-Life 2", "motor gráfico", "entretenimento", "jogos_eletronicos", "Source", A)
PB = plan("Encelado", "planeta orbitado", "ciencias", "astronomia", "Saturno", B)
PC = plan("soneto", "número de versos", "educacao", "literatura", "14 versos", C)
QA = ("O motor gráfico de Half-Life 2 é Source.", A)
QB = (B, "Saturno é o planeta orbitado por Encelado.")
QC = (C, "A estrutura de um soneto contém 14 versos.")


def packet(subject, quotes):
    return ("referências", metadata(subject, *quotes))


def verified(slot, p, quotes, ids):
    return dict(slot=slot, facts=[dict(subject=p["subject"], property=p["property"],
                                     value=p["claimed_value"], evidence=dict(zip(ids, quotes)))])


def response(*items):
    return json.dumps(list(items), ensure_ascii=False)


class OpenBatchProtocol(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "test.sqlite3"
        initialize_database(self.path)

    def prepare(self, plans, text=TEXT, web=True):
        with connect(self.path) as db:
            return batch.prepare(db, 1, universal.parse_interpretation(response(*plans), text), allow_web=web)

    def test_contested_property_is_removed_from_cached_profile(self):
        result = self.prepare([PA, PB])
        batch.research(result, Mock(side_effect=[packet("Half-Life_2", QA), packet("Encelado", QB)]))
        batch.verify(result, response(verified(1, PA, QA, ["S01", "S02"])))
        original = result.items[0]
        with connect(self.path) as db:
            batch.persist(db, result)
            profile = batch.Item(1, original.plan, "local", cached=original.facts)
            retry = batch.Item(2, original.plan, "not_supported", searched=True)
            batch.persist(db, batch.Batch([profile, retry], recheck=True))
            self.assertEqual(retry.status, "contested")
            self.assertEqual(profile.cached, ())
            self.assertEqual(profile.status, "contested")

    def test_mixed_span_binding_duplicate_and_overflow(self):
        swapped = dict(PB, span=A)
        interpreted = universal.parse_interpretation(response(PA, swapped), TEXT)
        self.assertIsNotNone(interpreted.plans[0])
        self.assertIsNone(interpreted.plans[1])
        self.assertTrue(interpreted.multiple)
        self.assertTrue(universal.parse_interpretation(
            json.dumps({"items": [PA, PB, PC], "has_more": True}), TEXT + " " + C).has_more)
        result = self.prepare([PA, PA, PB])
        self.assertEqual(len(result.items), 2)
        ambiguous = dict(PA, claimed_value="GoldSrc", span="Half-Life 2 utiliza GoldSrc como motor gráfico.")
        result = self.prepare([PA, ambiguous], A + " " + ambiguous["span"])
        self.assertEqual(result.items[0].status, "ambiguous")
        search = Mock()
        batch.research(result, search)
        search.assert_not_called()

    def test_no_cross_item_evidence_and_partial_success_persists(self):
        result = self.prepare([PA, PB])
        search = Mock(side_effect=[packet("Half-Life_2", QA), packet("Encelado", QB)])
        batch.research(result, search)
        payload = json.loads(batch.verification_input(result))
        self.assertEqual(payload["items"][0]["source_ids"], ["S01", "S02"])
        self.assertEqual(payload["items"][1]["source_ids"], ["S03", "S04"])
        bad = verified(2, PB, QB, ["S01", "S02"])
        batch.verify(result, response(verified(1, PA, QA, ["S01", "S02"]), bad))
        self.assertEqual([i.status for i in result.items], ["verified", "not_supported"])
        with connect(self.path) as db:
            batch.persist(db, result)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM sinapse_learned_facts").fetchone()[0], 1)
        audit = result.audit_metadata()
        self.assertEqual(audit["model_source_ids"], ["S01", "S02"])
        self.assertNotIn("Saturno", json.dumps(audit))

    def test_three_unknowns_are_bounded_and_not_silently_discarded(self):
        result = self.prepare([PA, PB, PC], TEXT + " " + C)
        search = Mock(side_effect=[packet("Half-Life_2", QA), packet("Encelado", QB)])
        batch.research(result, search)
        self.assertEqual(search.call_count, 2)
        batch.verify(result, response(verified(1, PA, QA, ["S01", "S02"]),
                                      verified(2, PB, QB, ["S03", "S04"])))
        self.assertEqual([i.status for i in result.items], ["verified", "verified", "limit"])
        self.assertIn("soneto", result.render())
        self.assertIn("limite", result.render())

    def test_shared_subject_pools_one_search(self):
        other = "Half-Life 2 foi lançado em 2004."
        pd = plan("Half-Life 2", "ano de lançamento", "entretenimento", "jogos_eletronicos", "2004", other)
        result = self.prepare([PA, pd], A + " " + other)
        search = Mock(return_value=packet("Half-Life_2", (QA[0] + " " + other,
                                                       QA[1] + " Half-Life 2 saiu em 2004.")))
        batch.research(result, search)
        search.assert_called_once_with("Half-Life 2 motor gráfico ano de lançamento", topic="knowledge")
        self.assertEqual([s.id for s in result.items[0].evidence], [s.id for s in result.items[1].evidence])

    def test_known_item_does_not_consume_search_budget(self):
        first = self.prepare([PA], A)
        search = Mock(return_value=packet("Half-Life_2", QA))
        batch.research(first, search)
        batch.verify(first, response(verified(1, PA, QA, ["S01", "S02"])))
        with connect(self.path) as db:
            batch.persist(db, first)
        result = self.prepare([PA, PB, PC], TEXT + " " + C)
        self.assertEqual([i.status for i in result.items], ["local", "pending", "pending"])
        search = Mock(side_effect=[packet("Encelado", QB), packet("soneto", QC)])
        batch.research(result, search)
        self.assertEqual(search.call_count, 2)
        batch.verify(result, response(verified(2, PB, QB, ["S01", "S02"]),
                                      verified(3, PC, QC, ["S03", "S04"])))
        with connect(self.path) as db:
            batch.persist(db, result)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM sinapse_learned_facts").fetchone()[0], 3)

    def test_private_project_and_quota_do_not_leak_or_retry(self):
        private_text = "Atlas utiliza SQLite como banco de dados."
        private_plan = plan("Atlas", "banco de dados", "tecnologia", "software", "SQLite", private_text)
        with connect(self.path) as db:
            db.execute("INSERT INTO conversations(id,title) VALUES(1,'Teste')")
            db.execute("INSERT INTO conversation_memory(conversation_id,memory_key,category,content,origin,status) "
                       "VALUES(1,'project.name','project','Nome do projeto: Atlas.','user','confirmed')")
        result = self.prepare([private_plan, PA, PB], private_text + " " + TEXT)
        search = Mock(return_value=("", {"status": "quota_exhausted"}))
        batch.research(result, search)
        self.assertEqual(search.call_count, 1)
        self.assertNotIn("Atlas", str(search.call_args))
        self.assertNotIn("Atlas", json.dumps(result.audit_metadata()))
        self.assertEqual([i.status for i in result.items], ["private", "unavailable", "unavailable"])

    def test_model_returning_one_plan_for_two_questions_does_not_hide_missing_item(self):
        text = "Qual é o motor gráfico de Half-Life 2? Qual planeta Encelado orbita?"
        single = dict(PA, kind="question", claimed_value=None)
        single.pop("span")
        parsed = universal.parse_interpretation(json.dumps(single), text)
        self.assertTrue(parsed.multiple)
        self.assertTrue(parsed.has_more)
        self.assertEqual(len(parsed.plans), 1)

    def test_private_mixed_message_never_prepared(self):
        result = universal.parse_interpretation(response(PA, PB), TEXT + " Meu CPF é 123.456.789-00.")
        self.assertFalse(result.plans)


class OpenBatchRoute(OfflineRouteTestCase):
    setUp = fixtures.IntakeRouteTests.setUp
    send = fixtures.IntakeRouteTests.send
    count = fixtures.IntakeRouteTests.count

    def test_two_unrelated_domains_two_calls_qwen_and_offline_reuse(self):
        self.search.side_effect = [packet("Half-Life_2", QA), packet("Encelado", QB)]
        interpretation = response(PA, PB)
        outcome = response(verified(1, PA, QA, ["S01", "S02"]), verified(2, PB, QB, ["S03", "S04"]))
        with patch.object(routes, "propose_universal", side_effect=[interpretation, outcome]) as model:
            first = self.send(TEXT)
        self.assertEqual(model.call_count, 2)
        self.assertEqual(self.search.call_count, 2)
        self.assertIn("Source", first["assistant_message"])
        self.assertIn("Saturno", first["assistant_message"])
        self.assertIn("[1]", first["assistant_message"])
        self.assertIn("[4]", first["assistant_message"])
        self.assertNotIn("[[SRC", first["assistant_message"])
        self.assertEqual(self.count(), 2)
        self.assertEqual(first["research_metadata"]["universal_batch"]["searches"], 2)
        self.assertEqual([r["learning_decision"] for r in first["research_metadata"]["universal_batch"]["items"]],
                         ["learned", "learned"])
        routes.delete_conversation(1)
        self.config["mode"] = "local"
        self.search.reset_mock()
        with patch.object(routes, "propose_universal", return_value=interpretation) as model:
            second = self.send(TEXT, 2)
        self.assertEqual(model.call_count, 1)
        self.search.assert_not_called()
        self.assertEqual(second["source"], "sinapse")
        self.assertIn("Saturno", second["assistant_message"])
        self.assertIn("Source", second["assistant_message"])

    def test_batch_dispute_requires_subject_and_rechecks_only_selected_property(self):
        self.search.side_effect = [packet("Half-Life_2", QA), packet("Encelado", QB)]
        with patch.object(routes, "propose_universal", side_effect=[response(PA, PB),
                response(verified(1, PA, QA, ["S01", "S02"]), verified(2, PB, QB, ["S03", "S04"]))]):
            initial = self.send(TEXT)
        self.search.reset_mock()
        with patch.object(routes, "propose_universal") as model:
            vague = self.send("Você errou.")
        self.search.assert_not_called()
        model.assert_not_called()
        self.assertIn("Qual conhecimento", vague["assistant_message"])
        # Natural answer to the clarifying question, with no repeated research
        # or need to repeat the original facts.
        self.search.side_effect = None
        self.search.reset_mock()
        self.search.return_value = packet("Encelado", QB)
        verified_single = json.dumps(verified(1, PB, QB, ["S01", "S02"])["facts"])
        with patch.object(routes, "propose_universal", return_value=verified_single) as model:
            corrected = self.send("Encelado")
        self.search.assert_called_once_with("Encelado planeta orbitado", topic="knowledge", fresh=True)
        self.assertEqual(model.call_count, 1)
        self.assertIn("Saturno", corrected["assistant_message"])
        self.assertNotIn("Half-Life", corrected["assistant_message"])
        self.assertEqual(self.count(), 2)
        self.assertIn("universal_batch", initial["research_metadata"])

    def test_mixed_programming_and_astronomy_message_reaches_open_batch(self):
        first = "A linguagem Python foi criada por Guido van Rossum"
        second = "Encelado orbita Saturno."
        pp = plan("Python", "criador", "tecnologia", "software", "Guido van Rossum", first)
        quotes = ("Python foi criada por Guido van Rossum.", "Guido van Rossum é o criador de Python.")
        self.search.side_effect = [packet("Python", quotes), packet("Encelado", QB)]
        with patch.object(routes, "propose_universal", side_effect=[response(pp, PB),
                response(verified(1, pp, quotes, ["S01", "S02"]), verified(2, PB, QB, ["S03", "S04"]))]):
            result = self.send(first + " e " + second)
        self.assertIn("Guido van Rossum", result["assistant_message"])
        self.assertIn("Saturno", result["assistant_message"])
        self.assertEqual(self.count(), 2)

    def test_multiline_questions_are_not_reduced_to_one_topic(self):
        first = "Qual é o motor gráfico de Half-Life 2?"
        second = "Qual planeta Encelado orbita?"
        pa = dict(PA, span=first, kind="question", claimed_value=None)
        pb = dict(PB, span=second, kind="question", claimed_value=None)
        self.search.side_effect = [packet("Half-Life_2", QA), packet("Encelado", QB)]
        with patch.object(routes, "propose_universal", side_effect=[response(pa, pb),
                response(verified(1, PA, QA, ["S01", "S02"]), verified(2, PB, QB, ["S03", "S04"]))]):
            result = self.send(first + "\n" + second)
        self.assertIn("Source", result["assistant_message"])
        self.assertIn("Saturno", result["assistant_message"])
        self.assertEqual(self.count(), 2)
