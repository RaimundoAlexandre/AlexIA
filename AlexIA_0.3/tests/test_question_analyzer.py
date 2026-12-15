import unittest

from backend.analysis.question_analyzer import (
    analyze_question,
    build_question_analysis_context,
)


class QuestionAnalyzerTests(unittest.TestCase):
    def test_recognizes_youtube_channel_question_without_explicit_youtube_word(self):
        result = analyze_question("Você conhece o canal Curso em Vídeo?")

        self.assertEqual(result.intent, "knowledge_question")
        self.assertEqual(result.topic, "youtube_channel")
        self.assertEqual(result.preference_scope, "youtube_channel")
        self.assertTrue(any("link oficial" in item for item in result.guidance))

    def test_recognizes_plural_youtube_channels(self):
        result = analyze_question("Quais canais do YouTube ensinam Python?")

        self.assertEqual(result.topic, "youtube_channel")
        self.assertEqual(result.preference_scope, "youtube_channel")


    def test_recognizes_logic_problem_and_adds_consistency_guidance(self):
        result = analyze_question(
            "João tem três caixas e todas as etiquetas estão erradas. Como resolver?"
        )

        self.assertEqual(result.intent, "reasoning_problem")
        self.assertEqual(result.topic, "logic")
        self.assertTrue(any("todas as condições" in item for item in result.guidance))

    def test_recognizes_technical_advice_topic(self):
        result = analyze_question(
            "Quais características devo observar ao comprar um SSD externo?"
        )

        self.assertEqual(result.intent, "technical_advice")
        self.assertEqual(result.topic, "technical_advice")

    def test_marks_currency_quote_as_current_information(self):
        result = analyze_question(
            "Qual é a cotação exata do dólar em relação ao real neste momento?"
        )

        self.assertEqual(result.intent, "current_information_request")
        self.assertEqual(result.topic, "currency")
        self.assertTrue(result.requires_current_information)
        self.assertTrue(any("não invente números" in item for item in result.guidance))

    def test_detects_references_to_prior_conversation(self):
        result = analyze_question(
            "Considerando os critérios que mencionei, por que um SSD externo seria melhor?",
            history=[{"role": "user", "content": "Quero comprar um SSD externo."}],
        )

        self.assertEqual(result.topic, "technical_advice")
        self.assertTrue(result.requires_conversation_context)

    def test_recognizes_explicit_preference_declaration(self):
        result = analyze_question(
            "Quero estabelecer uma preferência: responda brevemente sobre canais do YouTube."
        )

        self.assertEqual(result.intent, "preference_setting")
        self.assertEqual(result.topic, "user_preferences")

    def test_recognizes_programming_topic_for_scoped_preferences(self):
        result = analyze_question("Como posso escrever uma função em Python?")

        self.assertEqual(result.intent, "programming_help")
        self.assertEqual(result.topic, "programming")
        self.assertEqual(result.preference_scope, "programming")


    def test_analysis_context_discloses_that_it_is_not_a_verification_result(self):
        result = analyze_question("Resolva este problema de lógica.")
        context = build_question_analysis_context(result)

        self.assertIn("ANÁLISE DA PERGUNTA E PLANO DE RESPOSTA", context)
        self.assertIn("não uma prova", context)


    def test_youtube_guidance_avoids_guessing_channel_creator(self):
        result = analyze_question("Você conhece o canal Curso em Vídeo?")
        guidance = "\\n".join(result.guidance)

        self.assertIn("preferências recuperadas", guidance)
        self.assertIn("Identifique o criador apenas quando houver base confiável", guidance)
        self.assertIn("não suponha", guidance)
        self.assertIn("Não invente endereços, criadores", guidance)


if __name__ == "__main__":
    unittest.main()
