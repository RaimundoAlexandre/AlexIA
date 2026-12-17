from contextlib import redirect_stdout
from datetime import date
import io
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

from scripts import benchmark_sinapse_hardware as hw


class MeasurementTests(unittest.TestCase):
    def test_no_gpu_is_unknown_not_zero(self):
        with patch.object(hw, "_read_gpu_metrics", return_value=None):
            result = hw.peaks([hw.sample()])
        self.assertIsNone(result["min_gpu_free_mib"])
        self.assertIsNone(result["max_gpu_used_mib"])

    def test_two_orders_and_fixed_prompts_without_model(self):
        calls = []
        def fake(history, **kwargs):
            calls.append(bool(kwargs["local_evidence"]))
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
        self.assertEqual(sum(calls), 8)
        self.assertNotEqual(rows[0]["enabled"], rows[10]["enabled"])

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

    def test_existing_listener_is_preserved(self):
        with patch.object(hw.socket, "socket") as socket, patch.object(hw.local, "stop_local_server") as stop:
            socket.return_value.__enter__.return_value.connect_ex.return_value = 0
            with self.assertRaises(RuntimeError):
                hw.measure(1)
            stop.assert_not_called()
