import tempfile
import unittest
from pathlib import Path

from backend.analysis.python_code_validation import (
    annotate_python_answer,
    may_repair_python,
    validate_python_answer,
)


def block(code, language="python"):
    fence = chr(96) * 3
    return f"{fence}{language}\n{code}\n{fence}"


class PythonValidationTests(unittest.TestCase):
    def test_valid_tabuada_is_not_executed(self):
        report = validate_python_answer(block("for i in range(1, 11):\n    print(7 * i)"), "Crie uma tabuada em Python 3.10")
        self.assertTrue(report.passed, report)
        self.assertEqual(report.target, "Python 3.10")

    def test_no_code_leaves_answer_unchanged(self):
        answer = "Python é uma linguagem de programação."
        self.assertEqual(annotate_python_answer(answer, validate_python_answer(answer)), answer)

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

    def test_preserves_examples_and_reports_limits(self):
        source = block("if True\n    pass")
        result = annotate_python_answer(source, validate_python_answer(source))
        self.assertTrue(result.endswith(source))
        self.assertIn("não foi executado", result)
        oversized = block("x = 1\n" * 5000)
        self.assertEqual(validate_python_answer(oversized).issues[0].kind, "unverified")

    def test_multiple_blocks_and_tilde_fence(self):
        answer = block("print(1)") + "\n~~~py\nprint(2)\n~~~"
        self.assertEqual(validate_python_answer(answer).blocks, 2)
        self.assertTrue(validate_python_answer(answer).passed)


if __name__ == "__main__":
    unittest.main()
