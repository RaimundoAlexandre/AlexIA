import unittest

from backend.system.resource_policy import (
    MIN_SYSTEM_RESERVE_PERCENT,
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

    def test_system_reserve_target_is_twenty_percent(self):
        self.assertEqual(MIN_SYSTEM_RESERVE_PERCENT, 20)

    def test_auto_threads_leave_approximately_twenty_percent_logical_capacity(self):
        self.assertEqual(effective_thread_count(0, 12), 9)

    def test_manual_threads_are_capped_by_soft_system_target(self):
        self.assertEqual(effective_thread_count(12, 12), 9)
        self.assertEqual(effective_thread_count(4, 12), 4)

    def test_start_is_allowed_when_resource_targets_are_available(self):
        result = evaluate_resource_reserve(self._snapshot())
        self.assertTrue(result["allowed"])
        self.assertTrue(result["within_reserve"])
        self.assertEqual(result["reserve_percent"], 20)
        self.assertEqual(result["warnings"], [])

    def test_low_ram_or_vram_generates_warnings_but_does_not_block(self):
        result = evaluate_resource_reserve(
            self._snapshot(available_ram=3000, free_vram=1000),
            check_cpu_load=False,
        )
        self.assertTrue(result["allowed"])
        self.assertFalse(result["within_reserve"])
        self.assertEqual(len(result["warnings"]), 2)

    def test_high_cpu_load_generates_warning_but_does_not_block_start(self):
        result = evaluate_resource_reserve(self._snapshot(cpu=85))
        self.assertTrue(result["allowed"])
        self.assertFalse(result["within_reserve"])
        self.assertIn("CPU", result["warnings"][0])

    def test_gpu_mode_without_vram_monitoring_generates_warning_but_allows_attempt(self):
        snapshot = self._snapshot()
        snapshot["gpu"] = None
        result = evaluate_resource_reserve(snapshot, require_gpu_monitoring=True)
        self.assertTrue(result["allowed"])
        self.assertTrue(any("VRAM" in item for item in result["warnings"]))

    def test_cpu_only_mode_does_not_invent_vram_measurements(self):
        snapshot = self._snapshot()
        snapshot["gpu"] = None
        result = evaluate_resource_reserve(snapshot)
        self.assertTrue(result["allowed"])
        self.assertIsNone(result["checks"]["vram"]["ok"])


if __name__ == "__main__":
    unittest.main()
