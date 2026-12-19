import itertools
import unittest
from types import SimpleNamespace

from backend.analysis.cognitive_coordinator import (
    ResearchAction, choose_research, should_consult_sinapse,
)


class CoordinatorTests(unittest.TestCase):
    def test_research_matches_existing_policy(self):
        for provider, mode, topic, literal, explicit, current, web, forbidden in itertools.product(
                ("local", "demo"), ("local", "hybrid"), ("general", "youtube_channel"),
                *[(False, True)] * 5):
            # The classifier already excludes prohibited searches. Inconsistent
            # flags are tested separately for the explicit privacy guard.
            if forbidden and web:
                continue
            analysis = SimpleNamespace(
                topic=topic, explicit_search_requested=explicit,
                requires_current_information=current, requires_web_search=web,
                external_search_prohibited=forbidden,
            )
            expected = ResearchAction.NONE
            if provider == "local" and not literal:
                if mode != "hybrid" and not forbidden and (explicit or current):
                    expected = ResearchAction.LOCAL_ONLY
                elif mode == "hybrid" and web:
                    expected = (ResearchAction.YOUTUBE if topic == "youtube_channel"
                                else ResearchAction.WEB)
            with self.subTest(provider=provider, mode=mode, topic=topic, literal=literal,
                              explicit=explicit, current=current, web=web, forbidden=forbidden):
                self.assertEqual(choose_research(
                    provider=provider, operation_mode=mode, analysis=analysis,
                    literal_reply=literal), expected)

    def test_prohibition_overrides_inconsistent_classifier(self):
        analysis = SimpleNamespace(
            topic="youtube_channel", explicit_search_requested=True,
            requires_current_information=True, requires_web_search=True,
            external_search_prohibited=True,
        )
        for mode in ("hybrid", "local"):
            self.assertEqual(choose_research(provider="local", operation_mode=mode,
                                            analysis=analysis, literal_reply=False),
                             ResearchAction.NONE)

    def test_sinapse_preserves_all_existing_guards(self):
        names = ("context_free", "literal_reply", "learning_reply", "research_attempted",
                 "referenced_context", "python_review", "documented_migration")
        for provider, enabled in itertools.product(("local", "demo"), (False, True)):
            for flags in itertools.product((False, True), repeat=len(names)):
                arguments = dict(zip(names, flags))
                expected = enabled and provider == "local" and not any(flags)
                with self.subTest(provider=provider, enabled=enabled, flags=flags):
                    self.assertEqual(should_consult_sinapse(
                        enabled=enabled, provider=provider, **arguments), expected)


if __name__ == "__main__":
    unittest.main()
