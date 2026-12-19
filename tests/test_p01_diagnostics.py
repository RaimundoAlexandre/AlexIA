"""Ensaio reduzido: pipeline real, transporte/tokenizador simulados."""
from contextlib import redirect_stdout
from datetime import date
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from scripts import validate_answers as validation
from backend.providers import local
from backend.memory import sinapse


class P01DiagnosticsTests(TestCase):
    def test_retries_tokens_partials_and_missing_data(self):
        common = {"sinapse": True, "feedback": False, "lessons": []}
        rows = [
            dict(common, seconds=1.0, qwen_attempts=2, attempts=[
                {"prepared": True, "delivery": "parcial", "usage": [
                    {"prompt_tokens": 100, "completion_tokens": 20},
                    {"prompt_tokens": 110, "completion_tokens": 30},
                ]}]),
            dict(common, seconds=3.0, qwen_attempts=0, attempts=[]),
        ]
        metric, = validation.integration_metrics(rows)
        self.assertEqual(metric["generations"], 1)
        self.assertEqual(metric["qwen_attempts"], 2)
        self.assertEqual((metric["prompt_tokens"], metric["completion_tokens"]), (210, 50))
        self.assertEqual((metric["partial"], metric["unknown"]), (1, 0))
        self.assertEqual((metric["median_seconds"], metric["p95_seconds"]), (2.0, 3.0))
        rows[0]["attempts"][0]["usage"][0]["completion_tokens"] = None
        metric, = validation.integration_metrics(rows)
        self.assertEqual(metric["prompt_tokens"], 210)
        self.assertIsNone(metric["completion_tokens"])
        rows[0]["qwen_attempts"] = 3  # One request failed before usage was emitted.
        metric, = validation.integration_metrics(rows)
        self.assertIsNone(metric["prompt_tokens"])
        rows[0]["qwen_attempts"] = None
        metric, = validation.integration_metrics(rows)
        self.assertIsNone(metric["qwen_attempts"])

    def test_paired_pipeline_counts_internal_retry_and_isolates_knowledge(self):
        packets = []
        def completion(request, timeout):
            self.assertTrue(request.full_url.endswith("/v1/chat/completions"))
            packets.append(json.loads(request.data))
            # First request intentionally needs a retry; all usage is synthetic.
            return io.BytesIO(json.dumps({
                "choices": [{"message": {"content": "Resposta simulada."},
                             "finish_reason": "length" if len(packets) == 1 else "stop"}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 20},
            }).encode())

        with (TemporaryDirectory() as folder, redirect_stdout(io.StringIO()),
              patch.object(validation.database, "DB_PATH", Path(folder) / "personal.sqlite3"),
              patch.object(sinapse, "REVISION_STORE", Path(folder) / "personal-knowledge"),
              patch.object(sinapse, "date", wraps=date) as clock,
              patch.object(local, "ensure_local_server"),
              patch.object(local, "load_local_config", return_value=dict(local._DEFAULTS)),
              patch.object(local, "_count_prompt_tokens", return_value=800),
              patch.object(local.urllib.request, "urlopen", side_effect=completion)):
            clock.today.return_value = date(2026, 12, 19)
            rows = validation.compare_integration(local.generate_reply, modes=validation.P01_MODES)
            self.assertFalse(validation.database.DB_PATH.exists())
            self.assertFalse(sinapse.REVISION_STORE.exists())

        self.assertEqual(len(rows), 16)
        self.assertTrue(all(not row["feedback"] and not row["lessons"] for row in rows))
        self.assertEqual(sum(row["qwen_attempts"] for row in rows), len(packets))
        self.assertEqual(len(packets), 15)
        self.assertEqual(rows[0]["qwen_attempts"], 2)
        self.assertEqual(len(rows[0]["attempts"]), 1)
        self.assertEqual(validation._total_tokens(rows[0], "prompt_tokens"), 200)
        self.assertEqual(validation._total_tokens(rows[0], "completion_tokens"), 40)
        self.assertEqual(sum(row["qwen_attempts"] == 0 for row in rows), 2)
        for first, second in zip(rows[::2], rows[1::2]):
            self.assertEqual(first["case"], second["case"])
            self.assertEqual(first["seed"], second["seed"])
            self.assertNotEqual(first["sinapse"], second["sinapse"])
        report = validation.format_integration_report(rows, p01=True)
        self.assertIn("Dois braços", report)
        self.assertIn("Tentativas Qwen: 2; tokens prompt: 200; tokens saída: 40", report)
        self.assertIn("notas preparadas=programacao/", report)
        self.assertIn("Sem chamada ao modelo.", report)

    def test_p01_reports_rejected_prompt_and_finishes_remaining_pairs(self):
        def count(messages, port):
            # Simulates insufficient prompt capacity for one case only.
            return 4096 if "qualquer um deles" in messages[-1]["content"] else 800

        response = json.dumps({"choices": [
            {"message": {"content": "Resposta simulada."}, "finish_reason": "stop"}
        ]}).encode()
        with (redirect_stdout(io.StringIO()),
              patch.object(sinapse, "date", wraps=date) as clock,
              patch.object(local, "ensure_local_server"),
              patch.object(local, "load_local_config", return_value=dict(local._DEFAULTS)),
              patch.object(local, "_count_prompt_tokens", side_effect=count),
              patch.object(local.urllib.request, "urlopen", side_effect=lambda *a, **k: io.BytesIO(response)) as transport):
            clock.today.return_value = date(2026, 12, 19)
            rows = validation.compare_integration(local.generate_reply, modes=validation.P01_MODES)
        self.assertEqual(len(rows), 16)
        failures = [row for row in rows if row["problem"]]
        self.assertEqual(len(failures), 2)
        self.assertTrue(all(row["case"] == 6 and row["problem"] == "PromptBudgetError"
                            and row["qwen_attempts"] == 0 and not row["answer"] for row in failures))
        self.assertEqual(sum(row["qwen_attempts"] for row in rows), transport.call_count)
        self.assertTrue(all(metric["failed"] == 1 for metric in validation.integration_metrics(rows)))
        self.assertIn("Sem resposta: orçamento de contexto excedido",
                      validation.format_integration_report(rows, p01=True))


    def test_retest_keeps_original_case_ids_seeds_and_pair_order(self):
        response = json.dumps({"choices": [
            {"message": {"content": "Resposta simulada."}, "finish_reason": "stop"}
        ]}).encode()
        with (redirect_stdout(io.StringIO()),
              patch.object(sinapse, "date", wraps=date) as clock,
              patch.object(local, "ensure_local_server"),
              patch.object(local, "load_local_config", return_value=dict(local._DEFAULTS)),
              patch.object(local, "_count_prompt_tokens", return_value=800),
              patch.object(local.urllib.request, "urlopen", side_effect=lambda *a, **k: io.BytesIO(response)) as transport):
            clock.today.return_value = date(2026, 12, 19)
            rows = validation.compare_integration(local.generate_reply, modes=validation.P01_MODES, retest=True)
        self.assertEqual(len(rows), 10)
        self.assertEqual(transport.call_count, 9)
        self.assertEqual([r["case"] for r in rows], [3, 3, 5, 5, 6, 6, 7, 7, 8, 8])
        for first, second in zip(rows[::2], rows[1::2]):
            self.assertEqual(first["seed"], 9320 + first["case"])
            self.assertEqual(first["seed"], second["seed"])
            self.assertEqual(first["sinapse"], first["case"] % 2 == 0)
            self.assertNotEqual(first["sinapse"], second["sinapse"])
        direct, = [r for r in rows if r["source"] == "sinapse"]
        self.assertEqual(direct["case"], 3)
        self.assertIn("**1** a `COUNT(email)`", direct["answer"])
