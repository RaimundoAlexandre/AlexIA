"""Regression fixtures inspired by the owner's manual report; no live web/Qwen."""
import copy
import unittest

from offline_routes import OfflineRouteTestCase
from backend.analysis.question_analyzer import analyze_question
from backend.analysis.research_intent import public_place_subject, normalize_place_text
from backend.api import routes
from backend.core.database import connect
from backend.research import providers
import test_knowledge_intake as fixtures

URL = "https://www.fortaleza.ce.gov.br/a-cidade"
QUESTION = "pode me falar da cidade de fortaleza no ce"
PREFERENCE = "bacana, daproxima vez resuma 5 linhas no maximo, amenas que eu peça mais informações"
PREFERENCE2 = "mantenha uma regra clara de me responder com no maximo 5 linhas amenos que seja explicitamente necessario ou que eu peça novas informaçõe"


def city_evidence():
    data = {"status": "insufficient_sources", "provider": "Tavily Search",
            "model_source_ids": ["S01"], "sources": [
                {"citation_id": "S01", "citation_number": 1, "shown_to_model": True,
                 "source_role": "official_entity_domain", "title": "Cidade", "url": URL,
                 "snippet": "Fortaleza é a capital do Ceará."}]}
    return "PESQUISA EXTERNA VERIFICÁVEL\n[[SRC:S01]] Fortaleza é a capital do Ceará.", copy.deepcopy(data)


class ManualDetection(unittest.TestCase):
    def test_public_biography_media_and_city(self):
        self.assertEqual(public_place_subject(normalize_place_text(QUESTION)), ("fortaleza", "ce"))
        for text in ("pode me diser quem foi Pelé?", "alem disso vc conhece o anime cyberpunk?", QUESTION):
            with self.subTest(text=text):
                analysis = analyze_question(text)
                self.assertTrue(analysis.requires_web_search)
                self.assertTrue(analysis.requires_factual_evidence)
        self.assertFalse(analyze_question("quem foi meu avô?").requires_factual_evidence)
        self.assertFalse(analyze_question("conhece o anime do meu projeto?").requires_factual_evidence)

    def test_legal_pdf_not_a_city_overview(self):
        source = {"title": "Untitled Document",
                  "url": "https://legislacao.pgm.fortaleza.ce.gov.br/images/5/52/Lei8692-02.pdf"}
        self.assertFalse(providers.place_overview_source(source, QUESTION))
        self.assertTrue(providers.place_overview_source({"title": "A Cidade", "url": URL}, QUESTION))

    def test_exact_date_literal_profile_check(self):
        metadata = {"factual_profile": True, "citation_integrity": {"valid_references": 1, "removed_references": 0},
                    "model_source_ids": ["S01"], "sources": [{"citation_id": "S01", "citation_number": 1,
                    "snippet": "Pessoa Exemplo faleceu em 29 de dezembro de 2022."}]}
        self.assertFalse(routes._factual_answer_has_evidence("Pessoa Exemplo faleceu em 25 de dezembro de 2022. [1]", metadata))
        self.assertTrue(routes._factual_answer_has_evidence("Pessoa Exemplo faleceu em 29 de dezembro de 2022. [1]", metadata))


class ManualRoute(OfflineRouteTestCase):
    setUp = fixtures.IntakeRouteTests.setUp
    send = fixtures.IntakeRouteTests.send

    def test_source_correction_and_bare_url(self):
        self.search.return_value = ("", {"status": "no_results", "sources": []})
        self.send(QUESTION)
        self.search.reset_mock()
        self.search.return_value = city_evidence()
        self.model.return_value = "Fortaleza é a capital do Ceará. [[SRC:S01]]"
        result = self.send("Atualize sua fonte: " + URL)
        self.search.assert_called_once_with("Me fale sobre a cidade de fortaleza, CE",
                                            topic="general", requested_page=URL, fresh=True)
        self.assertIn("Fortaleza é a capital do Ceará.", result["assistant_message"])
        self.search.reset_mock()
        self.search.return_value = city_evidence()
        self.send("[" + URL + "](" + URL + ")", 2)
        self.search.assert_called_once_with("Me fale sobre a cidade de fortaleza, CE",
                                            topic="general", requested_page=URL, fresh=True)

    def test_hallucinated_city_answer_falls_back_to_actual_excerpt(self):
        self.search.return_value = city_evidence()
        self.model.return_value = "Fortaleza foi fundada em 1590 e possui o Castelo Inexistente. [[SRC:S01]]"
        result = self.send(URL)
        self.assertNotIn("1590", result["assistant_message"])
        self.assertNotIn("Castelo", result["assistant_message"])
        self.assertIn("Fortaleza é a capital do Ceará.", result["assistant_message"])
        self.assertEqual(result["research_metadata"]["factual_evidence_status"], "excerpt_only")

    def test_url_in_local_mode_not_claimed_as_read(self):
        self.config["mode"] = "local"
        result = self.send(URL)
        self.search.assert_not_called()
        self.model.assert_not_called()
        self.assertIn("Local", result["assistant_message"])

    def test_preference_persisted_and_applied_across_chats(self):
        for text in (PREFERENCE, PREFERENCE2, "Responda sempre em até cinco linhas, salvo quando eu pedir detalhes."):
            result = self.send(text)
            self.assertIn("Preferência salva", result["assistant_message"])
        self.model.assert_not_called()
        with connect(self.path) as db:
            row = db.execute("SELECT instruction FROM user_preferences WHERE preference_key='global.response_length'").fetchone()
            self.assertIn("5 linhas", row[0])
        routes.delete_conversation(1)
        self.send("O que é uma cadeira?", 2)
        self.assertIn("no máximo 5 linhas", self.model.call_args.args[0][-1]["content"])
        self.send("Explique em detalhes o que é uma cadeira.", 3)
        self.assertNotIn("no máximo 5 linhas breves", self.model.call_args.args[0][-1]["content"])

    def test_public_work_correction_researches_neutral_prior_query(self):
        original = "alem disso vc conhece o anime cyberpunk?"
        self.search.return_value = ("", {"status": "no_results", "sources": []})
        self.send(original)
        self.search.reset_mock()
        result = self.send("Na verdade, Cyberpunk é uma obra baseada no jogo, não no gênero literário.")
        self.search.assert_called_once_with(original, topic="general", fresh=True)
        self.model.assert_not_called()
        self.assertIn("Não encontrei", result["assistant_message"])
