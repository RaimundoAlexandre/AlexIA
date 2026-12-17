import re
import unittest
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CSS_PATH = ROOT / "frontend" / "assets" / "style.css"
HTML_PATH = ROOT / "frontend" / "index.html"


def extract_css_rule(css: str, selector: str) -> str:
    match = re.search(re.escape(selector) + r"\s*\{([^}]*)\}", css, flags=re.DOTALL)
    if not match:
        raise AssertionError(f"Regra CSS não encontrada: {selector}")
    return match.group(1)


class SettingsStructureParser(HTMLParser):
    VOID_ELEMENTS = {
        "area", "base", "br", "col", "embed", "hr", "img", "input",
        "link", "meta", "param", "source", "track", "wbr",
    }

    def __init__(self):
        super().__init__()
        self.stack = []
        self.ancestors = {}

    def handle_starttag(self, tag, attrs):
        element_id = dict(attrs).get("id")
        if element_id:
            self.ancestors[element_id] = {node_id for _, node_id in self.stack}
        if tag not in self.VOID_ELEMENTS:
            self.stack.append((tag, element_id))

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index][0] == tag:
                del self.stack[index:]
                break


class SettingsResponsiveLayoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.css = CSS_PATH.read_text(encoding="utf-8")
        cls.parser = SettingsStructureParser()
        cls.parser.feed(HTML_PATH.read_text(encoding="utf-8"))

    def test_settings_card_has_bounded_flex_column(self):
        rule = extract_css_rule(self.css, "#settings-panel > .settings-card")
        self.assertRegex(rule, r"display:\s*flex")
        self.assertRegex(rule, r"flex-direction:\s*column")
        self.assertRegex(rule, r"max-height:\s*calc\(100vh")
        self.assertRegex(rule, r"max-height:\s*calc\(100dvh")
        self.assertRegex(rule, r"overflow:\s*hidden")

    def test_only_settings_content_scrolls(self):
        rule = extract_css_rule(self.css, "#settings-content")
        self.assertRegex(rule, r"min-height:\s*0")
        self.assertRegex(rule, r"overflow-y:\s*auto")
        self.assertRegex(rule, r"overscroll-behavior:\s*contain")
        footer = extract_css_rule(self.css, "#settings-footer")
        self.assertRegex(footer, r"flex:\s*0\s+0\s+auto")

    def test_controls_remain_in_correct_regions(self):
        ancestors = self.parser.ancestors
        for element_id in ("mode-select", "provider-select", "local-status",
                           "research-status", "learning-enabled", "learning-lessons",
                           "reset-learning"):
            with self.subTest(element_id=element_id):
                self.assertIn("settings-content", ancestors[element_id])
                self.assertIn("settings-panel", ancestors[element_id])
        for element_id in ("save-settings", "settings-feedback"):
            self.assertIn("settings-footer", ancestors[element_id])
            self.assertIn("settings-panel", ancestors[element_id])
            self.assertNotIn("settings-content", ancestors[element_id])
        self.assertNotIn("settings-content", ancestors["close-settings"])
        self.assertIn("settings-panel", ancestors["close-settings"])


if __name__ == "__main__":
    unittest.main()
