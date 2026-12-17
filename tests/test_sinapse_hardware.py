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

    def test_existing_listener_is_preserved(self):
        with patch.object(hw.socket, "socket") as socket, patch.object(hw.local, "stop_local_server") as stop:
            socket.return_value.__enter__.return_value.connect_ex.return_value = 0
            with self.assertRaises(RuntimeError):
                hw.measure(1)
            stop.assert_not_called()
