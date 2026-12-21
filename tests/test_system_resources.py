import subprocess
import threading
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from offline_routes import OfflineRouteTestCase
from backend.api import routes
from backend.system import resources


class SystemResourceTests(OfflineRouteTestCase):
    def setUp(self):
        self.cache_patch = patch.object(
            resources,
            "_resource_cache",
            resources._ResourceSnapshotCache(ttl_seconds=resources.RESOURCE_CACHE_TTL_SECONDS),
        )
        self.cache_patch.start()
        self.addCleanup(self.cache_patch.stop)
        resources._system_identity.cache_clear()
        self.addCleanup(resources._system_identity.cache_clear)


    def test_cache_ttl_is_shorter_than_dashboard_refresh_interval(self):
        # The frontend refreshes the resource panel every 5 seconds.
        self.assertLess(resources.RESOURCE_CACHE_TTL_SECONDS, 5.0)

    def test_resource_snapshot_reports_cpu_and_memory(self):
        memory = SimpleNamespace(
            total=16 * 1024**3,
            available=8 * 1024**3,
            percent=50.0,
        )
        with patch.object(resources.psutil, "virtual_memory", return_value=memory), \
             patch.object(resources.psutil, "cpu_percent", return_value=23.4) as cpu_percent, \
             patch.object(resources.psutil, "cpu_count", side_effect=[12, 6]), \
             patch.object(resources.platform, "system", return_value="Windows"), \
             patch.object(resources.platform, "version", return_value="10.0.22621"), \
             patch.object(resources.platform, "machine", return_value="AMD64"), \
             patch.object(resources, "_read_cpu_model", return_value="AMD Ryzen 5 5500"), \
             patch.object(resources, "_read_gpu_metrics", return_value=None):
            snapshot = resources.get_system_resources()

        cpu_percent.assert_called_once_with(interval=None)
        self.assertEqual(snapshot["cpu"]["usage_percent"], 23.4)
        self.assertEqual(snapshot["cpu"]["logical_cores"], 12)
        self.assertEqual(snapshot["cpu"]["physical_cores"], 6)
        self.assertEqual(snapshot["memory"]["available_mb"], 8192)
        self.assertEqual(snapshot["memory"]["used_percent"], 50.0)
        self.assertEqual(snapshot["system"]["operating_system"], "Windows")
        self.assertEqual(snapshot["system"]["operating_system_version"], "10.0.22621")
        self.assertEqual(snapshot["system"]["machine"], "AMD64")
        self.assertEqual(snapshot["system"]["cpu_model"], "AMD Ryzen 5 5500")
        self.assertIsNone(snapshot["gpu"])
        self.assertFalse(snapshot["monitoring"]["gpu"])


    def test_static_identity_reused_but_dynamic_usage_refreshed(self):
        memory = SimpleNamespace(total=16 * 1024**3, available=8 * 1024**3, percent=50.0)
        with patch.object(resources.psutil, "virtual_memory", return_value=memory) as ram, \
             patch.object(resources.psutil, "cpu_percent", side_effect=[12.0, 30.0]), \
             patch.object(resources, "_read_gpu_metrics", return_value=None) as gpu, \
             patch.object(resources, "_read_cpu_model", return_value="CPU") as identity:
            first = resources.get_system_resources(force_refresh=True)
            second = resources.get_system_resources(force_refresh=True)
        self.assertEqual(first["cpu"]["usage_percent"], 12.0)
        self.assertEqual(second["cpu"]["usage_percent"], 30.0)
        self.assertEqual(first["system"], second["system"])
        identity.assert_called_once_with()
        self.assertEqual(ram.call_count, 2)
        self.assertEqual(gpu.call_count, 2)

    def test_cpu_model_detection_uses_windows_registry_and_normalizes_name(self):
        import sys
        from unittest.mock import MagicMock

        winreg = MagicMock()
        winreg.HKEY_LOCAL_MACHINE = object()
        winreg.QueryValueEx.return_value = ("  AMD   Ryzen 5 5500  ", 1)
        winreg.OpenKey.return_value.__enter__.return_value = object()

        with patch.dict(sys.modules, {"winreg": winreg}):
            model = resources._read_cpu_model()

        self.assertEqual(model, "AMD Ryzen 5 5500")
        winreg.OpenKey.assert_called_once_with(
            winreg.HKEY_LOCAL_MACHINE,
            r"HARDWARE\DESCRIPTION\System\CentralProcessor\0",
        )
        winreg.QueryValueEx.assert_called_once_with(
            winreg.OpenKey.return_value.__enter__.return_value,
            "ProcessorNameString",
        )

    def test_cpu_model_detection_falls_back_to_platform_processor(self):
        import sys

        with patch.dict(sys.modules, {"winreg": None}), \
             patch.object(resources.platform, "processor", return_value="Generic CPU"):
            self.assertEqual(resources._read_cpu_model(), "Generic CPU")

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
        with patch.object(resources.shutil, "which", return_value="nvidia-smi"), \
             patch.object(
                 resources.subprocess,
                 "run",
                 side_effect=subprocess.TimeoutExpired("nvidia-smi", 3),
             ):
            self.assertIsNone(resources._read_gpu_metrics())

    def test_recent_snapshot_is_reused_without_collecting_again(self):
        cache = resources._ResourceSnapshotCache(ttl_seconds=6)
        collector = Mock(return_value={"memory": {"available_mb": 5000}})

        first = cache.get(collector)
        second = cache.get(collector)

        self.assertEqual(first, second)
        collector.assert_called_once_with()

    def test_expired_snapshot_is_collected_again(self):
        current_time = [100.0]
        cache = resources._ResourceSnapshotCache(
            ttl_seconds=resources.RESOURCE_CACHE_TTL_SECONDS,
            clock=lambda: current_time[0],
        )
        collector = Mock(side_effect=[
            {"cpu": {"usage_percent": 10}},
            {"cpu": {"usage_percent": 35}},
        ])

        first = cache.get(collector)
        current_time[0] += resources.RESOURCE_CACHE_TTL_SECONDS + 0.1
        second = cache.get(collector)

        self.assertEqual(first["cpu"]["usage_percent"], 10)
        self.assertEqual(second["cpu"]["usage_percent"], 35)
        self.assertEqual(collector.call_count, 2)

    def test_force_refresh_bypasses_a_valid_snapshot(self):
        cache = resources._ResourceSnapshotCache(ttl_seconds=60)
        collector = Mock(side_effect=[
            {"memory": {"available_mb": 6000}},
            {"memory": {"available_mb": 4500}},
        ])

        first = cache.get(collector)
        second = cache.get(collector, force_refresh=True)

        self.assertEqual(first["memory"]["available_mb"], 6000)
        self.assertEqual(second["memory"]["available_mb"], 4500)
        self.assertEqual(collector.call_count, 2)

    def test_returned_snapshot_cannot_mutate_the_shared_cache(self):
        cache = resources._ResourceSnapshotCache(ttl_seconds=60)
        collector = Mock(return_value={"memory": {"available_mb": 7000}})

        first = cache.get(collector)
        first["memory"]["available_mb"] = 1
        second = cache.get(collector)

        self.assertEqual(second["memory"]["available_mb"], 7000)
        collector.assert_called_once_with()

    def test_simultaneous_requests_share_one_refresh(self):
        cache = resources._ResourceSnapshotCache(ttl_seconds=60)
        collector = Mock(side_effect=lambda: (
            time.sleep(0.03) or {"cpu": {"usage_percent": 12}}
        ))
        results = []
        threads = [
            threading.Thread(target=lambda: results.append(cache.get(collector)))
            for _ in range(5)
        ]

        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=1)

        self.assertEqual(len(results), 5)
        self.assertTrue(all(item == results[0] for item in results))
        collector.assert_called_once_with()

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
