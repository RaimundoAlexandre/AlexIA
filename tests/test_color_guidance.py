"""Color protocol guidance; no model or runtime invocation."""
import unittest

from backend.providers.local import _color_format_guidance


class ColorGuidanceTests(unittest.TestCase):
    def test_explicit_portuguese_and_english_requests(self):
        for question in (
            "Escreva quatro palavras aleatórias e deixe-as coloridas.",
            "Use cores diferentes na tabela.",
            "Deixe esta palavra azul.",
            "Write in red.",
            "Make the text colourful.",
        ):
            with self.subTest(question=question):
                guidance = _color_format_guidance([{"role": "user", "content": question}])
                self.assertIn("[color=red]texto[/color]", guidance)
                self.assertIn("não aninhe cores", guidance)

    def test_regular_prompt_does_not_gain_color_instructions(self):
        self.assertEqual(_color_format_guidance([{"role": "user", "content": "Quanto é 2 + 2?"}]), "")
        self.assertEqual(_color_format_guidance([]), "")

    def test_follow_up_to_colored_reply(self):
        history = [
            {"role": "user", "content": "Escreva com cores."},
            {"role": "assistant", "content": "[color=red]Sol[/color]"},
            {"role": "user", "content": "Agora faça o mesmo com quatro palavras."},
        ]
        self.assertIn("[color=red]texto[/color]", _color_format_guidance(history))
        history.extend([
            {"role": "assistant", "content": "Uma resposta comum."},
            {"role": "user", "content": "Qual é a capital do Brasil?"},
        ])
        self.assertEqual(_color_format_guidance(history), "")


if __name__ == "__main__":
    unittest.main()
