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
