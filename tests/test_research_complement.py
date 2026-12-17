import unittest
from types import SimpleNamespace
from unittest.mock import patch

from backend.analysis.cognitive_coordinator import is_research_complement_candidate
from backend.memory import sinapse


def analysis(**overrides):
    values = dict(
        requires_web_search=True, explicit_search_requested=True,
        external_search_prohibited=False, requires_current_information=False,
        requires_conversation_context=False, topic="programming",
        intent="programming_help",
    )
    values.update(overrides)
    return SimpleNamespace(**values)


class ResearchComplementTests(unittest.TestCase):
    def test_candidate_restricts_research_to_independent_stable_intents(self):
        self.assertTrue(is_research_complement_candidate(analysis()))
        for key, value in (
            ("requires_web_search", False), ("explicit_search_requested", False),
            ("external_search_prohibited", True), ("requires_current_information", True),
            ("requires_conversation_context", True), ("topic", "youtube_channel"),
            ("topic", "currency"), ("intent", "identity_question"),
            ("intent", "preference_setting"), ("intent", "current_information_request"),
        ):
            with self.subTest(key=key, value=value):
                self.assertFalse(is_research_complement_candidate(analysis(**{key: value})))

    def test_no_lookup_when_not_eligible(self):
        with patch.object(sinapse, "retrieve") as retrieve:
            self.assertEqual(sinapse.research_context_for("range", analysis(
                requires_current_information=True)), "")
        retrieve.assert_not_called()

    def test_approved_reference_keeps_provenance_without_direct_verification(self):
        ref = sinapse.Reference("programacao", "python-range", "Limite exclusivo.",
                                "https://docs.python.org/3/", "2026-12-17", "range", "exclusive")
        with (patch.object(sinapse, "retrieve", return_value=[ref]) as retrieve,
              patch.object(sinapse.specialists, "verify") as verify):
            context = sinapse.research_context_for("Pesquise range em Python", analysis())
        retrieve.assert_called_once_with("Pesquise range em Python")
        verify.assert_not_called()
        self.assertIn("python-range", context)
        self.assertIn("https://docs.python.org/3/", context)
        self.assertIn("2026-12-17", context)
        self.assertIn("não consultadas na web", context)
        self.assertLessEqual(len(context), sinapse.MAX_CHARS)

    def test_conflicting_local_sources_are_omitted(self):
        with patch.object(sinapse, "retrieve", side_effect=sinapse.ConflictingSources("range")):
            self.assertEqual(sinapse.research_context_for("range", analysis()), "")

    def test_no_results_and_oversized_records_are_omitted(self):
        oversized = sinapse.Reference("programacao", "range", "x" * 2000,
                                      "https://docs.python.org/3/", "2026-12-17", "range", "exclusive")
        for refs in ([], [oversized]):
            with self.subTest(refs=len(refs)), patch.object(sinapse, "retrieve", return_value=refs):
                self.assertEqual(sinapse.research_context_for("range", analysis()), "")


if __name__ == "__main__":
    unittest.main()
