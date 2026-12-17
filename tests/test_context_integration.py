"""Regression checks for fitting complementary evidence into a single prompt."""
import unittest

from backend.providers.local import PromptBudgetError, _fit_messages_to_context


class ContextIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.local = "SINAPSE — referência local validada"
        self.memory = "MEMÓRIA CONTEXTUAL\n- [fato] Preferência confirmada"
        self.research = (
            "PESQUISA EXTERNA VERIFICÁVEL\n"
            "- [[SRC:1]] https://docs.python.org/ | Python | Evidência A\n"
            "- [[SRC:2]] https://developer.mozilla.org/ | MDN | Evidência B"
        )
        self.history = [
            {"role": "user", "content": "Pergunta anterior"},
            {"role": "assistant", "content": "Resposta anterior"},
            {"role": "user", "content": "Pergunta atual"},
        ]

    def fit(self, counter, **overrides):
        args = dict(
            base_system_prompt="Instruções",
            memory_context=self.memory + "\n\n" + self.research,
            history=self.history, context_size=4096, max_tokens=1000,
            safety_margin=256, token_counter=counter, local_evidence=self.local,
        )
        args.update(overrides)
        return _fit_messages_to_context(**args)

    def assert_sources(self, messages):
        self.assertIn("[[SRC:1]]", messages[0]["content"])
        self.assertIn("[[SRC:2]]", messages[0]["content"])

    def test_local_web_and_memory_coexist_when_budget_allows(self):
        messages = self.fit(lambda _: 500)
        self.assert_sources(messages)
        self.assertIn("Preferência confirmada", messages[0]["content"])
        self.assertEqual(messages[1:3], self.history[:2])
        self.assertEqual(messages[-2], {"role": "user", "content": self.local})
        self.assertEqual(messages[-1], self.history[-1])
        self.assertNotIn(self.local, messages[0]["content"])

    def test_optional_local_evidence_yields_before_history_or_sources(self):
        calls = []

        def count(messages):
            present = any(item["content"] == self.local for item in messages)
            calls.append(present)
            return 4096 if present else 500

        messages = self.fit(count)
        self.assertEqual(calls, [True, False])
        self.assert_sources(messages)
        self.assertIn("Preferência confirmada", messages[0]["content"])
        self.assertEqual(messages[1:], self.history)

    def test_archived_message_retains_priority(self):
        archived = "CONTEÚDO ORIGINAL DA MENSAGEM #3"
        messages = self.fit(lambda _: 500, protected_context_message=archived)
        self.assert_sources(messages)
        self.assertNotIn(self.local, [item["content"] for item in messages])
        self.assertEqual(messages[-2], {"role": "user", "content": archived})
        self.assertEqual(messages[-1], self.history[-1])

    def test_no_history_does_not_promote_evidence_to_a_request(self):
        messages = self.fit(lambda _: 500, history=[])
        self.assert_sources(messages)
        self.assertEqual(len(messages), 1)
        self.assertNotIn(self.local, messages[0]["content"])

    def test_unfit_required_sources_still_fail_closed(self):
        with self.assertRaises(PromptBudgetError):
            self.fit(lambda _: 4096)

    def test_local_only_path_is_preserved(self):
        messages = self.fit(lambda _: 500, memory_context=self.memory)
        self.assertEqual(messages[-2]["content"], self.local)
        self.assertEqual(messages[-1], self.history[-1])


if __name__ == "__main__":
    unittest.main()
