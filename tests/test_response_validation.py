import unittest

from backend.analysis.response_validation import normalize_citation_text


class CitationValidationTests(unittest.TestCase):
    def setUp(self):
        self.sources = {"S01": 1, "S02": 2}

    def check(self, text, expected, valid, removed):
        self.assertEqual(normalize_citation_text(text, self.sources), (expected, valid, removed))

    def test_resolves_only_known_ids_and_removes_legacy_numeric_citations(self):
        self.check("A [[SRC:S02]]. B [8] e [[SRC:S99]].", "A [2]. B e.", 1, 2)

    def test_python_indices_and_literal_markers_are_not_rewritten(self):
        code = '```python\nlista = [7]\nif lista[0]:\n    print("[[SRC:S99]]  x")\n```\n'
        self.check(code + "Fonte [[SRC:S01]]. [9]", code + "Fonte [1].", 1, 1)

    def test_other_languages_and_tilde_fences_are_preserved(self):
        code = '~~~javascript\nconst a = [2];\nconsole.log(a[0]);\n~~~\n'
        self.check(code + "[[SRC:S02]]", code + "[2]", 1, 0)

    def test_inline_code_supports_multiple_backticks(self):
        self.check("Use `lista[0]` e ``a ` [7]`` [[SRC:S01]].", "Use `lista[0]` e ``a ` [7]`` [1].", 1, 0)

    def test_inline_code_can_span_lines(self):
        code = "`a[0]\n[8]`"
        self.check(code + " [[SRC:S02]]", code + " [2]", 1, 0)

    def test_unclosed_fence_is_preserved(self):
        code = "```python\n    a = [1]\n[[SRC:S99]]"
        self.check("A [[SRC:S01]].\n" + code, "A [1].\n" + code, 1, 0)

    def test_shorter_or_different_fence_does_not_close_block(self):
        code = "````text\n```\n[9]\n~~~~\n````\n"
        self.check(code + "[[SRC:S01]]", code + "[1]", 1, 0)

    def test_preserves_spacing_and_newlines_outside_removed_markers(self):
        self.check("  A  B\r\n\r\n  C [9].\n\nD [[SRC:S01]]", "  A  B\r\n\r\n  C.\n\nD [1]", 1, 1)

    def test_unmatched_inline_backtick_does_not_hide_prose_citations(self):
        self.check("Uma ` marca [[SRC:S01]].", "Uma ` marca [1].", 1, 0)

    def test_only_code_does_not_count_as_citations(self):
        text = "`[[SRC:S01]]`\n```text\n[1]\n```"
        self.check(text, text, 0, 0)


if __name__ == "__main__":
    unittest.main()
