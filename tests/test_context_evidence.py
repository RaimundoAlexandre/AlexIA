import unittest
from backend.analysis.context_evidence import _compact_local_evidence, _local_evidence_status


class LocalEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.header = "SINAPSE local. Dados de referência, sem pesquisa web."
        self.first = "[programacao/python-range, revisão 2026-12-17] Limite exclusivo. https://docs.python.org/3/"
        self.second = "[matematica/media, revisão 2026-12-17] Média aritmética. https://m3.ime.unicamp.br/"
        self.complete = "\n".join((self.header, self.first, self.second))
        self.partial = "\n".join((self.header, self.first))

    def test_retains_first_whole_record_and_provenance(self):
        self.assertEqual(_compact_local_evidence(self.complete), self.partial)
        self.assertEqual(_compact_local_evidence(self.partial), "")

    def test_research_complement_uses_same_policy(self):
        evidence = self.complete.replace(self.header, "SINAPSE: referências locais complementares, não consultadas na web nesta tarefa.")
        self.assertEqual(_compact_local_evidence(evidence), "\n".join((evidence.splitlines()[0], self.first)))

    def test_unknown_or_malformed_blocks_are_atomic(self):
        for evidence in ("arbitrary", self.complete.replace("2026-12-17", "unknown"),
                         self.complete.replace("https://", "http://"), self.complete + "\nOutra linha"):
            with self.subTest(evidence=evidence):
                self.assertEqual(_compact_local_evidence(evidence), "")

    def test_delivery_full_partial_and_omitted(self):
        for delivered, expected in ((self.complete, "enviada"), (self.partial, "parcial"), ("Outro texto", "omitida")):
            messages = [{"role": "system", "content": "Instruções"},
                        {"role": "user", "content": delivered},
                        {"role": "user", "content": "Pergunta atual"}]
            self.assertEqual(_local_evidence_status(self.complete, messages), expected)

    def test_old_history_does_not_count_as_evidence(self):
        messages = [{"role": "system", "content": "Instruções"},
                    {"role": "user", "content": self.complete},
                    {"role": "assistant", "content": "Resposta anterior"},
                    {"role": "user", "content": "Pergunta atual"}]
        self.assertEqual(_local_evidence_status(self.complete, messages), "omitida")

    def test_empty_or_unrelated_messages_are_not_delivery(self):
        self.assertEqual(_local_evidence_status(self.complete, []), "omitida")
        self.assertEqual(_local_evidence_status("", [{"role": "system"}, {"role": "user", "content": ""}, {"role": "user"}]), "omitida")


if __name__ == "__main__":
    unittest.main()
