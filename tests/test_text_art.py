"""Regression of locally generated text drawings through the message route."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from offline_routes import OfflineRouteTestCase
from backend.api import routes
from backend.core.database import connect, initialize_database
from backend.analysis.question_analyzer import analyze_question
from backend.analysis.cognitive_coordinator import choose_research, ResearchAction
from backend.analysis.text_art import (
    Drawing, parse_drawing, render_drawing, active_drawing, parse_drawing_change, is_text_art_request,
)
from backend.memory import turn_index


class TextArtRouteTests(OfflineRouteTestCase):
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

    def test_reported_transcript_routes_all_four_requests_without_model_or_sinapse(self):
        cases = (
            ("faça pra mim um coração em texto pf", False),
            ("eu falei um coração", True),
            ("farei uma pergunta simples, vc consegue fazer um coração em texto? se sim desenhe pra mim", False),
            ("isso n é um coração", True),
        )
        # A preceding topic must not influence the drawing. Test both modes.
        for cid, mode in ((1, "local"), (2, "hybrid")):
            self.send("bomd ia", cid=cid, mode=mode, simulated="Bom dia!")
            with patch.object(routes.sinapse, "consult", side_effect=AssertionError("SINAPSE consulted")):
                for question, outline in cases:
                    with self.subTest(mode=mode, question=question):
                        result, qwen, web = self.send(question, cid=cid, mode=mode)
                        self.assertEqual((qwen, web), (0, 0))
                        self.assertEqual(result["source"], "application")
                        self.assertEqual(result["assistant_message"],
                                         render_drawing(Drawing("coracao", outline=outline)))
                        lines = self.art(result["assistant_message"])
                        self.assertEqual(lines[-1].count("*"), 1)
                        self.assertGreaterEqual(len(lines[0].strip().split()), 2)

    def test_t107_t110_revision_and_topic_transition_preserve_confirmed_memory(self):
        cases = (
            "desenhe pra mim em texto um coração seguindo padrão UTF-8",
            "isso n é um coração",
            "completamente errado",
            "vamos passar para outra cituação",
        )
        for cid, mode in ((1, "hybrid"), (2, "local")):
            with self.subTest(mode=mode):
                self.send("Meu projeto se chama Aurora. Escolhi SQLite como banco de dados.",
                          cid=cid, mode=mode)
                with connect(self.db_path) as db:
                    previous_memory = [tuple(row) for row in db.execute(
                        "SELECT memory_key, content, status, source_message_id "
                        "FROM conversation_memory WHERE conversation_id=? ORDER BY memory_key", (cid,))]
                    self.assertIn("Banco de dados: SQLite.", [row[1] for row in previous_memory])
                results = []
                with patch.object(routes.sinapse, "consult", side_effect=AssertionError("SINAPSE consulted")):
                    for text in cases:
                        result, qwen, web = self.send(text, cid=cid, mode=mode)
                        self.assertEqual((qwen, web), (0, 0))
                        self.assertEqual(result["source"], "application")
                        self.assertIsNone(result["research_metadata"])
                        results.append(result)
                        with connect(self.db_path) as db:
                            stored = db.execute("SELECT content FROM messages WHERE id=? AND conversation_id=?",
                                                (result["assistant_message_id"], cid)).fetchone()[0]
                        self.assertEqual(stored, result["assistant_message"])

                first, second, third, fourth = [result["assistant_message"] for result in results]
                filled, outline = self.art(first), self.art(second)
                self.assertNotEqual(filled, outline)
                self.assertGreater(sum(row.count("*") for row in filled),
                                   sum(row.count("*") for row in outline))
                for drawing in (filled, outline):
                    self.assertEqual(len(drawing), 13)
                    width = 25
                    cells = {(r, c) for r, row in enumerate(drawing) for c, char in enumerate(row) if char == "*"}
                    self.assertEqual(cells, {(r, width - 1 - c) for r, c in cells})
                    self.assertEqual(len(drawing[0].strip().split()), 2)
                    self.assertEqual(drawing[-1], " " * (width // 2) + "*")
                    # The raster has one connected shape under diagonal
                    # adjacency, including both lobes and the lower point.
                    seen, todo = set(), [next(iter(cells))]
                    while todo:
                        r, c = todo.pop()
                        if (r, c) in seen:
                            continue
                        seen.add((r, c))
                        todo.extend((r + dr, c + dc) for dr in (-1, 0, 1) for dc in (-1, 0, 1)
                                    if (r + dr, c + dc) in cells and (r + dr, c + dc) not in seen)
                    self.assertEqual(seen, cells)
                    literal = "\n".join(drawing)
                    self.assertEqual(literal.encode("utf-8").decode("utf-8"), literal)
                self.assertIn("referência", third)
                self.assertIn("desenho", third)
                self.assertNotIn("```", third)
                self.assertIn("assunto", fourth)
                self.assertNotIn("desenho", fourth)
                self.assertNotIn("referência", fourth)
                with connect(self.db_path) as db:
                    after = [tuple(row) for row in db.execute(
                        "SELECT memory_key, content, status, source_message_id "
                        "FROM conversation_memory WHERE conversation_id=? ORDER BY memory_key", (cid,))]
                    self.assertEqual(after, previous_memory)
                    history = turn_index.load_history(db, cid, "agora em azul").selected
                self.assertIsNone(active_drawing(history))
                self.assertNotIn(analyze_question("agora em azul", history=history).intent,
                                 ("text_art_revision", "text_art_edit"))
                self.assertNotEqual(analyze_question("completamente errado", history=history).intent,
                                    "text_art_revision")
                recalled, qwen, web = self.send("Qual banco de dados eu escolhi?", cid=cid, mode=mode)
                self.assertEqual((qwen, web), (0, 0))
                self.assertIn("SQLite", recalled["assistant_message"])

    def test_topic_transition_is_closed_and_not_a_delete_or_compound_request(self):
        for text in ("Vamos passar para outra situação", "Vamos mudar de assunto.",
                     "Quero falar de outra coisa.", "Podemos trocar de assunto?",
                     "Vamos ao próximo assunto.", "Mudemos de assunto."):
            with self.subTest(text=text):
                analysis = analyze_question(text)
                self.assertEqual(analysis.intent, "topic_transition")
                self.assertFalse(analysis.requires_web_search)
        for text in ("Não vamos mudar de assunto.",
                     "Vamos mudar de assunto e explique o que é SQLite.",
                     "Vamos falar de outra coisa: pesquise as notícias de hoje.",
                     "Quero mudar de assunto e apagar a conversa."):
            with self.subTest(text=text):
                self.assertNotEqual(analyze_question(text).intent, "topic_transition")

    def test_previous_incorrect_model_output_can_be_repaired_or_edited(self):
        for cid, followup, expected in (
            (1, "eu falei um coração", Drawing("coracao", color="red")),
            (2, "e em contorno?", Drawing("coracao", outline=True, explicit_style=True, color="red")),
        ):
            with self.subTest(followup=followup):
                result, _, _ = self.send("faça um coração em texto vermelho pf", cid=cid)
                # Simulate an actually persisted pre-update Qwen answer.
                with connect(self.db_path) as db:
                    db.execute("UPDATE messages SET content=? WHERE id=?",
                               ("```\n  /|\\\n /_|_\\\n```", result["assistant_message_id"]))
                result, qwen, web = self.send(followup, cid=cid)
                self.assertEqual((qwen, web), (0, 0))
                self.assertEqual(result["assistant_message"], render_drawing(expected))

    def test_correction_can_change_shape_without_erasing_color_or_size(self):
        self.send("Desenhe um triângulo em texto com 9 linhas em vermelho e em contorno.")
        result, qwen, web = self.send("Na verdade, eu pedi um coração.")
        self.assertEqual((qwen, web), (0, 0))
        self.assertEqual(result["assistant_message"],
                         render_drawing(Drawing("coracao", 9, True, True, True, "red")))
        result, qwen, web = self.send("agora em azul por favor")
        self.assertEqual((qwen, web), (0, 0))
        self.assertEqual(result["assistant_message"],
                         render_drawing(Drawing("coracao", 9, True, True, True, "blue")))

    def test_correction_requires_adjacent_drawing_in_this_chat(self):
        self.send("Desenhe um coração em texto.")
        self.send("Qual a fórmula da água?", simulated="H2O.")
        for cid in (1, 2):
            for question in ("eu falei um coração", "isso n é um coração"):
                with self.subTest(cid=cid, question=question):
                    result, qwen, web = self.send(question, cid=cid)
                    self.assertEqual((qwen, web), (1, 0))
                    self.assertEqual(result["assistant_message"], "Resposta simulada.")
        history = [{"role": "user", "content": "Desenhe um coração em texto."},
                   {"role": "assistant", "content": render_drawing(Drawing("coracao"))},
                   {"role": "user", "content": "Outro assunto sem resposta"}]
        self.assertNotEqual(analyze_question("eu falei um coração", history).intent, "text_art_revision")

    def test_compositional_request_language_matrix(self):
        shapes = (("um coração", "coracao"), ("um círculo", "circulo"), ("um losango", "losango"),
                  ("um triângulo", "triangulo"), ("um quadrado", "quadrado"),
                  ("um retângulo", "retangulo"), ("uma estrela", "estrela"))
        templates = (
            "desenhe {shape} {fmt}", "faça pra mim {shape} {fmt}",
            "você consegue fazer {shape} {fmt}?", "poderia me mostrar {shape} {fmt}?",
            "quero que você crie {shape} {fmt}", "gostaria que você desenhasse {shape} {fmt}",
            "dá para representar {shape} {fmt}?", "seria possível gerar {shape} {fmt}?",
            "faça {fmt} {shape} para mim",
            "tenho uma pergunta rápida: vc consegue montar {shape} {fmt}? se sim faça isso",
        )
        formats = ("em texto", "em ASCII", "em formato de texto", "com caracteres ASCII")
        courtesy = ("{}", "por favor, {}", "{} pf", "agora, {} por gentileza")
        tested = set()
        for target, shape in shapes:
            for template in templates:
                for fmt in formats:
                    for wrapping in courtesy:
                        question = wrapping.format(template.format(shape=target, fmt=fmt))
                        with self.subTest(question=question):
                            self.assertNotIn(question, tested)
                            tested.add(question)
                            self.assertEqual(parse_drawing(question), Drawing(shape))
                            analysis = analyze_question(question)
                            self.assertEqual(analysis.intent, "text_art")
                            self.assertFalse(analysis.requires_web_search)
                            self.assertFalse(analysis.requires_current_information)
        self.assertEqual(len(tested), 1120)

    def test_independent_natural_language_requests_and_parameters(self):
        # Distinct constructions, not an extension of the Cartesian matrix.
        cases = (
            ("Um coração em texto, por favor.", Drawing("coracao")),
            ("Me desenha um coração com asteriscos.", Drawing("coracao")),
            ("Eu gostaria que você criasse uma estrela de texto.", Drawing("estrela")),
            ("Se possível, faz um losango em texto com 11 linhas pf.",
             Drawing("losango", 11, explicit_rows=True)),
            ("Poderia gerar um retângulo usando apenas asteriscos, sem preenchimento?",
             Drawing("retangulo", outline=True, explicit_style=True)),
            ("Faça um desenho em formato de texto de um coração na cor azul.",
             Drawing("coracao", color="blue")),
            ("Queria que me mostrasse um quadrado em ASCII com 17 linhas, em contorno e em verde.",
             Drawing("quadrado", 17, True, True, True, "green")),
            ("Dá pra criar um círculo em texto? Se sim, desenhe para mim, pf.",
             Drawing("circulo")),
        )
        for question, expected in cases:
            with self.subTest(question=question):
                self.assertEqual(parse_drawing(question), expected)
                result, qwen, web = self.send(question)
                self.assertEqual((qwen, web), (0, 0))
                self.assertEqual(result["assistant_message"], render_drawing(expected))

    def test_confusable_language_does_not_drop_other_requirements(self):
        targets = ("um coração", "um círculo", "um losango", "um triângulo",
                   "um quadrado", "um retângulo", "uma estrela")
        templates = (
            "não desenhe {shape} em texto", "explique como desenhar {shape} em ASCII",
            "pesquise {shape} em texto", "desenhe {shape} em texto usando o símbolo #",
            "desenhe {shape} em texto e explique o significado", "desenhe {shape} em uma foto",
            "vc consegue desenhar {shape} em texto? se sim escreva uma história",
            "traduza: desenhe {shape} em texto",
            "desenhe {shape} em texto com 99 linhas",
            "faça {shape} em texto e um cachorro",
            "escreva o nome de {shape} em texto",
            "```text\ndesenhe {shape} em texto\n```",
        )
        for shape in targets:
            for template in templates:
                question = template.format(shape=shape)
                with self.subTest(question=question):
                    self.assertIsNone(parse_drawing(question))
                    self.assertNotEqual(analyze_question(question).intent, "text_art")

    def test_prose_requests_do_not_receive_art_guidance(self):
        for question in ("Mostre uma receita em texto.", "Um resumo em formato de texto, por favor.",
                         "Crie uma explicação em texto.", "Mostre uma tabela em texto."):
            with self.subTest(question=question):
                self.assertFalse(is_text_art_request(question))
                self.assertIsNone(parse_drawing(question))
                analysis = analyze_question(question)
                self.assertFalse(any("arte em texto" in item for item in analysis.guidance))

    def test_actual_search_and_current_data_remain_eligible(self):
        for question in ("Pesquise exemplos de arte ASCII.", "Qual a previsão do tempo agora?",
                         "Desenhe um gráfico em texto com a cotação atual do dólar hoje."):
            analysis = analyze_question(question)
            self.assertEqual(choose_research(provider="local", operation_mode="hybrid",
                                            analysis=analysis, literal_reply=False), ResearchAction.WEB,
                             question)


if __name__ == "__main__":
    unittest.main()
