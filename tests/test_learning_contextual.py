"""Regressions from spontaneous dialogue; real routes and SQLite."""
import json
from unittest.mock import patch

from offline_routes import OfflineRouteTestCase
from backend.api import routes
from backend.core.database import connect
from backend.memory import knowledge_universal as u
from backend.research import providers
from test_knowledge_general import metadata
import test_knowledge_intake as fixtures

NO = ("", {"status": "no_results", "sources": []})


class ContextualLearning(OfflineRouteTestCase):
    setUp = fixtures.IntakeRouteTests.setUp
    send = fixtures.IntakeRouteTests.send
    evidence = fixtures.IntakeRouteTests.evidence
    count = fixtures.IntakeRouteTests.count

    def test_location_clarification_researches_public_place_only(self):
        self.search.return_value = NO
        self.send("eu gostaria de fazer um passeio na minha cidade, talvez uma praia")
        self.search.reset_mock()
        result = self.send("soud e aracati e não me importo se for ou não tranquilo")
        self.search.assert_called_once()
        self.assertEqual(self.search.call_args.args[0], "Praias da cidade de Aracati, CE")
        self.assertNotIn("Resposta simulada", result["assistant_message"])
        self.assertEqual(self.count(), 0)

    def test_correction_is_fresh_and_no_fake_generation(self):
        self.search.return_value = NO
        self.send("então queria saber se vc conhece alguma praia de Aracati ce")
        self.search.reset_mock()
        result = self.send("essa informação esta incorreta, verifique em uma fonte oficial")
        self.search.assert_called_once()
        self.assertEqual(self.search.call_args.args[0], "Praias da cidade de Aracati, CE")
        self.assertTrue(self.search.call_args.kwargs["fresh"])
        self.assertNotIn("Resposta simulada", result["assistant_message"])
        self.search.reset_mock()
        self.send("continua errado")
        self.search.assert_called_once()
        self.assertEqual(self.search.call_args.args[0], "Praias da cidade de Aracati, CE")

    def test_short_name_is_disambiguated_and_persisted_with_scope(self):
        self.search.return_value = NO
        with patch.object(routes, "propose_universal", return_value=None):
            self.send("Você conhece o anime Vesper?")
        p = dict(subject="Lina", scope="Vesper", property="papel", category="entretenimento",
                 subcategory="animes_mangas", kind="question")
        self.evidence(metadata("Lina", "Lina é piloto no anime Vesper.",
                              "No anime Vesper, Lina trabalha como piloto de uma nave."))
        proof = dict(subject="Lina", property="papel", value="piloto", evidence={"S01": 1, "S02": 1})
        self.search.reset_mock()
        with patch.object(routes, "propose_universal", side_effect=[json.dumps(p), json.dumps([proof])]) as propose:
            result = self.send("vc conhece a Lina?")
        self.assertIn("Vesper", propose.call_args_list[0].args[1])
        self.search.assert_called_once_with("Lina Vesper papel", topic="knowledge")
        self.assertIn("piloto", result["assistant_message"])
        with connect(self.path) as db:
            self.assertEqual(db.execute("SELECT subject FROM sinapse_learned_facts").fetchone()[0], "lina | vesper")
            self.assertFalse(u.lookup(db, u.Plan("Lina", "papel", "entretenimento", "animes_mangas", "question")))
            self.assertTrue(u.lookup(db, u.Plan(**p)))
        self.search.reset_mock()
        self.model.reset_mock()
        self.config["mode"] = "local"
        with patch.object(routes, "propose_universal") as model:
            result = self.send("Qual o papel de Lina (Vesper)?", 2)
        self.assertIn("piloto", result["assistant_message"])
        self.search.assert_not_called()
        self.model.assert_not_called()
        model.assert_not_called()

    def test_scope_proof_rejects_unrelated_homonym(self):
        p = u.Plan("Lina", "papel", "entretenimento", "animes_mangas", "question", scope="Vesper")
        data = metadata("Lina", "Lina é piloto no anime Atlas.",
                        "No anime Atlas, Lina trabalha como piloto de uma nave.")
        proof = dict(subject="Lina", property="papel", value="piloto", evidence={"S01":1,"S02":1})
        self.assertFalse(u.verified_facts(p, json.dumps([proof]), u.sources(data, plan=p)))

    def test_two_explicit_pages_use_independent_publishers_and_no_fake_check(self):
        p = dict(subject="Aracati", property="praia", category="geografia",
                 subcategory="cidades", kind="question")
        # Use a named public relation that does not use the legacy city summary.
        self.search.return_value = NO
        with patch.object(routes, "propose_universal", return_value=json.dumps(p)):
            self.send("Qual a praia mais conhecida de Aracati?")
        official = "https://aracati.ce.gov.br/pontosturisticos.php"
        wiki = "https://pt.wikipedia.org/wiki/Aracati"
        a, b = "Aracati abriga a praia de Canoa Quebrada.", "A praia de Canoa Quebrada fica no município de Aracati."
        data = metadata("Aracati", a, b)
        data["sources"][0].update(url=official, source_role="official_entity_domain",
                                  official_page_match=True, title="Pontos turísticos de Aracati")
        data["sources"][1].update(url=wiki, source_role="wikipedia_reference")
        def fetch(query, **kw):
            index = 0 if kw["requested_page"] == official else 1
            source = dict(data["sources"][index], citation_id="S01", citation_number=1)
            return "", dict(data, sources=[source], model_source_ids=["S01"])
        self.search.reset_mock()
        self.search.side_effect = fetch
        proof = dict(subject="Aracati", property="praia", value="Canoa Quebrada", evidence={"S01":1,"S02":1})
        with patch.object(routes, "propose_universal", return_value=json.dumps([proof])):
            result = self.send("te dou 3 fontes confiáveis e vc verifica: https://aracati.ce.gov.br/ " + official + " " + wiki)
        self.assertEqual(self.search.call_count, 2)
        self.assertEqual({c.kwargs["requested_page"] for c in self.search.call_args_list}, {official, wiki})
        self.assertIn("Canoa Quebrada", result["assistant_message"])
        self.assertEqual(result["research_metadata"]["learning_cycle"]["searches"], 2)
        self.assertEqual(self.count(), 1)

    def test_unverified_links_and_long_paste_do_not_reach_generation(self):
        self.model.reset_mock()
        result = self.send("Verifique essas fontes confiáveis: https://example.com/a https://example.com/b")
        self.assertNotIn("Resposta simulada", result["assistant_message"])
        self.model.assert_not_called()
        result = self.send("pontos turísticos segundo o site oficial: " + "Um texto longo da página. " * 220)
        self.assertIn("Qual informação", result["assistant_message"])
        self.model.assert_not_called()
        self.search.assert_not_called()

    def test_public_pages_are_scoped(self):
        self.assertTrue(providers.registered_page("https://aracati.ce.gov.br/pontosturisticos.php", "Aracati"))
        self.assertFalse(providers.registered_page("https://aracati.ce.gov.br/pontosturisticos.php", "Fortaleza"))
        self.assertTrue(providers.registered_page("https://pt.wikipedia.org/wiki/Aracati", "Aracati"))
        self.assertFalse(providers.registered_page("https://pt.wikipedia.org/wiki/Recife", "Aracati"))

    def test_verified_recommendation_is_learned_and_reused(self):
        a = "Aracati abriga a praia de Canoa Quebrada."
        b = "A praia de Canoa Quebrada fica no município de Aracati."
        self.evidence(metadata("Aracati", a, b))
        proof = dict(subject="Aracati", property="praia", value="Canoa Quebrada", evidence={"S01":1,"S02":1})
        with patch.object(routes, "propose_universal", return_value=json.dumps([proof])):
            result = self.send("me recomenda uma praia de Aracati")
        self.assertIn("Canoa Quebrada", result["assistant_message"])
        self.assertEqual(self.count(), 1)
        self.search.reset_mock()
        self.model.reset_mock()
        self.config["mode"] = "local"
        result = self.send("me recomenda uma praia de Aracati", 2)
        self.assertIn("Canoa Quebrada", result["assistant_message"])
        self.search.assert_not_called()
        self.model.assert_not_called()

    def test_status_request_cannot_invent_research(self):
        self.search.return_value = NO
        self.send("Verifique essas fontes confiáveis: https://example.com/a https://example.com/b")
        self.model.reset_mock()
        result = self.send("eai conseguio verificar?")
        self.assertIn("não tenho", result["assistant_message"])
        self.model.assert_not_called()
