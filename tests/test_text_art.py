"""Regression of locally generated text drawings through the message route."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.api import routes
from backend.core.database import connect, initialize_database
from backend.analysis.question_analyzer import analyze_question
from backend.analysis.cognitive_coordinator import choose_research, ResearchAction
from backend.analysis.text_art import (
    Drawing, parse_drawing, render_drawing, active_drawing, parse_drawing_change,
)
from backend.memory import turn_index


class TextArtRouteTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.db_path = Path(directory.name) / "chat.sqlite3"
        initialize_database(self.db_path)
        with connect(self.db_path) as db:
            db.execute("INSERT INTO conversations(id,title) VALUES (1,'Arte'),(2,'Controle')")

    def send(self, question, cid=1, mode="hybrid", simulated="Resposta simulada."):
        config = {"provider": "local", "mode": mode, "sinapse_enabled": "true",
                  "feedback_learning_enabled": "false"}
        with (patch.object(routes, "connect", side_effect=lambda: connect(self.db_path)),
              patch.object(routes, "get_config", return_value=config),
              patch.object(routes, "generate_local_reply", return_value=simulated) as qwen,
              patch.object(routes, "execute_research", return_value=("", {"status": "no_relevant_sources"})) as web):
            result = routes.send_message(cid, routes.MessageInput(content=question))
        return result, qwen.call_count, web.call_count

    @staticmethod
    def art(answer):
        header, sep, body = answer.partition("\n")
        assert sep and header.startswith("```text-art-") and body.endswith("\n```"), answer
        return body[:-4].splitlines()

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

    def test_outline_then_color_preserve_active_shape_and_layout(self):
        self.send("Escreva gato verde, cachorro amarelo e pintinho azul.",
                  simulated="[color=green]gato[/color] [color=yellow]cachorro[/color] [color=blue]pintinho[/color]")
        first, qwen, web = self.send("Desenhe um coração em texto.")
        self.assertEqual((qwen, web), (0, 0))
        second, qwen, web = self.send("E em contorno?")
        self.assertEqual((qwen, web), (0, 0))
        self.assertIn("coracao-13-outline-", second["assistant_message"].splitlines()[0])
        third, qwen, web = self.send("Consegue desenhar em vermelho?")
        self.assertEqual((qwen, web), (0, 0))
        self.assertIn("coracao-13-outline-red-", third["assistant_message"].splitlines()[0])
        self.assertEqual(second["assistant_message"].splitlines()[1:],
                         third["assistant_message"].splitlines()[1:])
        self.assertNotEqual(first["assistant_message"].splitlines()[1:],
                            second["assistant_message"].splitlines()[1:])

    def test_explicit_colored_drawing(self):
        result, qwen, web = self.send("Desenhe um círculo em texto com a cor vermelha.")
        self.assertEqual((qwen, web), (0, 0))
        self.assertIn("circulo-13-fill-red-", result["assistant_message"].splitlines()[0])

    def test_many_edits_preserve_state_across_database_connections(self):
        cases = (
            ("Desenhe uma estrela em texto com 9 linhas.", Drawing("estrela", 9, explicit_rows=True)),
            ("e em contorno?", Drawing("estrela", 9, True, True, True)),
            ("agora em azul", Drawing("estrela", 9, True, True, True, "blue")),
            ("com 21 linhas", Drawing("estrela", 21, True, True, True, "blue")),
            ("pinte de verde", Drawing("estrela", 21, True, True, True, "green")),
            ("preenchida", Drawing("estrela", 21, False, True, True, "green")),
            ("sem cor", Drawing("estrela", 21, False, True, True)),
            ("e em vermelho?", Drawing("estrela", 21, False, True, True, "red")),
        )
        for question, expected in cases:
            with self.subTest(question=question):
                result, qwen, web = self.send(question)
                self.assertEqual((qwen, web), (0, 0))
                self.assertEqual(result["assistant_message"], render_drawing(expected))
                # send() opens a fresh connection each time; decode from SQLite.
                with connect(self.db_path) as db:
                    history = turn_index.load_history(db, 1, "e em contorno?").selected
                self.assertEqual(active_drawing(history), expected)

    def test_old_plain_fence_remains_editable_after_update(self):
        original, _, _ = self.send("Desenhe um coração em texto.")
        legacy = "```text\n" + original["assistant_message"].partition("\n")[2]
        with connect(self.db_path) as db:
            db.execute("UPDATE messages SET content=? WHERE id=?",
                       (legacy, original["assistant_message_id"]))
        result, qwen, web = self.send("e em contorno?")
        self.assertEqual((qwen, web), (0, 0))
        self.assertEqual(result["assistant_message"],
                         render_drawing(Drawing("coracao", outline=True, explicit_style=True)))

    def test_new_topic_and_new_chat_do_not_resurrect_old_shape(self):
        self.send("Desenhe um coração em texto com a cor vermelha.")
        self.send("Qual a fórmula da água?", simulated="H2O.")
        for cid in (1, 2):
            with self.subTest(cid=cid):
                result, qwen, web = self.send("agora em azul", cid=cid)
                self.assertEqual((qwen, web), (1, 0))
                self.assertEqual(result["assistant_message"], "Resposta simulada.")
        result, qwen, web = self.send("Desenhe um quadrado em texto.")
        self.assertEqual((qwen, web), (0, 0))
        self.assertEqual(result["assistant_message"], render_drawing(Drawing("quadrado")))

    def test_history_cutoff_does_not_include_future_drawing(self):
        self.send("Desenhe um círculo em texto.")
        second, _, _ = self.send("Desenhe um coração em texto.")
        with connect(self.db_path) as db:
            history = turn_index.load_history(db, 1, "e em contorno?",
                                              before=second["user_message_id"]).selected
        self.assertEqual(active_drawing(history), Drawing("circulo"))

    def test_invalid_state_and_unsupported_modifiers_do_not_silently_change_drawing(self):
        spec = Drawing("coracao")
        question = "Desenhe um coração em texto."
        good = render_drawing(spec)
        for tampered in (good.replace("fill-none", "fill-script"),
                         good.replace("13-fill", "99-fill"),
                         good.replace("*", "#", 1),
                         render_drawing(Drawing("circulo"))):
            with self.subTest(tampered=tampered[:40]):
                history = [{"role": "user", "content": question}, {"role": "assistant", "content": tampered}]
                self.assertIsNone(active_drawing(history))
        for unsupported in ("em azul e vermelho", "com 99 linhas", "em contorno e preenchido",
                            "em vermelho e explique como funciona", "em contorno e depois pesquise"):
            self.assertIsNone(parse_drawing_change(unsupported))
        self.assertIsNone(active_drawing([{"role": "user", "content": question},
                                          {"role": "assistant", "content": good},
                                          {"role": "user", "content": "outro assunto"}]))

    def test_actual_search_and_current_data_remain_eligible(self):
        for question in ("Pesquise exemplos de arte ASCII.", "Qual a previsão do tempo agora?",
                         "Desenhe um gráfico em texto com a cotação atual do dólar hoje."):
            analysis = analyze_question(question)
            self.assertEqual(choose_research(provider="local", operation_mode="hybrid",
                                            analysis=analysis, literal_reply=False), ResearchAction.WEB,
                             question)


if __name__ == "__main__":
    unittest.main()
