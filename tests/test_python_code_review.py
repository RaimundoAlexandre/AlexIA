import unittest

from backend.analysis.python_code_review import build_python_review_context


def review(code, prompt="Analise os erros e corrija o código Python."):
    fence = chr(96) * 3
    return build_python_review_context(f"{prompt}\n{fence}python\n{code}\n{fence}")


class PythonReviewTests(unittest.TestCase):
    def test_original_tabuada_and_conditional_recovery(self):
        original = (
            'numero = input("Digite um número: ")\n\n'
            'for i in range(1, 11)\n'
            '    resultado = numero * i\n'
            '    print(f"{numero} x {i} = {resutado}")'
        )
        context = review(original)
        self.assertIn("Linha 3:", context)
        self.assertIn("Cópia temporária", context)
        self.assertIn("resutado", context)
        self.assertIn("Linha 5 (após recuperação)", context)
        self.assertIn("str * int", context)
        self.assertIn("repetem o texto", context)
        self.assertIn("f-string sintaticamente válida", context)
        self.assertNotIn("Nome 'numero' sem definição", context)
        self.assertIn("docs.python.org/3/library/stdtypes.html#common-sequence-operations", context)
        self.assertIn("docs.python.org/3/library/exceptions.html#NameError", context)
        self.assertIn("docs.python.org/3/reference/lexical_analysis.html#f-strings", context)

    def test_other_syntax_and_names(self):
        context = review("def calcular(x)\n    return x + desconhecido")
        self.assertIn("desconhecido", context)
        self.assertIn("Cópia temporária", context)
        self.assertIn("str + str", context)

    def test_correct_code_and_division(self):
        context = review("a = 7 / 2\nb = 7 // 2\nprint(a, b)")
        self.assertIn("Nenhum problema detectado", context)
        self.assertIn("divisão pelo piso", context)
        self.assertNotIn("Cópia temporária", context)

    def test_zero_division_is_conditional_and_located(self):
        for code in ("result = 8 / 0", "result = 8 // 0", "result = 8 % False"):
            with self.subTest(code=code):
                context = review(code)
                self.assertIn("ZeroDivisionError se avaliada", context)
                self.assertIn("Bloco 1, linha 1", context)
                self.assertNotIn("Nenhum problema detectado", context)
        self.assertNotIn("ZeroDivisionError", review("result = 8 / 2"))
        self.assertNotIn("ZeroDivisionError", review("result = custom / 0"))
        self.assertNotIn("ZeroDivisionError", review("result = '%s' % 0"))
        fence = chr(96) * 3
        question = f"Analise ambos.\n{fence}python\nx = 1 / 0\n{fence}\n{fence}python\ny = 2 / 0\n{fence}"
        context = build_python_review_context(question)
        self.assertIn("Bloco 1, linha 1", context)
        self.assertIn("Bloco 2, linha 1", context)

    def test_unrecoverable_error_is_not_invented(self):
        context = review("x = (\nprint(x)")
        self.assertIn("Sintaxe impede análise adicional", context)
        self.assertNotIn("Cópia temporária", context)

    def test_non_review_and_non_python_skip(self):
        fence = chr(96) * 3
        self.assertEqual(build_python_review_context("Bom dia"), "")
        self.assertEqual(review("print(1)", "Guarde este exemplo."), "")
        self.assertEqual(review("# corrija\nprint(1)", "Guarde este exemplo."), "")
        self.assertEqual(build_python_review_context(f"Analise\n{fence}javascript\nlet x = 1;\n{fence}"), "")

    def test_no_execution_and_no_claims_of_success(self):
        context = review("import os\nos.remove('qualquer.txt')")
        self.assertIn("não execução", context)
        self.assertIn("não comprova a lógica", context)

    def test_pillow_migration_evidence_precedes_generation(self):
        original = (
            "from PIL import Image, ImageDraw, ImageFont\n"
            "image = Image.new('RGB', (800, 600))\n"
            "canvas = ImageDraw.Draw(image)\n"
            "font = ImageFont.truetype('arial.ttf', 24)\n"
            "width, height = canvas.textsize('Olá', font=font)"
        )
        context = review(original, "Analise o código e apresente uma versão corrigida para Pillow 10.0.")
        self.assertIn("draw.textbbox((0, 0), text, font=font)", context)
        self.assertIn("width = right - left; height = bottom - top", context)
        self.assertIn("textlength() retorna somente o avanço", context)
        self.assertIn("pillow.readthedocs.io", context)

    def test_bounded_input(self):
        self.assertEqual(review("x = 1\n" * 3000), "")
        self.assertLessEqual(len(review("print(a, b, c, d, e, f, g, h)")), 2500)


if __name__ == "__main__":
    unittest.main()
