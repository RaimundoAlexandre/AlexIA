import unittest
from types import SimpleNamespace
from unittest.mock import patch

from backend.api import routes
from backend.system import resources


class SystemResourceTests(unittest.TestCase):
    def test_resource_snapshot_reports_cpu_and_memory(self):
        memory = SimpleNamespace(
            total=16 * 1024**3,
            available=8 * 1024**3,
            percent=50.0,
        )
        with patch.object(resources.psutil, "virtual_memory", return_value=memory), \
             patch.object(resources.psutil, "cpu_percent", return_value=23.4), \
             patch.object(resources.psutil, "cpu_count", side_effect=[12, 6]), \
             patch.object(resources, "_read_gpu_metrics", return_value=None):
            snapshot = resources.get_system_resources()

        self.assertEqual(snapshot["cpu"]["usage_percent"], 23.4)
        self.assertEqual(snapshot["cpu"]["logical_cores"], 12)
        self.assertEqual(snapshot["cpu"]["physical_cores"], 6)
        self.assertEqual(snapshot["memory"]["available_mb"], 8192)
        self.assertEqual(snapshot["memory"]["used_percent"], 50.0)
        self.assertIsNone(snapshot["gpu"])
        self.assertFalse(snapshot["monitoring"]["gpu"])

    def test_gpu_metrics_are_parsed_from_nvidia_smi(self):
        completed = SimpleNamespace(
            stdout="NVIDIA GeForce RTX 3070 Ti, 8192, 5100, 3092, 42\n",
        )
        with patch.object(resources.shutil, "which", return_value="nvidia-smi"), \
             patch.object(resources.subprocess, "run", return_value=completed):
            gpu = resources._read_gpu_metrics()

        self.assertEqual(gpu["name"], "NVIDIA GeForce RTX 3070 Ti")
        self.assertEqual(gpu["memory_total_mb"], 8192)
        self.assertEqual(gpu["memory_used_mb"], 5100)
        self.assertEqual(gpu["memory_free_mb"], 3092)
        self.assertEqual(gpu["utilization_percent"], 42)
        self.assertTrue(gpu["available"])

    def test_gpu_monitoring_is_optional_when_nvidia_smi_is_missing(self):
        with patch.object(resources.shutil, "which", return_value=None):
            self.assertIsNone(resources._read_gpu_metrics())

    def test_gpu_monitoring_fails_safely_when_command_fails(self):
        import subprocess

        with patch.object(resources.shutil, "which", return_value="nvidia-smi"), \
             patch.object(
                 resources.subprocess,
                 "run",
                 side_effect=subprocess.TimeoutExpired("nvidia-smi", 3),
             ):
            self.assertIsNone(resources._read_gpu_metrics())

    def test_system_resource_api_returns_snapshot(self):
        expected = {
            "cpu": {"usage_percent": 10.0},
            "memory": {"used_percent": 40.0},
            "gpu": None,
            "monitoring": {"cpu": True, "memory": True, "gpu": False},
        }
        with patch.object(routes, "get_system_resources", return_value=expected):
            self.assertEqual(routes.system_resources(), expected)


if __name__ == "__main__":
    unittest.main()
