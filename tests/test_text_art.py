"""Regression of locally generated text drawings through the message route."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.api import routes
from backend.core.database import connect, initialize_database
from backend.analysis.question_analyzer import analyze_question
from backend.analysis.cognitive_coordinator import choose_research, ResearchAction
from backend.analysis.text_art import Drawing, parse_drawing, render_drawing


class TextArtRouteTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.db_path = Path(directory.name) / "chat.sqlite3"
        initialize_database(self.db_path)
        with connect(self.db_path) as db:
            db.execute("INSERT INTO conversations(id,title) VALUES (1,'Arte'),(2,'Controle')")

    def send(self, question, cid=1, mode="hybrid"):
        config = {"provider": "local", "mode": mode, "sinapse_enabled": "true",
                  "feedback_learning_enabled": "false"}
        with (patch.object(routes, "connect", side_effect=lambda: connect(self.db_path)),
              patch.object(routes, "get_config", return_value=config),
              patch.object(routes, "generate_local_reply", return_value="Resposta simulada.") as qwen,
              patch.object(routes, "execute_research", return_value=("", {"status": "no_relevant_sources"})) as web):
            result = routes.send_message(cid, routes.MessageInput(content=question))
        return result, qwen.call_count, web.call_count

    @staticmethod
    def art(answer):
        prefix = "```text\n"
        assert answer.startswith(prefix) and answer.endswith("\n```"), answer
        return answer[len(prefix):-4].splitlines()

    def test_heart_is_local_geometry_in_both_modes(self):
        for mode, question in (
            ("hybrid", "Agora, consegue desenhar um coração em texto?"),
            ("local", "Faça um desenho em ASCII de um coração."),
        ):
            with self.subTest(mode=mode):
                result, qwen, web = self.send(question, mode=mode)
                self.assertEqual((qwen, web), (0, 0))
                self.assertEqual(result["source"], "application")
                lines = self.art(result["assistant_message"])
                self.assertGreaterEqual(len(lines), 7)
                width = max(map(len, lines))
                top = lines[0].ljust(width)
                self.assertEqual(top[width // 2], " ")
                self.assertIn("*", top[:width // 2])
                self.assertIn("*", top[width // 2 + 1:])
                self.assertEqual(lines[-1].count("*"), 1)
                self.assertGreater(max(line.count("*") for line in lines), lines[-1].count("*"))
                with connect(self.db_path) as db:
                    stored = db.execute("SELECT content FROM messages WHERE id=?",
                                        (result["assistant_message_id"],)).fetchone()[0]
                self.assertEqual(stored, result["assistant_message"])
                self.assertIsNone(result["research_metadata"])

    def test_different_shape_and_size(self):
        result, qwen, web = self.send("Desenhe um losango em texto com 9 linhas.")
        self.assertEqual((qwen, web), (0, 0))
        lines = self.art(result["assistant_message"])
        self.assertEqual(len(lines), 9)
        counts = [line.count("*") for line in lines]
        self.assertEqual(counts, counts[::-1])
        self.assertEqual(counts[0], 1)
        self.assertEqual(counts[-1], 1)
        self.assertEqual(counts[4], max(counts))

    def test_unsupported_or_compound_drawing_not_substituted_by_shape(self):
        result, qwen, web = self.send("Agora, desenhe uma paisagem de montanhas em ASCII.")
        self.assertEqual((qwen, web), (1, 0))
        self.assertEqual(result["assistant_message"], "Resposta simulada.")
        result, qwen, web = self.send("Desenhe um coração em texto e explique sua anatomia.")
        self.assertEqual((qwen, web), (1, 0))

    def test_criticism_changes_attempt_then_asks_for_reference(self):
        first, _, _ = self.send("Desenhe um coração em texto.")
        second, qwen, web = self.send("A figura ficou errada.")
        self.assertEqual((qwen, web), (0, 0))
        self.assertNotEqual(first["assistant_message"], second["assistant_message"])
        self.art(second["assistant_message"])
        third, qwen, web = self.send("Ainda está errado.")
        self.assertEqual((qwen, web), (0, 0))
        self.assertIn("referência", third["assistant_message"])
        _, qwen, web = self.send("A figura ficou errada.", cid=2)
        self.assertEqual((qwen, web), (1, 0))

    def test_rasterizer_preserves_geometry_and_bounds_across_supported_sizes(self):
        for shape in ("coracao", "circulo", "losango", "triangulo", "quadrado", "retangulo", "estrela"):
            for rows in range(7, 32):
                for outline in (False, True):
                    with self.subTest(shape=shape, rows=rows, outline=outline):
                        lines = self.art(render_drawing(Drawing(shape, rows, outline)))
                        self.assertEqual(len(lines), rows)
                        self.assertTrue(all(line.strip() and set(line) <= {" ", "*"} for line in lines))
                        self.assertLessEqual(max(map(len, lines)), 92)
                        if shape == "coracao":
                            self.assertEqual(lines[-1].count("*"), 1)
                            self.assertGreaterEqual(len(lines[0].strip().split()), 2)

    def test_parser_refuses_unimplemented_constraints(self):
        for question in (
            "Desenhe um coração em texto com 99 linhas.",
            "Desenhe um coração em texto usando o símbolo #.",
            "Desenhe um coração em texto e explique seu significado.",
            "Pesquise um desenho de coração em texto.",
            "Desenhe código Python que gera um coração.",
        ):
            with self.subTest(question=question):
                self.assertIsNone(parse_drawing(question))

    def test_actual_search_and_current_data_remain_eligible(self):
        for question in ("Pesquise exemplos de arte ASCII.", "Qual a previsão do tempo agora?",
                         "Desenhe um gráfico em texto com a cotação atual do dólar hoje."):
            analysis = analyze_question(question)
            self.assertEqual(choose_research(provider="local", operation_mode="hybrid",
                                            analysis=analysis, literal_reply=False), ResearchAction.WEB,
                             question)


if __name__ == "__main__":
    unittest.main()
