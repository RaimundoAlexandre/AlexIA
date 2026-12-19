import unittest
from concurrent.futures import ThreadPoolExecutor

from backend.analysis.generation_budget import (
    GenerationBudget, current_generation_budget, use_generation_budget,
)


class GenerationBudgetTests(unittest.TestCase):
    def test_shared_limit_across_provider_and_repair(self):
        budget = GenerationBudget()
        with use_generation_budget(budget):
            initial = current_generation_budget()
            self.assertTrue(initial.consume())
            self.assertTrue(initial.consume())
        with use_generation_budget(budget):
            repair = current_generation_budget()
            self.assertIs(initial, repair)
            self.assertTrue(repair.consume())
            self.assertFalse(repair.consume())
        self.assertEqual((budget.used, budget.remaining), (3, 0))

    def test_failed_attempt_is_not_refunded(self):
        budget = GenerationBudget()
        with self.assertRaises(TimeoutError), use_generation_budget(budget):
            self.assertTrue(current_generation_budget().consume())
            raise TimeoutError()
        self.assertEqual(budget.remaining, 2)
        self.assertIsNot(current_generation_budget(), budget)

    def test_nested_scope_restores_outer_budget(self):
        outer, inner = GenerationBudget(), GenerationBudget(1)
        with use_generation_budget(outer):
            with use_generation_budget(inner):
                self.assertTrue(current_generation_budget().consume())
                self.assertFalse(current_generation_budget().consume())
            self.assertIs(current_generation_budget(), outer)
            self.assertEqual(outer.used, 0)

    def test_independent_requests_and_threads(self):
        def run(_):
            budget = GenerationBudget()
            with use_generation_budget(budget):
                return [current_generation_budget().consume() for _ in range(4)]
        with ThreadPoolExecutor(max_workers=4) as pool:
            self.assertEqual(list(pool.map(run, range(32))), [[True, True, True, False]] * 32)

    def test_standalone_provider_has_fresh_budget(self):
        first = current_generation_budget()
        first.consume()
        self.assertEqual(current_generation_budget().remaining, 3)

    def test_invalid_limits(self):
        for limit in (0, -1, True, 1.5, '3'):
            with self.subTest(limit=limit), self.assertRaises(ValueError):
                GenerationBudget(limit)


if __name__ == '__main__':
    unittest.main()
