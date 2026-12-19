import tempfile
import unittest
from pathlib import Path

from backend.analysis.python_code_validation import (
    annotate_python_answer,
    complete_example_imports,
    may_repair_python,
    must_withhold_python_solution,
    validate_python_answer,
)


def block(code, language="python"):
    fence = chr(96) * 3
    return f"{fence}{language}\n{code}\n{fence}"


class PythonValidationTests(unittest.TestCase):
    def test_inherited_private_attribute_read_and_augmented_assignment(self):
        base = """class Base:
    def __init__(self, amount):
        self.__amount = amount
    def get_amount(self):
        return self.__amount
"""
        for body in ("return current.__amount", "current.__amount -= 1",
                     "del current.__amount"):
            with self.subTest(body=body):
                code = base + f"class Child(Base):\n    def action(current):\n        {body}\n"
                report = validate_python_answer(block(code), "Crie um exemplo funcional de herança em Python.")
                issues = [issue for issue in report.issues if issue.kind == "attribute"]
                self.assertEqual(len(issues), 1, report)
                self.assertIn("name mangling", issues[0].detail)
                self.assertIn("AttributeError", issues[0].detail)
                self.assertIn("Base", issues[0].detail)
                self.assertTrue(may_repair_python("Crie um exemplo funcional de herança em Python.", report))
                self.assertTrue(must_withhold_python_solution("Crie um exemplo funcional de herança em Python.", report))
                response = annotate_python_answer(block(code), report)
                self.assertIn("pontos de atenção", response)
                self.assertNotIn("Nenhum problema detectado", response)

    def test_private_members_are_not_false_positives_in_valid_code(self):
        base = """class Base:
    def __init__(self, amount):
        self.__amount = amount
    def get_amount(self):
        return self.__amount
"""
        children = (
            "class Child(Base):\n    def action(self):\n        return self.get_amount()",
            "class Child(Base):\n    def __init__(self):\n        self.__amount = 2\n    def action(self):\n        return self.__amount",
            "class Child(Base):\n    __amount = 3\n    def action(self):\n        return self.__amount",
            "class Child(Base):\n    _Child__amount = 3\n    def action(self):\n        return self.__amount",
            "class Child(Base):\n    def action(self):\n        self.__amount = 2\n        return self.__amount",
            "class Child(Base):\n    def __getattr__(self, name):\n        return 5\n    def action(self):\n        return self.__amount",
            "class Child(Base):\n    def action(self):\n        self._Child__amount = 4\n        return self.__amount",
            "class Child(Base):\n    def action(self):\n        return self._Base__amount",
            "class Child(Base):\n    __slots__ = ('__amount',)\n    def action(self):\n        return self.__amount",
            "class Child(Base):\n    def action(self):\n        def inner(self):\n            return self.__amount\n        return inner",
            "class Child(Base):\n    def action(self):\n        self = Base(5)\n        return self.get_amount()",
            "class Child(Base):\n    def action(self):\n        return self.__amount\nChild._Child__amount = 3",
            "class Child(Base):\n    def action(self):\n        return self.__amount\nsetattr(Child, '_Child__amount', 3)",
            "class Other:\n    pass\nclass Child(Base, Other):\n    def action(self):\n        return self.__amount",
        )
        for child in children:
            with self.subTest(child=child):
                report = validate_python_answer(block(base + child))
                self.assertFalse(any(i.kind == "attribute" for i in report.issues), report)
        same_mangling = base + "class _Base(Base):\n    def action(self):\n        return self.__amount"
        self.assertTrue(validate_python_answer(block(same_mangling)).passed)
        self.assertTrue(validate_python_answer(block(base)).passed)

    def test_transitive_and_block_local_private_inheritance(self):
        base = "class Source:\n    def __init__(self):\n        self.__counter = 1"
        child = "class Parent(Source):\n    pass\nclass Child(Parent):\n    def action(self):\n        return self.__counter"
        report = validate_python_answer(block(base + "\n" + child))
        self.assertEqual([issue.kind for issue in report.issues], ["attribute"])
        # Independent snippets must never be linked to infer attributes.
        report = validate_python_answer(block(base) + "\n" + block(child))
        self.assertFalse(any(issue.kind == "attribute" for issue in report.issues))
        # Same private-looking names from unrelated classes do not matter.
        unrelated = base + "\nclass Other:\n    def read(self):\n        return self.__counter"
        self.assertFalse(any(issue.kind == "attribute" for issue in validate_python_answer(block(unrelated)).issues))

    def test_oop_guidance_is_scoped_to_python_questions(self):
        from backend.analysis.question_analyzer import analyze_question
        python = analyze_question("Explique programação orientada a objetos em Python.")
        java = analyze_question("Explique programação orientada a objetos em Java.")
        unrelated = analyze_question("Como somar dois números em Python?")
        self.assertTrue(any("name mangling" in line for line in python.guidance))
        self.assertFalse(any("name mangling" in line for line in java.guidance))
        self.assertFalse(any("name mangling" in line for line in unrelated.guidance))

    def test_markdown_list_prefix_is_not_python_indentation(self):
        text = "1. Soma\n\n   ```python\n   def f(x):\n       return x + 1\n   print(f(2))\n   ```"
        self.assertTrue(validate_python_answer(text).passed)
        self.assertTrue(validate_python_answer("  ~~~py\n print(1)\n  ~~~").passed)
        for code in (block("   print(1)"), "   ```python\n       print(1)\n   ```",
                     "   ```python\n   def f():\n   return 3\n   ```"):
            report = validate_python_answer(code)
            self.assertEqual(report.issues[0].kind, "syntax")

    def test_independent_numeric_examples_repair_only_known_imports(self):
        question = "Calcule uma média em Python."
        prefix = block("import statistics\nprint(statistics.mean([2, 4]))") + "\n"
        answer = prefix + block("print(statistics.median([2, 4]))", "py")
        answer = answer.replace("\n", "\r\n")
        repaired, report = complete_example_imports(answer, question, validate_python_answer(answer))
        self.assertTrue(report.passed)
        self.assertIn("import statistics\r\nprint(statistics.median", repaired)
        self.assertEqual(repaired.count("import statistics"), 2)

    def test_independent_examples_preserve_ambiguous_or_intentional_diagnostics(self):
        first = block("import math")
        second = block("print(math.sqrt(169))")
        for source, question, tail in (
            (first, "Mostre um NameError proposital", second),
            (first, "Analise o código", second),
            (first, "Não altere o código", second),
            (first, "Calcule", block("print(math.sqrt(x))")),
            (first, "Calcule", block("print(mat.sqrt(169))")),
            (first, "Calcule", block("def f():\n    return math.sqrt(169)")),
            (block("import math as m"), "Calcule", second),
            (block("import math\nmath = 1"), "Calcule", second),
            (block("import os"), "Calcule", block("print(os.name)")),
            (first, "Calcule", "### Código final\n" + second),
            (first, "Calcule", "Exemplo de erro\n" + second),
        ):
            with self.subTest(question=question, tail=tail):
                answer = source + "\n" + tail
                original = validate_python_answer(answer, question)
                self.assertTrue(original.issues)
                self.assertEqual(complete_example_imports(answer, question, original), (answer, original))

    def test_valid_tabuada_is_not_executed(self):
        report = validate_python_answer(block("for i in range(1, 11):\n    print(7 * i)"), "Crie uma tabuada em Python 3.10")
        self.assertTrue(report.passed, report)
        self.assertEqual(report.target, "Python 3.10")

    def test_no_code_leaves_answer_unchanged(self):
        answer = "Python é uma linguagem de programação."
        self.assertEqual(annotate_python_answer(answer, validate_python_answer(answer)), answer)

    def test_validation_footer_is_idempotent_and_not_reused_as_evidence(self):
        code = block("print(1)")
        current = validate_python_answer(code, "Python 3.11")
        old = annotate_python_answer(code, validate_python_answer(code, "Python 3.10"))
        updated = annotate_python_answer(old, current)
        self.assertEqual(updated, annotate_python_answer(code, current))
        self.assertEqual(annotate_python_answer(updated, current), updated)
        bad = block("print(undefined_name)") + old[len(code):]
        result = annotate_python_answer(bad, validate_python_answer(bad))
        self.assertIn("pontos de atenção", result)
        self.assertNotIn("Nenhum problema detectado", result)
        inside = chr(96)*3 + "text" + old[len(code):]
        self.assertEqual(annotate_python_answer(inside, validate_python_answer(inside)), inside)

    def test_syntax_and_scope_errors(self):
        for code in ("if True\n    print(1)", "return 1", "break"):
            with self.subTest(code=code):
                report = validate_python_answer(block(code))
                self.assertEqual(report.issues[0].kind, "syntax")

    def test_version(self):
        report = validate_python_answer(block("match 1:\n    case 1:\n        pass"), "Python 3.9")
        self.assertTrue(any(x.kind == "version" for x in report.issues), report)
        report = validate_python_answer(block("print(1)"), "Python 3.99")
        self.assertEqual(report.issues[0].kind, "unverified")

    def test_names_and_simple_types(self):
        report = validate_python_answer(block("print(valor_inexistente)\nx = 'a' + 1"))
        self.assertEqual({x.kind for x in report.issues}, {"name", "type"})

    def test_pillow_known_api_and_legacy_target(self):
        answer = block("from PIL import ImageFont as F\nfont = F.truetype('font.ttf', 12)\nsize = font.getsize('a')")
        report = validate_python_answer(answer, "Crie código com Pillow 10")
        self.assertTrue(any(x.kind == "api" for x in report.issues), report)
        self.assertTrue(validate_python_answer(answer, "Pillow 9.5").passed)
        correct = block("from PIL import ImageFont as F\nfont = F.truetype('font.ttf', 12)\nsize = font.getbbox('a')")
        self.assertTrue(validate_python_answer(correct, "Pillow 10").passed)

    def test_pillow_bbox_contract_detects_exact_regression(self):
        prefix = "from PIL import Image, ImageDraw, ImageFont\nimagem = Image.new('RGB', (800, 600))\ndesenho = ImageDraw.Draw(imagem)\nfonte = ImageFont.truetype('arial.ttf', 24)\n"
        code = prefix + (
            "largura_bbox, altura_bbox = desenho.textbbox(text='Olá, mundo!', font=fonte)\n"
            "largura = largura_bbox[2] - largura_bbox[0]\n"
            "altura = altura_bbox[3] - altura_bbox[1]"
        )
        report = validate_python_answer(block(code), "Pillow 10.0")
        self.assertFalse(report.passed, report)
        self.assertEqual(len(report.issues), 2, report)
        self.assertTrue(any("obrigatório(s): xy" in x.detail for x in report.issues))
        self.assertTrue(any("retorna 4 valores" in x.detail for x in report.issues))
        correct = prefix + (
            "left, top, right, bottom = desenho.textbbox((0, 0), 'Olá, mundo!', font=fonte)\n"
            "largura, altura = right - left, bottom - top"
        )
        self.assertTrue(validate_python_answer(block(correct), "Pillow 10.0").passed)
        correct_keyword = prefix + "bbox = desenho.textbbox(xy=(0, 0), text='Olá', font=fonte)"
        self.assertTrue(validate_python_answer(block(correct_keyword), "Pillow 10.0").passed)

    def test_pillow_migration_guidance_distinguishes_dimensions_from_advance(self):
        prefix = "from PIL import ImageDraw, Image\ncanvas = ImageDraw.Draw(Image.new('RGB', (20, 20)))\n"
        for method, replacement in (
            ("textsize", "draw.textbbox((0, 0), text, font=font)"),
            ("multiline_textsize", "draw.multiline_textbbox((0, 0), text, font=font)"),
        ):
            report = validate_python_answer(block(prefix + f"w, h = canvas.{method}('a')"), "Pillow 10")
            diagnostic = report.issues[0].detail
            self.assertIn(replacement, diagnostic)
            self.assertIn("width = right - left; height = bottom - top", diagnostic)
            self.assertIn("textlength() retorna somente o avanço", diagnostic)
        report = validate_python_answer(block(prefix + "w, h = canvas.textlength('a')"), "Pillow 10")
        self.assertIn("draw.textbbox((0, 0), text, font=font)", report.issues[0].detail)
        self.assertIn("width = right - left; height = bottom - top", report.issues[0].detail)
        self.assertTrue(validate_python_answer(block(prefix + "advance = canvas.textlength('a')"), "Pillow 10").passed)

    def test_pillow_contract_variants_and_dynamic_arguments(self):
        prefix = "from PIL import ImageDraw as D, Image\nim = Image.new('RGB', (20, 20))\ndraw = D.Draw(im)\n"
        for code, diagnostic in (
            ("a, b = draw.multiline_textbbox((0, 0), 'a\\nb')", "retorna 4 valores"),
            ("a, b = draw.textlength('abc')", "medida numérica"),
            ("bbox = draw.textbbox((0, 0), text='a', xy=(1, 1))", "mais de uma vez: xy"),
            ("bbox = draw.textbbox((0, 0))", "obrigatório(s): text"),
            ("a, b, c, d, e, *rest = draw.textbbox((0, 0), 'a')", "retorna 4 valores"),
        ):
            with self.subTest(code=code):
                report = validate_python_answer(block(prefix + code), "Pillow 10")
                self.assertTrue(any(diagnostic in x.detail for x in report.issues), report)
        for code in (
            "a, *rest = draw.textbbox((0, 0), 'abc')",
            "args = ((0, 0), 'abc')\nbbox = draw.textbbox(*args)",
            "kwargs = {'xy': (0, 0), 'text': 'a'}\nbbox = draw.textbbox(**kwargs)",
            "width = draw.textlength('abc')",
        ):
            with self.subTest(code=code):
                self.assertTrue(validate_python_answer(block(prefix + code), "Pillow 10").passed)
        old = validate_python_answer(block(prefix + "bbox = draw.textbbox((0, 0), 'a')"), "Pillow 7.2")
        self.assertTrue(any("introduzido no Pillow 8.0" in x.detail for x in old.issues))
        legacy = validate_python_answer(block(prefix + "a, b = draw.textsize('a')"), "Pillow 9.5")
        self.assertTrue(legacy.passed, legacy)

    def test_pillow_contract_does_not_confuse_unrelated_receivers(self):
        code = (
            "from PIL import ImageDraw, Image\n"
            "draw = ImageDraw.Draw(Image.new('RGB', (20, 20)))\n"
            "class Custom:\n    def textbbox(self, text):\n        return (1, 2)\n"
            "custom = Custom()\n"
            "a, b = custom.textbbox('abc')\n"
            "values = [draw.textbbox('abc') for draw in [custom]]\n"
            "draw, other = custom, custom\n"
            "a, b = draw.textbbox('abc')"
        )
        self.assertTrue(validate_python_answer(block(code), "Pillow 10").passed)

    def test_non_pillow_method_not_flagged(self):
        code = "class Font:\n    def getsize(self):\n        return 1\nfont = Font()\nprint(font.getsize())"
        self.assertTrue(validate_python_answer(block(code)).passed)

    def test_no_execution_or_import_of_generated_code(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "must_not_exist.txt"
            code = f"import nonexistent_generated_module\nopen({str(target)!r}, 'w').write('not executed')"
            report = validate_python_answer(block(code))
            self.assertTrue(report.passed, report)
            self.assertFalse(target.exists())

    def test_nested_nonpython_fences_and_unclosed_python(self):
        fence = chr(96) * 4
        nested = fence + "text\n" + block("this is not Python!") + "\n" + fence
        self.assertEqual(validate_python_answer(nested).blocks, 0)
        report = validate_python_answer(chr(96) * 3 + "python\nprint(1)")
        self.assertEqual(report.issues[0].kind, "unverified")

    def test_repair_only_explicit_generation(self):
        report = validate_python_answer(block("if True\n    pass"))
        self.assertTrue(may_repair_python("Crie um código Python", report))
        self.assertFalse(may_repair_python("Explique um erro proposital", report))
        self.assertFalse(may_repair_python("O que é Python?", report))
        self.assertTrue(may_repair_python("Crie um código Python e explique seu funcionamento.", report))
        self.assertTrue(may_repair_python("Analise o código Python abaixo, identifique todos os erros e apresente uma versão corrigida. Explique cada correção realizada.", report))
        self.assertFalse(may_repair_python("Analise o código e explique os erros.", report))
        self.assertFalse(may_repair_python("Crie um exemplo de erro proposital.", report))
        self.assertFalse(may_repair_python("Explique o código sem corrigir.", report))
        self.assertFalse(may_repair_python("Não corrija; mostre uma versão corrigida apenas como hipótese.", report))
        question = "Analise e apresente o código corrigido.\n" + block("# erro intencional no original\nprint(x)")
        self.assertTrue(may_repair_python(question, report))

    def test_repair_eligibility_for_explicit_final_and_not_ambiguous_blocks(self):
        bad = block("print(x)")
        labeled = block("if True\n    pass") + "\n### Código corrigido\n" + bad
        self.assertTrue(may_repair_python("Analise e apresente uma versão corrigida.", validate_python_answer(labeled)))
        self.assertFalse(may_repair_python("Corrija o código.", validate_python_answer(bad + "\n" + block("print(1)"))))
        self.assertFalse(may_repair_python("Corrija o código.", validate_python_answer(chr(96) * 3 + "python\nprint(1)")))

    def test_delivery_guard_independent_of_retry_eligibility(self):
        question = "Crie um código Python 3.99 e explique."
        report = validate_python_answer(block("print(unknown_name)"), question)
        self.assertEqual({issue.kind for issue in report.issues}, {"name", "unverified"})
        self.assertFalse(may_repair_python(question, report))
        self.assertTrue(must_withhold_python_solution(question, report))
        unknown_only = validate_python_answer(block("print(1)"), question)
        self.assertFalse(must_withhold_python_solution(question, unknown_only))
        ambiguous = validate_python_answer(block("print(unknown_name)") + "\n" + block("print(1)"))
        self.assertFalse(may_repair_python("Corrija o código.", ambiguous))
        self.assertTrue(must_withhold_python_solution("Corrija o código.", ambiguous))
        self.assertFalse(must_withhold_python_solution("Explique um erro proposital.", report))
        self.assertFalse(must_withhold_python_solution("Analise o código sem corrigir.", report))

    def test_preserves_examples_and_reports_limits(self):
        source = block("if True\n    pass")
        result = annotate_python_answer(source, validate_python_answer(source))
        self.assertTrue(result.endswith(source))
        self.assertIn("não foi executado", result)
        oversized = block("x = 1\n" * 5000)
        self.assertEqual(validate_python_answer(oversized).issues[0].kind, "unverified")

    def test_explanatory_snippets_do_not_fail_explicit_final_solution(self):
        answer = "\n\n".join((
            "### **1. Erro de sintaxe**\n" + block("for i in range(1, 11)"),
            "### **2. Erro lógico**\n" + block("resultado = numero * i"),
            "### **3. Nome incorreto**\n" + block('print(f"{numero} x {i} = {resutado}")'),
            "### **Versão corrigida do código**\n" + block(
                'numero = int(input("Digite um número: "))\n'
                'for i in range(1, 11):\n    resultado = numero * i\n'
                '    print(f"{numero} x {i} = {resultado}")'
            ),
        ))
        report = validate_python_answer(answer)
        self.assertTrue(report.passed, report)
        self.assertEqual(report.blocks, 4)
        self.assertEqual(report.context_blocks, (1, 2, 3))
        annotated = annotate_python_answer(answer, report)
        self.assertTrue(annotated.startswith(answer))
        self.assertIn("código final (bloco 4)", annotated)
        self.assertIn("não validados como programas independentes", annotated)
        self.assertNotIn("pontos de atenção", annotated)

    def test_bad_final_code_is_not_hidden_by_explanations(self):
        answer = block("if True\n    pass") + "\n\n**Código corrigido:**\n" + block("print(resutado)")
        report = validate_python_answer(answer)
        self.assertFalse(report.passed)
        self.assertEqual(report.context_blocks, (1,))
        self.assertEqual({x.block for x in report.issues}, {2})
        self.assertIn("pontos de atenção", annotate_python_answer(answer, report))

    def test_no_final_label_does_not_skip_earlier_blocks(self):
        answer = block("print(undefined)") + "\n\n### Outro exemplo\n" + block("print(1)")
        report = validate_python_answer(answer)
        self.assertFalse(report.passed)
        self.assertFalse(report.context_blocks)
        self.assertEqual(report.issues[0].block, 1)

    def test_multiple_final_labels_keep_all_blocks_in_scope(self):
        answer = "### Código final\n" + block("print(undefined)") + "\n\n### Código corrigido\n" + block("print(1)")
        report = validate_python_answer(answer)
        self.assertFalse(report.passed)
        self.assertFalse(report.context_blocks)

    def test_unclosed_final_block_does_not_pass(self):
        answer = block("if True\n    pass") + "\n\n### Código corrigido\n" + chr(96) * 3 + "python\nprint(1)"
        report = validate_python_answer(answer)
        self.assertFalse(report.passed)
        self.assertEqual(report.issues[0].block, 2)
        self.assertEqual(report.issues[0].kind, "unverified")

    def test_multiple_blocks_and_tilde_fence(self):
        answer = block("print(1)") + "\n~~~py\nprint(2)\n~~~"
        self.assertEqual(validate_python_answer(answer).blocks, 2)
        self.assertTrue(validate_python_answer(answer).passed)


if __name__ == "__main__":
    unittest.main()
