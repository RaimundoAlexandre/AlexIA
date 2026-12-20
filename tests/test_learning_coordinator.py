"""Real SQLite, deterministic research and model boundaries."""
import json
import unittest
from datetime import date, timedelta
from unittest.mock import Mock, patch

from backend.api import routes
from backend.core.database import connect
from backend.memory import knowledge_universal as u
from backend.memory.learning_coordinator import LearningCoordinator
import test_knowledge_intake as fixtures
from test_learning_integrity import FIRST, P, packet, proof


class CoordinatorTests(unittest.TestCase):
    send = fixtures.IntakeRouteTests.send
    count = fixtures.IntakeRouteTests.count

    def setUp(self):
        fixtures.IntakeRouteTests.setUp(self)
        self.plan = u.Plan(**P)
        self.output = json.dumps([proof(P, "quartzo")])
        self.propose = Mock(return_value=self.output)
        self.engine = LearningCoordinator(lambda: connect(self.path), self.propose, self.search,
                                          routes._private_text, 1)
        self.search.return_value = "", packet("quartzo")

    def seed(self, days=0):
        facts = u.verified_facts(self.plan, self.output, u.sources(packet("quartzo"), plan=self.plan))
        with connect(self.path) as db:
            self.assertEqual(u.persist(db, facts, today=date.today()-timedelta(days=days)), ("learned",))

    def cycle(self, web=True, **kwargs):
        cycle = self.engine.run(getattr(self, "question", FIRST), pinned=self.plan, allow_web=web, **kwargs)
        with connect(self.path) as db:
            answer = cycle.reply()
            return cycle.commit(db) or answer, cycle.metadata

    def test_expired_offline_then_fresh_then_reused(self):
        self.seed(45)
        answer, meta = self.cycle(False)
        self.assertNotIn("quartzo", answer)
        self.assertEqual(meta["learning_reason"], "unverified_local_record")
        self.search.assert_not_called()
        self.propose.assert_not_called()
        _, meta = self.cycle()
        self.assertTrue(self.search.call_args.kwargs["fresh"])
        self.assertEqual(meta["learning_decision"], "revalidated")
        self.assertIn("quartzo", self.cycle(False)[0])
        self.propose.assert_called_once()

    def test_transient_failure_during_review_preserves_fact(self):
        self.seed()
        self.search.side_effect = RuntimeError()
        _, meta = self.cycle(recheck=True)
        self.assertEqual(meta["learning_reason"], "provider_unavailable")
        self.search.side_effect = None
        self.propose.return_value = "{"
        _, meta = self.cycle(recheck=True)
        self.assertEqual(meta["learning_reason"], "invalid_model_output")
        self.assertIn("quartzo", self.cycle(False)[0])
        self.assertEqual(self.count("sinapse_learned_events"), 1)

    def test_previous_evidence_used_once(self):
        _, meta = self.cycle(supplied=packet("quartzo"))
        self.assertEqual(meta["learning_cycle"]["searches"], 0)
        self.assertEqual(meta["learning_decision"], "learned")
        self.engine.conversation_id = 2
        self.assertIn("quartzo", self.cycle(False)[0])
        self.search.assert_not_called()
        self.propose.assert_called_once()

    def test_unreadable_write_rolled_back_before_answer(self):
        with connect(self.path) as db:
            db.execute("""CREATE TRIGGER lose_event AFTER INSERT ON sinapse_learned_events
                          BEGIN DELETE FROM sinapse_learned_events; END""")
        answer, meta = self.cycle()
        self.assertNotIn("quartzo", answer)
        self.assertEqual(meta["learning_decision"], "storage_error")
        self.assertEqual(self.count(), 0)

    def test_acknowledgments_after_fact_do_not_trigger_learning(self):
        with patch.object(routes, "propose_universal", side_effect=[json.dumps(P), self.output]):
            result = self.send(FIRST)
            self.assertEqual(result["research_metadata"]["learning_cycle"]["items"][0]["decision"], "learned")
            for text in ("ótimo obrigado", "só te agradeci"):
                answer = self.send(text)["assistant_message"]
                self.assertNotIn("confirmar", answer)
        self.search.assert_called_once()

    def test_partial_profile_failure_preserves_only_readable_property(self):
        self.plan = u.Plan(**dict(P, property="perfil"))
        data = packet("quartzo")
        data["sources"][0]["snippet"] += " A cor de Talassa é azul."
        data["sources"][1]["snippet"] += " Talassa apresenta uma tonalidade de azul."
        color = dict(proof(P, "azul"), property="cor", evidence={"S01": 3, "S02": 2})
        self.propose.return_value = json.dumps([proof(P, "quartzo"), color])
        with connect(self.path) as db:
            db.execute("""CREATE TRIGGER fail_color BEFORE INSERT ON sinapse_learned_facts
                          WHEN NEW.relation='universal:cor'
                          BEGIN SELECT RAISE(ABORT, 'test'); END""")
        answer, meta = self.cycle(supplied=data)
        self.assertIn("quartzo", answer)
        self.assertNotIn("azul", answer)
        self.assertEqual(meta["learning_decision"], "learned,storage_error")
        self.assertEqual(self.count(), 1)
        self.assertEqual(self.count("sinapse_learned_events"), 1)

    def test_empty_exact_page_does_not_suspend_verified_fact(self):
        from test_learning_field import PLAN, PROOF, PAGE, official
        self.question = "Quem criou Python?"
        self.plan = u.Plan(**PLAN)
        self.propose.return_value = json.dumps([PROOF])
        self.search.return_value = "", official()
        self.assertEqual(self.cycle()[1]["learning_decision"], "learned")
        self.search.return_value = "", {"status": "no_results", "sources": []}
        answer, meta = self.cycle(page=PAGE)
        self.assertEqual(meta["learning_reason"], "no_sources")
        self.assertIn("Mantive", answer)
        self.engine.conversation_id = 2
        self.assertIn("Guido", self.cycle(False)[0])
        self.assertEqual(self.count("sinapse_learned_events"), 1)
