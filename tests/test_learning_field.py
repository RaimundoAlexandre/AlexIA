"""Offline reproductions of the P04 field failures. SQLite and routing are real."""
import json
from unittest.mock import patch

from offline_routes import OfflineRouteTestCase
from backend.api import routes
from backend.memory import knowledge_universal as u
from backend.research import providers
from test_knowledge_general import metadata
import test_knowledge_intake as fixtures
from test_p04_manual_report import city_evidence, URL

PAGE = "https://docs.python.org/3/faq/general.html"
QUOTE = "Python was created by Guido van Rossum."
TEXT = "A capital da Austrália é Sydney e a do Japão é Tóquio."
PLAN = dict(subject="Python", property="criador", kind="question", category="tecnologia",
            subcategory="software", volatility="stable")
PROOF = dict(subject="Python", property="criador", value="Guido van Rossum", evidence={"S01": QUOTE})


def official():
    selected, _ = providers._select_research_sources(
        (dict(url=PAGE, title="General Python FAQ", snippet="Navigation. " * 44 + QUOTE),),
        "Python criador")
    return dict(status="insufficient_sources", provider="Tavily Search", cache_status="api",
                model_source_ids=["S01"], sources=[dict(selected[0], citation_id="S01",
                citation_number=1, shown_to_model=True)])


