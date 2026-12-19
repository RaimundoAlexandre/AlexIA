import unittest

from backend.analysis.question_analyzer import analyze_question
from backend.analysis.research_intent import geographic_clarification
from backend.research.place_evidence import beach_reply


class GeographicDialogueTests(unittest.TestCase):
    def test_city_preference_recall_corrections_and_explicit_request(self):
        turns = [
            "queria saber se vc conhece Fortaleza",
            "e Aracati",
            "pf responda minhas perguntas sempre de forma resumida amenos que eu peça mais informações",
            "conhece alguma praia de la?",
            "a gente acabou de falar de aracati vc lembra?",
            'então quando falei, "conhece alguma praia de la?", estava me referindo a aracati',
            "pode me falar das praia de la agora?",
            "de novo, estou me referindo a aracati",
            "me fale das praias de aracati",
        ]
        history = []
        for i, question in enumerate(turns):
            history = history[-10:]
            result = analyze_question(question, history)
            with self.subTest(question=question):
                if i in (2, 4):
                    self.assertEqual(result.topic, "local_reply")
                    self.assertFalse(result.requires_web_search)
                    if i == 4:
                        self.assertIn("Aracati", geographic_clarification(question, history))
                else:
                    self.assertTrue(result.requires_factual_evidence)
                    self.assertTrue(result.requires_web_search)
                    if i == 1:
                        self.assertEqual(result.public_place_query, "Me fale sobre a cidade de Aracati, CE")
                    if i >= 3:
                        self.assertEqual(result.public_place_query, "Praias da cidade de Aracati, CE")
                    if i == 3:
                        self.assertIn("Seja breve", " ".join(result.guidance))
            history.extend([dict(role="user", content=question),
                            dict(role="assistant", content="Praias de Fortaleza e Recife.")])

    def test_unresolved_city_does_not_trigger_generation_or_research(self):
        for history in ([], [dict(role="assistant", content="Aracati")],
                        [dict(role="user", content="Moro em Aracati")],
                        [dict(role="user", content="conhece Fortaleza?"),
                         dict(role="user", content="Vamos falar de cinema")]):
            result = analyze_question("pode me falar das praias de lá?", history)
            self.assertEqual(result.intent, "geographic_clarification")
            self.assertFalse(result.requires_web_search)

    def test_explicit_new_target_replaces_previous_city(self):
        history = [dict(role="user", content="me fale das praias de Fortaleza")]
        result = analyze_question("de novo, estou me referindo a Aracati", history)
        self.assertEqual(result.public_place_query, "Praias da cidade de Aracati, CE")
        self.assertIsNone(analyze_question("estou me referindo a Aracati", []).public_place_query)

    def test_homonym_correction_requires_state(self):
        history = [dict(role="user", content="me fale das praias de Fortaleza")]
        q = "estou me referindo a São Gonçalo do Amarante"
        self.assertEqual(analyze_question(q, history).intent, "geographic_clarification")
        resolved = analyze_question(q + " RN", history)
        self.assertTrue(resolved.public_place_query.endswith(", RN"))
        self.assertTrue(resolved.requires_factual_evidence)

    def test_plural_never_fills_gaps_from_memory(self):
        q = "me fale das praias de aracati"
        source = dict(citation_id="S01", citation_number=1, snippet=(
            "A praia de Canoa Quebrada fica em Aracati. A praia de Iracema fica em Fortaleza. "
            "Aracati abriga a praia de Quixaba."))
        data = dict(provider="tavily", place_target=["aracati", "ce"], factual_place=True,
                    model_source_ids=["S01"], sources=[source])
        answer = beach_reply(q, data)
        self.assertIn("Canoa Quebrada", answer)
        self.assertIn("Quixaba", answer)
        self.assertNotIn("Iracema", answer)
        self.assertEqual(answer.count("[[SRC:S01]]"), 2)
        source["model_evidence"] = "Guia regional de turismo."
        self.assertIn("Não consegui confirmar", beach_reply(q, data))
