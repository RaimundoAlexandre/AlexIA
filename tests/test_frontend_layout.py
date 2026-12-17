import re
import unittest
from html.parser import HTMLParser
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CSS_PATH = ROOT / "frontend" / "assets" / "style.css"
HTML_PATH = ROOT / "frontend" / "index.html"


def extract_css_rule(css: str, selector: str) -> str:
    pattern = re.escape(selector) + r"\s*\{([^}]*)\}"
    match = re.search(pattern, css, flags=re.DOTALL)
    if not match:
        raise AssertionError(f"Regra CSS não encontrada: {selector}")
    return match.group(1)


class SettingsSaveButtonParser(HTMLParser):
    """Verifica se o botão Salvar continua dentro do diálogo de configurações."""

    VOID_ELEMENTS = {
        "area", "base", "br", "col", "embed", "hr", "img", "input",
        "link", "meta", "param", "source", "track", "wbr",
    }

    def __init__(self):
        super().__init__()
        self.stack = []
        self.save_button_inside_settings = False

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "button" and attributes.get("id") == "save-settings":
            self.save_button_inside_settings = any(
                element_id == "settings-panel"
                for _, element_id in self.stack
            )
        if tag not in self.VOID_ELEMENTS:
            self.stack.append((tag, attributes.get("id")))

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index][0] == tag:
                del self.stack[index:]
                break


class SettingsResponsiveLayoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.css = CSS_PATH.read_text(encoding="utf-8")
        cls.html = HTML_PATH.read_text(encoding="utf-8")

    def test_settings_card_has_viewport_height_limit_and_internal_scroll(self):
        rule = extract_css_rule(
            self.css,
            "#settings-panel > \\.settings-card",
        )

        self.assertRegex(rule, r"max-height:\s*calc\\(100vh\\s*-\\s*40px\\)")
        self.assertRegex(rule, r"max-height:\s*calc\\(100dvh\\s*-\\s*40px\\)")
        self.assertRegex(rule, r"overflow-y:\s*auto")
        self.assertRegex(rule, r"overflow-x:\s*hidden")
        self.assertRegex(rule, r"overscroll-behavior:\s*contain")

    def test_short_viewports_keep_settings_content_reachable(self):
        short_viewport = re.search(
            r"@media\\s*\\(max-height:\\s*620px\\)\\s*\\{(.*?)"
            r"(?=\\n@media|\\Z)",
            self.css,
            flags=re.DOTALL,
        )
        self.assertIsNotNone(short_viewport)
        self.assertIn("#settings-panel", short_viewport.group(1))
        self.assertIn("align-items: start", short_viewport.group(1))
        self.assertIn("max-height: calc(100dvh - 24px)", short_viewport.group(1))

    def test_save_button_remains_inside_settings_dialog(self):
        parser = SettingsSaveButtonParser()
        parser.feed(self.html)
        self.assertTrue(
            parser.save_button_inside_settings,
            "O botão Salvar precisa permanecer dentro do painel de Configurações.",
        )


if __name__ == "__main__":
    unittest.main()
