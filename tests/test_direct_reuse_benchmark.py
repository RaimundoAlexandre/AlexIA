import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from scripts.benchmark_sinapse import compare_direct_reuse


class DirectReuseBenchmarkTests(unittest.TestCase):
    def test_mixed_workload_only_reuses_verified_answers(self):
        consult = Mock(side_effect=lambda q: SimpleNamespace(verified_answer="**5**" if q == "a" else None))
        report = compare_direct_reuse((("a", "**5**"), ("b", None)), consult, lambda: 1, 6)
        self.assertEqual((report["direct_answers"], report["hits"], report["misses"]), (3, 2, 4))
        self.assertEqual(consult.call_count, 10)
        self.assertEqual(report["qwen_calls_saved_for_direct_answers"], 0)
        self.assertIsNotNone(report["hits_only"])
        self.assertIsNotNone(report["misses_only"])

    def test_revision_change_invalidates_previous_answer(self):
        revision = Mock(side_effect=[1, 2, 2])
        consult = Mock(return_value=SimpleNamespace(verified_answer="**5**"))
        report = compare_direct_reuse((("a", "**5**"),), consult, revision, 3)
        self.assertEqual(report["hits"], 1)
        self.assertEqual(consult.call_count, 5)

    def test_never_caches_unverified_control(self):
        consult = Mock(return_value=SimpleNamespace(verified_answer=None))
        report = compare_direct_reuse((("b", None),), consult, lambda: 1, 4)
        self.assertEqual(report["hits"], 0)
        self.assertIsNone(report["hits_only"])
        self.assertEqual(consult.call_count, 8)

    def test_mismatched_candidate_fails(self):
        consult = Mock(side_effect=[SimpleNamespace(verified_answer="**5**"),
                                    SimpleNamespace(verified_answer="**6**")])
        with self.assertRaisesRegex(AssertionError, "divergiu"):
            compare_direct_reuse((("a", "**5**"),), consult, lambda: 1, 1)

    def test_wrong_or_unexpected_direct_answer_fails(self):
        for expected in ("**5**", None):
            with self.subTest(expected=expected), self.assertRaises(AssertionError):
                compare_direct_reuse((("a", expected),),
                                     lambda q: SimpleNamespace(verified_answer="**6**"), lambda: 1, 2)

    def test_empty_workload_rejected(self):
        with self.assertRaises(ValueError):
            compare_direct_reuse((), Mock(), lambda: 1, 1)
        with self.assertRaises(ValueError):
            compare_direct_reuse((("a", None),), Mock(), lambda: 1, 0)


if __name__ == "__main__":
    unittest.main()