class Field(OfflineRouteTestCase):
    setUp = fixtures.IntakeRouteTests.setUp
    send = fixtures.IntakeRouteTests.send
    evidence = fixtures.IntakeRouteTests.evidence
    count = fixtures.IntakeRouteTests.count

    def test_official_page_recheck_and_local(self):
        self.search.return_value = ("", {"status": "no_results", "sources": []})
        with patch.object(routes, "propose_universal", return_value=json.dumps(PLAN)):
            self.send("Quem foi o criador de Python?")
        self.search.reset_mock()
        self.evidence(official())
        with patch.object(routes, "propose_universal", return_value=json.dumps([PROOF])):
            result = self.send("Verifique essa fonte oficial: " + PAGE)
        self.search.assert_called_once_with("Python criador", topic="knowledge", fresh=True, requested_page=PAGE)
        self.assertIn("Guido", result["assistant_message"])
        self.assertEqual(self.count(), 1)
        self.config["mode"] = "local"
        self.search.reset_mock()
        result = self.send("Quem criou a linguagem Python?", 2)
        self.assertIn("Guido", result["assistant_message"])
        self.search.assert_not_called()

    def test_reject_fake_wrong_and_private(self):
        for page in (PAGE + "?key=123", PAGE.replace("org", "org.example"),
                     "https://www.lego.com/history", "https://user@docs.python.org/faq"):
            self.assertFalse(providers.registered_page(page, "Python"))

    def test_recover_ellipsis_and_research_only_disputed_item(self):
        self.search.return_value = ("", {"status": "no_results", "sources": []})
        with patch.object(routes, "propose_universal", return_value="[{},{}]"):
            first = self.send(TEXT)
        self.assertEqual(self.search.call_count, 2)
        self.assertEqual(first["research_metadata"]["universal_batch"]["items"][0]["reason"], "no_sources")
        self.search.reset_mock()
        a = "A capital da Austrália é Camberra."
        b = "Camberra é a capital da Austrália."
        self.evidence(metadata("Australia", a, b))
        proof = dict(subject="Austrália", property="capital", value="Camberra", evidence={"S01":a, "S02":b})
        with patch.object(routes, "propose_universal", return_value=json.dumps([proof])):
            result = self.send("Você errou sobre a capital da Austrália. Verifique novamente.")
        self.search.assert_called_once_with("Austrália capital", topic="knowledge", fresh=True)
        self.assertIn("Camberra", result["assistant_message"])
        self.assertEqual(self.count(), 1)

    def test_official_municipal_reuse(self):
        context, data = city_evidence()
        data["cache_status"] = "api"
        data["sources"][0]["source_role"] = "institutional_primary"
        self.search.return_value = context, data
        self.send("conhece a cidade de Fortaleza ce?")
        self.assertEqual(self.count(), 1)
        self.search.reset_mock()
        self.send("Essa fonte é uma fonte oficial, pode verificar essa fonte?")
        self.search.assert_called_once_with("Me fale sobre a cidade de fortaleza, CE",
                                            topic="general", requested_page=URL, fresh=True)

    def test_missing_spans_and_mixed_outcome(self):
        p = dict(PLAN, kind="statement", claimed_value="Guido van Rossum")
        q = dict(p, subject="Linux", claimed_value="Linus Torvalds")
        text = "Python foi criado por Guido van Rossum e Linux por Linus Torvalds."
        parsed = u.parse_interpretation(json.dumps([p, q]), text)
        self.assertTrue(all(parsed.plans))
        self.assertIsNone(u.parse_interpretation(json.dumps([dict(p, claimed_value="Linus Torvalds"), q]), text).plans[0])
        self.search.side_effect = [("ok", official()), ("", {"status": "no_results"})]
        with patch.object(routes, "propose_universal", side_effect=[json.dumps([p,q]),
                json.dumps([dict(slot=1, facts=[PROOF])])]):
            result = self.send(text)
        self.assertEqual(self.count(), 1)
        self.assertEqual([i["status"] for i in result["research_metadata"]["universal_batch"]["items"]],
                         ["verified", "not_supported"])

    def test_expanded_span_and_catalog_labels(self):
        text = "Python foi criado por Ada Lovelace e Linux por Linus Torvalds."
        p = dict(PLAN, subject="Python", kind="statement", claimed_value="Ada Lovelace",
                 category="Tecnologia", subcategory="Software", scope="",
                 span="Python foi criado por Ada Lovelace")
        q = dict(p, subject="Linux", claimed_value="Linus Torvalds",
                 span="Linux foi criado por Linus Torvalds.")
        a = u.parse_interpretation(json.dumps([p, q]), text)
        self.assertTrue(all(a.plans))
        self.assertEqual(a.plans[1].subcategory, "software")
        invalid = u.parse_interpretation(json.dumps([p, dict(q, claimed_value="Ada Lovelace")]), text)
        self.assertIsNone(invalid.plans[1])
        self.assertEqual(invalid.reasons[1], "unbound_clause")
        self.search.side_effect = [("ok", official()), ("ok", metadata("Linux",
            "Linux was created by Linus Torvalds.", "Linux foi criado por Linus Torvalds."))]
        proof = dict(subject="Linux", property="criador", value="Linus Torvalds",
                     evidence={"S02":"Linux was created by Linus Torvalds.", "S03":"Linux foi criado por Linus Torvalds."})
        with patch.object(routes, "propose_universal", side_effect=[json.dumps([p,q]),
                json.dumps([dict(slot=1, facts=[PROOF]), dict(slot=2, facts=[proof])])]):
            self.send(text)
        self.assertEqual(self.search.call_count, 2)
        self.assertEqual(self.count(), 2)

    def test_named_correction_retries_unresolved_batch(self):
        text = "Python foi criado por Ada Lovelace e Linux por Linus Torvalds."
        with patch.object(routes, "propose_universal", return_value="[{},{}]"):
            result = self.send(text)
        self.assertEqual(result["research_metadata"]["universal_batch"]["items"][0]["reason"], "missing_plan_fields")
        self.search.assert_not_called()
        self.evidence(official())
        with patch.object(routes, "propose_universal", side_effect=[json.dumps(dict(PLAN,
                kind="statement", claimed_value="Ada Lovelace")), json.dumps([PROOF])]):
            result = self.send("Você errou sobre Python. Verifique novamente.")
        self.search.assert_called_once_with("Python criador", topic="knowledge", fresh=True)
        self.assertIn("Guido", result["assistant_message"])
        self.assertEqual(self.count(), 1)

    def test_ellipsis_is_general_not_software_specific(self):
        text = "Netuno foi descoberto em 1846 e Urano em 1781."
        p = dict(subject="Netuno", property="ano de descoberta", category="ciencias",
                 subcategory="astronomia", kind="statement", claimed_value="1846",
                 span="Netuno foi descoberto em 1846")
        q = dict(p, subject="Urano", claimed_value="1781", span="Urano foi descoberto em 1781.")
        self.assertTrue(all(u.parse_interpretation(json.dumps([p,q]), text).plans))
        self.assertEqual(u.correction_clause(text, "Você errou sobre Urano"), "Urano foi descoberto em 1781")
        self.assertIsNone(u.correction_clause(text, "Você errou"))

    def test_inline_official_page_exact_only(self):
        self.evidence(official())
        with patch.object(routes, "propose_universal", return_value=json.dumps([PROOF])) as model:
            result = self.send("Quem criou Python? Verifique a fonte oficial: " + PAGE)
        model.assert_called_once()
        self.assertEqual(model.call_args.args[0], u.VERIFY_PROMPT)
        self.search.assert_called_once_with("Python criador", topic="knowledge", fresh=True, requested_page=PAGE)
        self.assertEqual(self.count(), 1)
        self.assertIn("Guido", result["assistant_message"])
        self.search.reset_mock()
        self.evidence(official())
        with patch.object(routes, "propose_universal", return_value=json.dumps([PROOF])):
            self.send("Você está errada, verifique novamente.")
        self.search.assert_called_once_with("Python criador", topic="knowledge", fresh=True)

    def test_different_page_does_not_count(self):
        self.evidence(official())
        with patch.object(routes, "propose_universal", return_value=json.dumps([PROOF])):
            self.send("Quem criou Python? Verifique a fonte oficial: " + PAGE + "x")
        self.assertEqual(self.count(), 0)
        self.assertEqual(self.search.call_count, 1)

    def test_literal_batch_reopens_database_without_model_or_network(self):
        first = metadata("Python", "The programming language Python was created by Guido van Rossum.",
                         "A linguagem Python foi criada por Guido van Rossum.")
        second = metadata("Linux", "The kernel Linux was created by Linus Torvalds.",
                          "O kernel Linux foi criado por Linus Torvalds.")
        self.search.side_effect = [("context", first), ("context", second)]
        with patch.object(routes, "propose_universal", side_effect=AssertionError("Unexpected inference")):
            self.send("A linguagem Python foi criada por Guido van Rossum e o Linux por Linus Torvalds.")
            self.assertEqual(self.count(), 2)
            self.assertEqual(self.count("sinapse_learned_events"), 2)
            routes.delete_conversation(1)
            self.config["mode"] = "local"
            self.search.reset_mock()
            reply = self.send("Quem criou Python e Linux?", 2)
            self.search.assert_not_called()
            self.model.assert_not_called()
            self.assertEqual(reply["source"], "sinapse")
            self.assertIn("Guido van Rossum", reply["assistant_message"])
            self.assertIn("Linus Torvalds", reply["assistant_message"])
            self.assertEqual(reply["research_metadata"]["universal_batch"]["searches"], 0)
