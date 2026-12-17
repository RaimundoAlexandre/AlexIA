import itertools
import unittest
from backend.analysis.response_validation import ValidationAction, choose_python_validation_action


class ValidationPolicyTests(unittest.TestCase):
    def test_no_code_never_requests_retry(self):
        for issues, repairable, withhold, available in itertools.product((False, True), repeat=4):
            self.assertEqual(choose_python_validation_action(
                blocks=0, has_issues=issues, repairable=repairable,
                must_withhold=withhold, retry_available=available), ValidationAction.NOT_APPLICABLE)

    def test_clean_code_never_requests_retry(self):
        for repairable, withhold, available in itertools.product((False, True), repeat=3):
            self.assertEqual(choose_python_validation_action(
                blocks=1, has_issues=False, repairable=repairable,
                must_withhold=withhold, retry_available=available), ValidationAction.ACCEPT)

    def test_failing_code_decision_matrix(self):
        for repairable, withhold, available in itertools.product((False, True), repeat=3):
            expected = (ValidationAction.RETRY if repairable and available else
                        ValidationAction.WITHHOLD if withhold else ValidationAction.WARN)
            with self.subTest(repairable=repairable, withhold=withhold, available=available):
                self.assertEqual(choose_python_validation_action(
                    blocks=1, has_issues=True, repairable=repairable,
                    must_withhold=withhold, retry_available=available), expected)

    def test_failed_retry_cannot_trigger_another_revision(self):
        flags = dict(blocks=1, has_issues=True, repairable=True, must_withhold=True)
        self.assertEqual(choose_python_validation_action(**flags, retry_available=True), ValidationAction.RETRY)
        self.assertEqual(choose_python_validation_action(**flags, retry_available=False), ValidationAction.WITHHOLD)


if __name__ == "__main__":
    unittest.main()
