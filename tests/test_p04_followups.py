import unittest

from backend.analysis.cognitive_coordinator import ResearchAction, choose_research
from backend.analysis.question_analyzer import analyze_question
from backend.analysis.research_intent import contextual_place_query
from backend.analysis.text_art import parse_drawing, render_drawing


class FollowUpTests(unittest.TestCase):
    history = [{"role": "user", "content": "conhece a cidade de Fortaleza CE?"},
               {"role": "assistant", "content": "Não consegui confirmar. Recife PE."}]

    def test_same_state_uses_catalogue_and_previous_user_request(self):
        for name in ("Aracati", "São Gonçalo do Amarante"):
            with self.subTest(name=name):
                question = f"e {name} que fica no mesmo estado?"
                result = analyze_question(question, self.history)
                self.assertTrue(result.requires_factual_evidence)
                self.assertTrue(result.requires_web_search)
                self.assertEqual(choose_research(provider="local", operation_mode="hybrid",
                                                 analysis=result, literal_reply=None), ResearchAction.WEB)
                self.assertEqual(result.public_place_query, f"Me fale sobre a cidade de {name}, CE")

    def test_do_not_inherit_state_from_unrelated_or_private_history(self):
        q = "e Aracati no mesmo estado?"
        for history in ([], self.history[1:], self.history + [{"role": "user", "content": "Oi"}],
                        [{"role": "user", "content": "Moro em Fortaleza CE"}]):
            self.assertIsNone(contextual_place_query(q, history))
        for name in ("Recife", "MeuProjeto", "meu endereço"):
            self.assertIsNone(contextual_place_query(f"e {name} no mesmo estado?", self.history))

    def test_version_followup_is_local(self):
        result = analyze_question("e qual a sua verção?", self.history)
        self.assertEqual(result.intent, "app_version")
        self.assertFalse(result.requires_web_search)
        self.assertNotEqual(analyze_question("e qual a versão do Python?").intent, "app_version")

    def test_split_discourse_marker_keeps_text_drawing(self):
        q = "em fim, desenhe um coração em texto pra mim"
        self.assertEqual(analyze_question(q, self.history).intent, "text_art")
        drawing = parse_drawing(q)
        self.assertEqual(drawing.shape, "coracao")
        self.assertGreater(len(render_drawing(drawing).splitlines()), 5)
        self.assertIsNone(parse_drawing("em fim, não desenhe um coração"))


class GeographicEvidenceTests(unittest.TestCase):
    def test_city_chain_ignores_unsourced_assistant_claims(self):
        from backend.analysis.research_intent import normalize_place_text, public_place_subject
        history = []
        for q, target in (("e a cidade de Fortaleza CE vc conhece?", "fortaleza"),
                          ("e Aracati?", "aracati"), ("conhece alguma praia de la?", "aracati")):
            result = analyze_question(q, history)
            self.assertTrue(result.requires_factual_evidence)
            self.assertTrue(result.requires_web_search)
            query = result.public_place_query or q
            self.assertEqual(public_place_subject(normalize_place_text(query)), (target, "ce"))
            history.extend([{"role": "user", "content": q},
                            {"role": "assistant", "content": "Praias de Recife, PE."}])
        self.assertEqual(query, "Praias da cidade de Aracati, CE")
        for correction in ("tem certeza que existem essas praias? não lembro desses lugares",
                           "quando falei de lá estava me referindo a outra cidade que tem praias"):
            self.assertEqual(analyze_question(correction, history).intent, "beach_correction")
        self.assertNotEqual(analyze_question("tem certeza que existem essas praias?", []).intent,
                            "beach_correction")

    def test_short_city_needs_unbroken_geographic_history(self):
        h = [{"role": "user", "content": "conhece Fortaleza CE?"}]
        self.assertIsNone(contextual_place_query("e Aracati?", []))
        self.assertIsNone(contextual_place_query("e São Gonçalo do Amarante?", h))
        h.append({"role": "user", "content": "qual a sua versão?"})
        self.assertIsNone(contextual_place_query("conhece alguma praia de lá?", h))

    def test_municipal_sources_need_subject_support(self):
        from backend.research.providers import _research_source_matches_query as matches
        source = {"url": "https://www.ceara.gov.br/", "title": "Municípios com a letra P",
                  "snippet": "Fortaleza, Ceará"}
        self.assertFalse(matches(source, "e a cidade de Fortaleza CE vc conhece?"))
        source["title"] = "Mapa Cultural do Ceará - Prefeitura Municipal de Fortaleza"
        self.assertFalse(matches(source, "conhece a cidade de Fortaleza CE?"))
        source["title"] = "Turismo do Ceará"
        query = "Praias da cidade de Aracati, CE"
        source["snippet"] = "Praias de Fortaleza. Aracati fica no Ceará."
        self.assertFalse(matches(source, query))
        source["snippet"] = "Em Aracati, no Ceará, fica a praia de Canoa Quebrada."
        self.assertTrue(matches(source, query))

    def test_beach_requires_local_relationship_not_just_city_mention(self):
        from backend.research.providers import _beach_location_supported as supports
        for text in ("saindo de aracati, visite as praias de fortaleza",
                     "a praia fica em fortaleza, a 150 km de aracati",
                     "essa praia nao fica em aracati",
                     "em aracati, visite as praias de fortaleza",
                     "praias de aracatiba"):
            with self.subTest(text=text):
                self.assertFalse(supports(text, "aracati"))
        for text in ("as praias de aracati", "aracati abriga a praia de canoa quebrada",
                     "a praia de canoa quebrada fica no municipio de aracati"):
            with self.subTest(text=text):
                self.assertTrue(supports(text, "aracati"))
