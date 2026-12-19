from contextlib import redirect_stdout
from datetime import date
import io
import json
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

from scripts import benchmark_sinapse_hardware as hw
from scripts import validate_answers as validation


class MeasurementTests(unittest.TestCase):
    def test_no_gpu_is_unknown_not_zero(self):
        with patch.object(hw, "_read_gpu_metrics", return_value=None):
            result = hw.peaks([hw.sample()])
        self.assertIsNone(result["min_gpu_free_mib"])
        self.assertIsNone(result["max_gpu_used_mib"])

    def test_two_orders_and_fixed_prompts_without_model(self):
        calls = []
        def fake(history, **kwargs):
            calls.append((bool(kwargs["local_evidence"]), kwargs["sampling_seed"]))
            return "Ok"
        with (tempfile.TemporaryDirectory() as folder, redirect_stdout(io.StringIO()),
              patch.object(hw.sinapse, "date", wraps=date) as clock,
              patch.object(hw.sinapse, "INDEXES", Path(folder)),
              patch.object(hw, "_read_gpu_metrics", return_value=None)):
            clock.today.return_value = date(2026, 12, 17)
            rows = hw.run_pair_test(fake, 2)
        self.assertEqual(len(rows), 20)
        self.assertEqual(sum(r["direct"] for r in rows), 2)
        self.assertEqual(len(calls), 18)
        self.assertEqual(sum(evidence for evidence, _ in calls), 8)
        self.assertEqual([seed for _, seed in calls],
                         [row["seed"] for row in rows if not row["direct"]])
        for i in range(0, len(rows), 2):
            first, second = rows[i:i + 2]
            self.assertEqual(first["question"], second["question"])
            self.assertEqual(first["seed"], second["seed"])
            self.assertNotEqual(first["enabled"], second["enabled"])
            for row in (first, second):
                self.assertEqual(row["chars"], len(row["answer"]))
                if not row["direct"]:
                    self.assertEqual(row["answer"], "Ok")
                else:
                    self.assertNotEqual(row["answer"], "Ok")
        self.assertEqual(len({row["seed"] for row in rows}), 10)
        self.assertNotEqual(rows[0]["enabled"], rows[10]["enabled"])

    def test_independent_sinapse_quality_suite_reports_selection_not_semantic_score(self):
        calls = []
        def fake(history, **kwargs):
            calls.append((history, kwargs))
            return "Resposta simulada."
        with (redirect_stdout(io.StringIO()),
              patch.object(hw.sinapse, "date", wraps=date) as clock):
            clock.today.return_value = date(2026, 12, 17)
            rows = validation.compare_sinapse(fake)
        self.assertEqual(len(rows), 24)
        self.assertEqual(sum(r["direct"] for r in rows), 4)
        self.assertEqual(len(calls), 20)
        for i in range(0, len(rows), 2):
            first, second = rows[i:i+2]
            self.assertEqual(first["question"], second["question"])
            self.assertEqual(first["seed"], second["seed"])
            self.assertNotEqual(first["enabled"], second["enabled"])
            off = first if not first["enabled"] else second
            self.assertFalse(off["prepared_evidence"])
            self.assertFalse(off["direct"])
        report = validation.format_sinapse_report(rows)
        self.assertIn("Correspondência de seleção e modo: 12/12 casos.", report)
        self.assertIn("não mede a precisão semântica", report)
        self.assertEqual(len({r["question"] for r in rows}), 12)

    def test_reserve_preserves_unknowns_and_reports_pressure(self):
        rows = [{"min_host_available_mib": 3000, "min_gpu_free_mib": None}]
        result = hw.reserve(rows, 16000, 8000)
        self.assertTrue(result["ram_below_target"])
        self.assertIsNone(result["vram_below_target"])
        rows[0].update(min_gpu_free_mib=1600)
        self.assertFalse(hw.reserve(rows, 16000, 8000)["vram_below_target"])
        self.assertIsNone(hw.reserve(rows, 16000, None)["vram_below_target"])

    def test_installation_includes_model_and_respects_free_space_margin(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(hw.shutil, "disk_usage") as disk:
            root = Path(folder)
            (root / "Modelos").mkdir()
            (root / "Modelos/model.gguf").write_bytes(b"test")
            (root / "app").write_bytes(b"1")
            disk.return_value.free = 17_999_999_999
            result = hw.storage(root)
            self.assertEqual(result["installation_bytes"], 5)
            self.assertTrue(result["within_budget"])
            self.assertFalse(result["drive_reserve_ok"])
            disk.return_value.free += 1
            self.assertTrue(hw.storage(root)["drive_reserve_ok"])

    def test_skipped_storage_is_not_considered_within_budget(self):
        with patch.object(hw.os, "scandir", side_effect=OSError):
            result = hw.storage(Path.cwd())
        self.assertIsNone(result["within_budget"])

    def test_quality_pairs_use_separate_chats_and_matched_seeds(self):
        packets = []

        def completion(request, timeout):
            self.assertTrue(request.full_url.endswith("/v1/chat/completions"))
            packets.append(json.loads(request.data))
            return io.BytesIO(json.dumps({"choices": [{
                "message": {"content": f"Resposta de teste {len(packets)}."}, "finish_reason": "stop"
            }]}).encode())

        with (tempfile.TemporaryDirectory() as folder, redirect_stdout(io.StringIO()),
              patch.object(validation.database, "DB_PATH", Path(folder) / "real.sqlite3"),
              patch.object(hw.local, "ensure_local_server"),
              patch.object(hw.local, "load_local_config", return_value=dict(hw.local._DEFAULTS)),
              patch.object(hw.local, "_count_prompt_tokens", return_value=800),
              patch.object(hw.local.urllib.request, "urlopen", side_effect=completion)):
            rows = validation.compare_answers(hw.local.generate_reply)
            self.assertFalse(validation.database.DB_PATH.exists())

        self.assertEqual(len(rows), 8)
        self.assertEqual(len(packets), 8)
        report = validation.format_report(rows)
        previous_answers = {}
        for i, (row, payload) in enumerate(zip(rows, packets)):
            self.assertIn(row["answer"], report)
            self.assertEqual(row["seed"], payload["seed"])
            if i % 2:
                self.assertEqual(rows[i - 1]["seed"], row["seed"])
                self.assertNotEqual(rows[i - 1]["enabled"], row["enabled"])
            self.assertEqual(row["lessons"], ["global.fact_verification"] if row["enabled"] else [])
            self.assertNotIn("Resposta fictícia de teste", str(payload))
            if i in (2, 3):
                self.assertNotIn(validation.QUESTIONS[0], str(payload))
            if i in (4, 5):
                previous_answers[row["enabled"]] = row["answer"]
            if i in (6, 7):
                self.assertIn(validation.QUESTIONS[2], str(payload))
                self.assertNotIn(validation.QUESTIONS[1], str(payload))
                self.assertIn(previous_answers[row["enabled"]], str(payload))
                self.assertNotIn(previous_answers[not row["enabled"]], str(payload))

    def test_controlled_quality_pairs_keep_identical_model_history(self):
        packets = []

        def completion(request, timeout):
            self.assertTrue(request.full_url.endswith("/v1/chat/completions"))
            packets.append(json.loads(request.data))
            return io.BytesIO(json.dumps({"choices": [{
                "message": {"content": f"Resposta simulada {len(packets)}."},
                "finish_reason": "stop",
            }]}).encode())

        with (tempfile.TemporaryDirectory() as folder, redirect_stdout(io.StringIO()),
              patch.object(validation.database, "DB_PATH", Path(folder) / "real.sqlite3"),
              patch.object(hw.local, "ensure_local_server"),
              patch.object(hw.local, "load_local_config", return_value=dict(hw.local._DEFAULTS)),
              patch.object(hw.local, "_count_prompt_tokens", return_value=800),
              patch.object(hw.local.urllib.request, "urlopen", side_effect=completion)):
            rows = validation.compare_answers(hw.local.generate_reply, controlled=True)
            self.assertFalse(validation.database.DB_PATH.exists())

        self.assertEqual(len(rows), 8)
        self.assertEqual(len(packets), 8)
        for i in range(0, 8, 2):
            first, second = packets[i:i+2]
            self.assertEqual(first["seed"], second["seed"])
            history = lambda p: [m for m in p["messages"] if m["role"] != "system"]
            self.assertEqual(history(first), history(second))
            for row in rows[i:i+2]:
                self.assertTrue(row["controlled"])
                self.assertEqual(row["lessons"], ["global.fact_verification"] if row["enabled"] else [])
            if i == 6:
                self.assertIn(validation.FIXED_THERMOS_ANSWER, str(history(first)))
            else:
                self.assertNotIn("Resposta simulada", str(history(first)))
        report = validation.format_report(rows)
        self.assertIn("histórico idêntico", report)
        for criterion in validation.CRITERIA:
            self.assertIn(criterion, report)

    def test_sampling_pairs_change_only_presence_penalty_and_preserve_config(self):
        packets = []

        def completion(request, timeout):
            self.assertTrue(request.full_url.endswith("/v1/chat/completions"))
            packets.append(json.loads(request.data))
            return io.BytesIO(json.dumps({"choices": [{
                "message": {"content": f"Resposta simulada {len(packets)}."},
                "finish_reason": "stop",
            }]}).encode())

        config = dict(hw.local._DEFAULTS)
        original = config.copy()
        with (tempfile.TemporaryDirectory() as folder, redirect_stdout(io.StringIO()),
              patch.object(validation.database, "DB_PATH", Path(folder) / "real.sqlite3"),
              patch.object(hw.local, "ensure_local_server"),
              patch.object(hw.local, "load_local_config", return_value=config),
              patch.object(hw.local, "_count_prompt_tokens", return_value=800),
              patch.object(hw.local.urllib.request, "urlopen", side_effect=completion)):
            rows = validation.compare_sampling(hw.local.generate_reply)
            self.assertFalse(validation.database.DB_PATH.exists())
        self.assertEqual(config, original)
        self.assertEqual(len(rows), 24)
        self.assertEqual(len(packets), 24)
        for index in range(0, 24, 2):
            first, second = packets[index:index + 2]
            self.assertEqual({first["presence_penalty"], second["presence_penalty"]}, {0.5, 1.5})
            self.assertEqual(
                {k: v for k, v in first.items() if k != "presence_penalty"},
                {k: v for k, v in second.items() if k != "presence_penalty"},
            )
            self.assertEqual(rows[index]["seed"], rows[index + 1]["seed"])
        report = validation.format_sampling_report(rows)
        before_key, key = report.split("CHAVE DE IDENTIFICAÇÃO", 1)
        self.assertNotIn("presence_penalty=", before_key)
        self.assertEqual(key.count("presence_penalty="), 24)
        for row in rows:
            self.assertIn(row["answer"], before_key)

    def test_integration_four_conditions_use_real_routes_and_track_delivery(self):
        packets = []

        def completion(request, timeout):
            self.assertTrue(request.full_url.endswith("/v1/chat/completions"))
            packets.append(json.loads(request.data))
            return io.BytesIO(json.dumps({"choices": [{
                "message": {"content": "Resposta simulada."}, "finish_reason": "stop"
            }]}).encode())

        def count(messages, port):
            # Força descarte somente para o caso SQL com evidência preparada.
            evidence = any(m["content"].startswith("SINAPSE local.") for m in messages)
            return 4096 if evidence and "AVG" in messages[-1]["content"] else 800

        with (tempfile.TemporaryDirectory() as folder, redirect_stdout(io.StringIO()),
              patch.object(validation.database, "DB_PATH", Path(folder) / "real.sqlite3"),
              patch.object(hw.sinapse, "date", wraps=date) as clock,
              patch.object(hw.local, "ensure_local_server"),
              patch.object(hw.local, "load_local_config", return_value=dict(hw.local._DEFAULTS)),
              patch.object(hw.local, "_count_prompt_tokens", side_effect=count),
              patch.object(hw.local.urllib.request, "urlopen", side_effect=completion)):
            clock.today.return_value = date(2026, 12, 17)
            rows = validation.compare_integration(hw.local.generate_reply)
            self.assertFalse(validation.database.DB_PATH.exists())

        mode_count = len(validation.INTEGRATION_MODES)
        expected_rows = len(validation.INTEGRATION_CASES) * mode_count
        self.assertEqual(len(rows), expected_rows)
        self.assertEqual(len(packets), expected_rows - 4)  # Contagem e mediana, nos dois braços com SINAPSE.
        payloads = iter(packets)
        for i in range(0, len(rows), mode_count):
            group = rows[i:i + mode_count]
            self.assertEqual({(row["sinapse"], row["feedback"]) for row in group},
                             set(validation.INTEGRATION_MODES))
            self.assertEqual(len({row["seed"] for row in group}), 1)
            for row in group:
                if not row["feedback"]:
                    self.assertEqual(row["lessons"], [])
                if row["source"] == "sinapse":
                    self.assertEqual(row["attempts"], [])
                    self.assertEqual(row["qwen_attempts"], 0)
                    if row["case"] == 3:
                        self.assertIn("**1** a `COUNT(email)`", row["answer"])
                    continue
                payload = next(payloads)
                self.assertEqual(payload["seed"], row["seed"])
                self.assertEqual(len(row["attempts"]), 1)
                attempt = row["attempts"][0]
                delivered = any(m["content"].startswith("SINAPSE local.")
                                for m in payload["messages"])
                self.assertEqual(attempt["delivery"] == "enviada", delivered)
                if row["case"] in (1, 2, 5, 6, 7, 8) and row["sinapse"]:
                    self.assertTrue(attempt["prepared"])
                    self.assertEqual(attempt["delivery"],
                                     "omitida" if row["case"] == 2 else "enviada")
                else:
                    self.assertFalse(attempt["prepared"])
                    self.assertIsNone(attempt["delivery"])
                self.assertNotIn("Resposta fictícia de teste", str(payload))
                if row["case"] == 3:
                    self.assertIn("COUNT(email)", str(payload))
                    self.assertFalse(row["sinapse"])
                if row["case"] in (6, 8) and row["sinapse"]:
                    self.assertTrue(any("[hardware/ssd-interface," in m["content"]
                                        for m in payload["messages"]))
                if row["case"] in (5, 7) and row["sinapse"]:
                    expected = "fisica-vento" if row["case"] == 5 else "fisica-conducao"
                    self.assertTrue(any(
                        "[fisica/" + expected + "," in m["content"]
                        for m in payload["messages"]
                    ))
                if row["case"] == 6:
                    self.assertIn("SSD SATA e NVMe", str(payload))
                    self.assertNotIn("Como ordenar uma lista em Python?", str(payload))
                if row["case"] == 7:
                    self.assertNotIn("Aurora", str(payload))
                    self.assertNotIn("Escolhi SQLite como banco de dados", str(payload))
                if row["case"] == 8:
                    self.assertIn("SSD SATA e NVMe", str(payload))
                    self.assertNotIn("Por que o céu é azul?", str(payload))
        self.assertIsNone(next(payloads, None))
        report = validation.format_integration_report(rows)
        before, key = report.split("CHAVE DE IDENTIFICAÇÃO", 1)
        self.assertNotIn("feedback=", before)
        self.assertEqual(key.count("feedback="), expected_rows)
        self.assertIn("entrega=omitida", key)
        self.assertIn("entrega=enviada", key)
        self.assertIn("Sem chamada ao modelo.", key)

    def test_validation_closes_its_server_on_generation_failure(self):
        with (patch.object(validation, "check_environment"),
              patch.object(hw.local, "ensure_local_server"),
              patch.object(hw.local, "_process") as process,
              patch.object(validation, "compare_answers", side_effect=RuntimeError("falha")),
              patch.object(hw.local, "stop_local_server") as stop, redirect_stdout(io.StringIO())):
            process.poll.return_value = None
            with self.assertRaisesRegex(RuntimeError, "falha"):
                validation.main()
            stop.assert_called_once()

    def test_existing_listener_is_preserved(self):
        with patch.object(hw.socket, "socket") as socket, patch.object(hw.local, "stop_local_server") as stop:
            socket.return_value.__enter__.return_value.connect_ex.return_value = 0
            with self.assertRaises(RuntimeError):
                hw.measure(1)
            with self.assertRaises(RuntimeError):
                validation.main()
            stop.assert_not_called()
