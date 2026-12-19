import unittest

from backend.memory.memory_policy import accepts_memory_update


class MemoryPolicyTests(unittest.TestCase):
    def decide(self, **overrides):
        args = dict(previous_id=10, previous_role="user", incoming_id=11,
                    incoming_role="user", incoming_origin="assistant",
                    incoming_status="confirmed")
        args.update(overrides)
        return accepts_memory_update(**args)

    def test_repeated_assistant_suggestion_cannot_undo_user_decision(self):
        self.assertFalse(self.decide(incoming_role="assistant", incoming_status="pending"))

    def test_new_user_decisions_remain_possible(self):
        for status in ("confirmed", "rejected", "deferred", "pending"):
            with self.subTest(status=status):
                self.assertTrue(self.decide(incoming_status=status))

    def test_older_message_cannot_overwrite_newer_source(self):
        for role in ("user", "assistant"):
            self.assertFalse(self.decide(incoming_id=9, incoming_role=role))

    def test_only_current_user_can_replace_sourced_record_without_id(self):
        self.assertFalse(self.decide(incoming_id=None))
        self.assertTrue(self.decide(incoming_id=None, current_message=True))
        self.assertFalse(self.decide(incoming_id=None, current_message=True,
                                     incoming_role="assistant"))

    def test_new_suggestion_may_refresh_an_unconfirmed_suggestion(self):
        self.assertTrue(self.decide(previous_role="assistant", incoming_role="assistant",
                                    incoming_status="pending"))

    def test_same_message_replay_and_unsourced_legacy_record(self):
        self.assertTrue(self.decide(incoming_id=10))
        self.assertTrue(self.decide(previous_id=None, previous_role=None))


if __name__ == "__main__":
    unittest.main()
