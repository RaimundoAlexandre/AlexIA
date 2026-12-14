import unittest

from backend.system.resource_policy import (
    effective_thread_count,
    evaluate_resource_reserve,
)


class ResourcePolicyTests(unittest.TestCase):
    def _snapshot(self, *, cpu=25, available_ram=9000, free_vram=6000):
        return {
            "cpu": {"usage_percent": cpu, "logical_cores": 12},
            "memory": {"total_mb": 16000, "available_mb": available_ram},
            "gpu": {
                "name": "NVIDIA GeForce RTX 3070 Ti",
                "memory_total_mb": 8192,
                "memory_free_mb": free_vram,
                "available": True,
            },
        }

    def test_auto_threads_reserve_at_least_thirty_percent_of_logical_capacity(self):
        self.assertEqual(effective_thread_count(0, 12), 8)

    def test_manual_threads_are_capped_by_system_reserve(self):
        self.assertEqual(effective_thread_count(12, 12), 8)
        self.assertEqual(effective_thread_count(4, 12), 4)

    def test_start_is_allowed_when_cpu_ram_and_vram_reserves_are_available(self):
        result = evaluate_resource_reserve(self._snapshot())
        self.assertTrue(result["allowed"])
        self.assertEqual(result["reserve_percent"], 30)

    def test_start_is_blocked_when_ram_or_vram_would_break_reserve(self):
        result = evaluate_resource_reserve(
            self._snapshot(available_ram=4000, free_vram=2000),
            check_cpu_load=False,
        )
        self.assertFalse(result["allowed"])
        self.assertEqual(len(result["blockers"]), 2)

    def test_start_is_blocked_when_cpu_is_already_above_seventy_percent(self):
        result = evaluate_resource_reserve(self._snapshot(cpu=75))
        self.assertFalse(result["allowed"])
        self.assertIn("CPU", result["blockers"][0])

    def test_gpu_mode_is_blocked_when_vram_cannot_be_monitored(self):
        snapshot = self._snapshot()
        snapshot["gpu"] = None
        result = evaluate_resource_reserve(snapshot, require_gpu_monitoring=True)
        self.assertFalse(result["allowed"])
        self.assertTrue(any("VRAM" in item for item in result["blockers"]))

    def test_cpu_only_mode_does_not_invent_vram_measurements(self):
        snapshot = self._snapshot()
        snapshot["gpu"] = None
        result = evaluate_resource_reserve(snapshot)
        self.assertTrue(result["allowed"])
        self.assertIsNone(result["checks"]["vram"]["ok"])


if __name__ == "__main__":
    unittest.main()
