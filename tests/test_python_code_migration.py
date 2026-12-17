import unittest

from backend.analysis.python_code_migration import build_documented_migration


PREFIX = (
    "from PIL import Image, ImageDraw, ImageFont\n"
    "imagem = Image.new('RGB', (800, 600), 'white')\n"
    "desenho = ImageDraw.Draw(imagem)\n"
    "fonte = ImageFont.truetype('arial.ttf', 24)\n"
)
SUFFIX = "\ndesenho.text((100, 100), 'Olá', font=fonte, fill='black')\nimagem.save('resultado.png')"
PROMPT = "Analise a compatibilidade com Pillow 10.0 e apresente uma versão corrigida. Explique as alterações."


def question(source, prompt=PROMPT):
    fence = chr(96) * 3
    return f"{prompt}\n{fence}python\n{source}\n{fence}"


class DocumentedMigrationTests(unittest.TestCase):
    def test_dimensions_preserve_original_names_and_remaining_code(self):
        source = PREFIX + "largura, altura = desenho.textsize('Olá', font=fonte)" + SUFFIX
        result = build_documented_migration(question(source))
        self.assertIsNotNone(result)
        self.assertIn(PREFIX, result)
        self.assertIn("largura = _alexia_bbox[2] - _alexia_bbox[0]", result)
        self.assertIn("altura = _alexia_bbox[3] - _alexia_bbox[1]", result)
        self.assertIn(SUFFIX, result)
        self.assertIn("deslocamento vertical", result)
        self.assertIn("Código não executado", result)

    def test_multiline_and_independent_variable_names(self):
        source = PREFIX + "a, b = desenho.multiline_textsize('a\\nb', font=fonte)"
        result = build_documented_migration(question(source))
        self.assertIn("desenho.multiline_textbbox((0, 0)", result)
        self.assertIn("a = _alexia_bbox[2] - _alexia_bbox[0]", result)
        self.assertIn("b = _alexia_bbox[3] - _alexia_bbox[1]", result)

    def test_abstains_for_ambiguous_or_unsupported_requests(self):
        original = PREFIX + "w, h = desenho.textsize('Olá', font=fonte)"
        for prompt in (
            "Analise a compatibilidade com Pillow 9.5 e apresente uma versão corrigida.",
            "Analise a compatibilidade com Pillow 9.5 e Pillow 10.0 e apresente uma versão corrigida.",
            "Analise os erros, sem corrigir.",
            PROMPT + " Adicione centralização.",
            PROMPT + " Preserve exatamente os valores.",
        ):
            with self.subTest(prompt=prompt):
                self.assertIsNone(build_documented_migration(question(original, prompt)))
        for source in (
            original + " # mantenha",
            PREFIX + "w, h = desenho.textsize(texto, font=fonte)",
            PREFIX + "w, h = desenho.textsize('Olá', font=fonte, stroke_width=2)",
            PREFIX + "if True:\n    w, h = desenho.textsize('Olá', font=fonte)",
            PREFIX + "w, h = desenho.textsize('Olá', font=fonte)\nw = 5",
            PREFIX + "desenho, h = desenho.textsize('Olá', font=fonte)",
        ):
            with self.subTest(source=source):
                self.assertIsNone(build_documented_migration(question(source)))

    def test_abstains_when_legacy_dimensions_influence_later_behavior(self):
        for measurement in (
            "a, b = desenho.textsize('Olá', font=fonte)",
            "a, b = desenho.multiline_textsize('Olá', font=fonte)",
        ):
            for suffix in (
                "\ndesenho.text((a, b), 'Olá', font=fonte)",
                "\ndesenho.text((100 - a // 2, 100 - b // 2), 'Olá', font=fonte)",
                "\ndesenho.text((0, b), 'Olá', font=fonte)",
            ):
                with self.subTest(measurement=measurement, suffix=suffix):
                    self.assertIsNone(build_documented_migration(question(PREFIX + measurement + suffix)))
        self.assertIsNotNone(build_documented_migration(question(
            PREFIX + "a, b = desenho.textsize('Olá', font=fonte)" + SUFFIX
        )))

    def test_temporary_name_does_not_collide(self):
        source = PREFIX.replace("fonte =", "_alexia_bbox =") + "w, h = desenho.textsize('Olá', font=_alexia_bbox)"
        result = build_documented_migration(question(source))
        self.assertIn("_alexia_bbox_ = desenho.textbbox", result)


if __name__ == "__main__":
    unittest.main()
