"""Context, index and final local-provider request for text color follow-ups."""
import json
import sqlite3
import unittest
from io import BytesIO
from unittest.mock import patch

from backend.analysis.question_analyzer import analyze_question, select_relevant_history
from backend.memory import turn_index
from backend.providers.local import _DEFAULTS, _color_format_guidance, generate_reply


class ColorContextTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            CREATE TABLE conversations(id INTEGER PRIMARY KEY);
            CREATE TABLE messages(id INTEGER PRIMARY KEY, conversation_id INTEGER, role TEXT, content TEXT);
            INSERT INTO conversations VALUES (1), (2);
        """)
        turn_index.ensure_turn_schema(self.db)

    def add_turn(self, question, answer, cid=1):
        window = turn_index.load_history(self.db, cid, question)
        user_id = self.db.execute("INSERT INTO messages(conversation_id,role,content) VALUES (?,?,?)",
                                  (cid, "user", question)).lastrowid
        answer_id = self.db.execute("INSERT INTO messages(conversation_id,role,content) VALUES (?,?,?)",
                                    (cid, "assistant", answer)).lastrowid
        turn_index.advance(self.db, cid, window, user_id, question, answer_id)

    def prepare(self, question, cid=1):
        history = turn_index.load_history(self.db, cid, question).selected
        analysis = analyze_question(question, history)
        selected = select_relevant_history(history, analysis, current_question=question)
        return analysis, selected + [{"role": "user", "content": question + "\n/no_think"}]

    def test_correction_preserves_previous_content_not_only_question(self):
        self.add_turn("Monte uma tabela de frutas com cores distintas.", "[color=green]Pera[/color]")
        analysis, history = self.prepare("Eu queria as próprias letras coloridas, sem ícones.")
        self.assertTrue(analysis.requires_conversation_context)
        self.assertIn("[color=green]Pera[/color]", [item["content"] for item in history])
        self.assertIn("[color=red]", _color_format_guidance(history))

    def test_elliptical_chain_recovers_anchor_from_real_index(self):
        anchor = "Você consegue colorir os nomes de cidades?"
        self.add_turn(anchor, "Resposta sem demonstração.")
        for question in ("Que pena.", "Eu gostaria muito.", "Então por que você não consegue?"):
            self.add_turn(question, "Resposta genérica.")
        analysis, history = self.prepare("Explique por que você não consegue.")
        self.assertTrue(analysis.requires_conversation_context)
        self.assertIn(anchor, [item["content"] for item in history])
        self.assertIn("[color=red]", _color_format_guidance(history))
        self.assertLessEqual(len(history), 5)
        self.assertFalse(analysis.requires_web_search)

    def test_new_subject_and_other_conversation_do_not_inherit_colors(self):
        self.add_turn("Escreva palavras coloridas.", "[color=red]Sol[/color]")
        analysis, history = self.prepare("Qual a fórmula da água?")
        self.assertFalse(analysis.requires_conversation_context)
        self.assertEqual(_color_format_guidance(history), "")
        self.add_turn("Qual a fórmula da água?", "H2O.")
        _, history = self.prepare("Por que você não consegue?")
        self.assertEqual(_color_format_guidance(history), "")
        _, history = self.prepare("Por que você não consegue?", cid=2)
        self.assertEqual(_color_format_guidance(history), "")

    def test_color_names_without_visual_formatting_do_not_extend_prompt(self):
        for question in ("Por que o céu é azul?", "Mostre uma foto de um gato branco.",
                         "Qual é a cor das folhas dessa árvore?"):
            with self.subTest(question=question):
                self.assertEqual(_color_format_guidance([{"role":"user","content":question}]), "")

    def test_actual_provider_payload_keeps_protocol_and_generation_budget(self):
        self.add_turn("Consegue colorir palavras?", "Ainda não demonstrei.")
        self.add_turn("Eu gostaria muito.", "Entendo.")
        _, history = self.prepare("Por que você não consegue?")
        generated = "[color=blue]Exemplo[/color]"
        response = BytesIO(json.dumps({"choices": [{"message": {"content": generated},
                                                    "finish_reason": "stop"}]}).encode())
        with (patch("backend.providers.local.load_local_config", return_value=dict(_DEFAULTS)),
              patch("backend.providers.local.ensure_local_server"),
              patch("backend.providers.local._count_prompt_tokens", return_value=500),
              patch("backend.providers.local.urllib.request.urlopen", return_value=response) as post):
            self.assertEqual(generate_reply(history), generated)
        post.assert_called_once()
        payload = json.loads(post.call_args.args[0].data)
        self.assertIn("[color=red]texto[/color]", payload["messages"][0]["content"])
        self.assertIn("Consegue colorir palavras?", [item["content"] for item in payload["messages"]])
        self.assertEqual(payload["messages"][-1], history[-1])


if __name__ == "__main__":
    unittest.main()
