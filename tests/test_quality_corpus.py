"""Cem mensagens pelo pipeline real; somente a geração neural é simulada."""
from contextlib import ExitStack
from datetime import date
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from offline_routes import OfflineRouteTestCase
from backend.api import routes
from backend.core import database
from backend.memory import sinapse
from scripts.quality_cases import GROUPS
from scripts.validate_answers import integration_metrics, seed_feedback


# Resultados exatos, avaliados apenas quando o especialista resolve a tarefa.
DIRECT = {
    8: ("**3 linhas**", "**2 valores**"), 14: ("**8**",), 15: ("**9**",),
    16: ("**7**",), 21: ("6144 MiB",), 22: ("6000 MB",),
    51: ("**15**",), 52: ("outro cateto",), 53: ("**7**",),
    61: ("[2, 5, 8]",), 62: ("[8, 6, 4, 2]",), 63: ("ValueError",),
}


class QualityCorpusTests(OfflineRouteTestCase):
    def test_integration_metrics_separate_unknown_delivery_from_omission(self):
        common = {"sinapse": True, "feedback": True, "lessons": []}
        rows = [
            dict(common, seconds=1.0, attempts=[{"prepared": True, "delivery": "enviada"}]),
            dict(common, seconds=3.0, attempts=[{"prepared": True, "delivery": "omitida"}]),
            dict(common, seconds=2.0, attempts=[{"prepared": True, "delivery": None}]),
            dict(common, seconds=0.1, attempts=[]),
            dict(common, seconds=4.0, lessons=["regra"], attempts=[{"prepared": False, "delivery": None}]),
        ]
        metric, = integration_metrics(rows)
        self.assertEqual(metric["cases"], 5)
        self.assertEqual(metric["median_seconds"], 2.0)
        self.assertEqual(metric["generations"], 4)
        self.assertEqual(metric["prepared"], 3)
        self.assertEqual((metric["delivered"], metric["omitted"], metric["unknown"]), (1, 1, 1))
        self.assertEqual(metric["with_lessons"], 1)
        self.assertEqual(metric["direct"], 1)

    def test_corpus_has_100_distinct_messages(self):
        questions = [case[0] for _, group in GROUPS for case in group]
        self.assertEqual(len(questions), 100)
        self.assertEqual(len(set(questions)), 100)
        self.assertTrue(all(len(group) == 10 for _, group in GROUPS))

    def test_pipeline_100_messages(self):
        with TemporaryDirectory() as folder, ExitStack() as stack:
            path = Path(folder) / "quality.sqlite3"
            database.initialize_database(path)
            stack.enter_context(patch.object(routes, "connect", partial(database.connect, path)))
            stack.enter_context(patch.object(sinapse, "INDEXES", Path(folder) / "indices"))
            stack.callback(sinapse._prepare.cache_clear)
            clock = stack.enter_context(patch.object(sinapse, "date", wraps=date))
            clock.today.return_value = date(2026, 12, 17)
            research = stack.enter_context(patch.object(routes, "execute_research",
                side_effect=AssertionError("Ensaio local não pode pesquisar.")))
            model = stack.enter_context(patch.object(routes, "generate_local_reply",
                return_value="Resposta simulada; qualidade semântica não avaliada."))
            # The runtime is not required by this pipeline test. The own-model
            # question must report the verified local status, not call the model.
            path_model = r"C:\Teste AlexIA\Modelos\Qwen3-8B-Q4_K_M.gguf"
            status = stack.enter_context(patch.object(routes, "get_local_status", return_value={
                "model_path": path_model, "loaded_model_path": path_model,
                "model_loaded": True, "server_ready": True, "model_matches_config": True,
                "model_file_exists": True,
            }))
            seed_feedback()
            routes.update_config(routes.ConfigInput(
                mode="local", provider="local", feedback_learning_enabled=True, sinapse_enabled=True
            ))
            n = 0
            for label, group in GROUPS:
                cid = routes.create_conversation()["conversation"]["id"]
                for position, case in enumerate(group):
                    n += 1
                    question, criterion, *tags = case
                    with self.subTest(case=n, group=label, question=question):
                        model.reset_mock()
                        result = routes.send_message(cid, routes.MessageInput(content=question))
                        self.assertEqual(result["user_message"], question)
                        self.assertTrue(result["assistant_message"].strip())
                        self.assertIn(result["source"], ("local", "application", "sinapse"))
                        self.assertIsNone(result["research_metadata"])
                        if result["source"] == "local":
                            model.assert_called_once()
                            prompt = model.call_args.args[0]
                            self.assertTrue(prompt[-1]["content"].startswith(question + "\n"))
                            self.assertIn(prompt[-1]["content"].splitlines()[-1], ("/think", "/no_think"))
                            if "greeting" in tags:
                                self.assertEqual(len(prompt), 1)
                                self.assertIn("Retribua apenas a saudação", model.call_args.kwargs["memory_context"])
                                self.assertNotIn("feedback_delivery", model.call_args.kwargs)
                            if "followup" in tags:
                                self.assertIn(group[position-1][0], [m["content"] for m in prompt[:-1]])
                        else:
                            model.assert_not_called()
                        if n in DIRECT:
                            self.assertEqual(result["source"], "sinapse")
                            for fragment in DIRECT[n]:
                                self.assertIn(fragment, result["assistant_message"])
                        if n not in DIRECT:
                            self.assertEqual(result["source"], "application" if n in (72, 73) else "local")
                        if n == 72:
                            self.assertIn("`Qwen3-8B-Q4_K_M.gguf`", result["assistant_message"])
                            self.assertNotIn(path_model, result["assistant_message"])
                            status.assert_called_once()
                        with routes.connect() as db:
                            saved = db.execute("SELECT role,content FROM messages WHERE conversation_id=? ORDER BY id", (cid,)).fetchall()
                            self.assertEqual(len(saved), (position+1)*2)
                            self.assertEqual(tuple(saved[-2]), ("user", question))
                            self.assertEqual(tuple(saved[-1]), ("assistant", result["assistant_message"]))
                print(f"Corpus: {n}/100 mensagens processadas pelo backend ({label}).", flush=True)
            research.assert_not_called()
            with routes.connect() as db:
                self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
                self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
