import json
import sqlite3
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from backend.analysis.question_analyzer import analyze_question
from backend.memory import sinapse
from backend.memory.answer_review import review_previous


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        self.db.execute("CREATE TABLE messages(id, conversation_id, role, content, generation_status, research_metadata)")

    def pair(self, question, answer, data=None):
        self.db.executemany("INSERT INTO messages VALUES (?,1,?,?,'completed',?)", [
            (1, "user", question, None), (2, "assistant", answer, json.dumps(data))])

    def review(self, enabled=True, conversation=1, before=3, supported=False):
        return review_previous(
            self.db, conversation, before, local_enabled=enabled,
            recorded_links=lambda data: data["sources"], evidence_check=lambda *_: supported)

    def test_scope(self):
        for q in ("Tem certeza?", "pode conferir de novo?", "vc tem certeza dessa resposta?"):
            result = analyze_question(q)
            self.assertEqual(result.intent, "answer_review")
            self.assertFalse(result.requires_web_search)
        for q in ("Tem certeza de que isso funciona em Python?", "Pesquise novamente.",
                  "Traduza: tem certeza?", "Você tem certeza? Calcule 42 + 8."):
            self.assertNotEqual(analyze_question(q).intent, "answer_review")

    def test_recompute_and_isolate(self):
        self.pair("Calcule a média de 2, 3 e 4", "Tenho certeza que é 99.")
        self.addCleanup(sinapse._prepare.cache_clear)
        with tempfile.TemporaryDirectory() as tmp, patch.object(sinapse, "INDEXES", Path(tmp)), \
                patch.object(sinapse, "date", wraps=date) as clock:
            clock.today.return_value = date(2026, 12, 17)
            reply, meta = self.review()
        self.assertIn("A média é **3**", reply)
        self.assertNotIn("99", reply)
        self.assertIsNone(meta)
        for kwargs in (dict(enabled=False), dict(conversation=2), dict(before=2)):
            self.assertNotIn("**3**", self.review(**kwargs)[0])
        self.db.execute("UPDATE messages SET generation_status='failed' WHERE id=2")
        self.assertNotIn("**3**", self.review()[0])

    def test_recorded_sources_do_not_certify_unrelated_claims(self):
        source = dict(citation_id="S02", citation_number=2, url="https://example.org/",
                      model_evidence="A praia de Canoa Quebrada fica em Aracati.")
        data = dict(status="ok", provider="tavily", factual_place=True, place_target=["aracati", "ce"],
                    model_source_ids=["S02"], sources=[source], citation_integrity={"valid_references": 1})
        self.pair("Conhece alguma praia de lá?", "Praia inventada [2]", data)
        reply, record = self.review()
        self.assertIn("Canoa Quebrada fica em Aracati. [2]", reply)
        self.assertNotIn("inventada", reply)
        self.assertEqual(record["original_message_id"], 2)
        self.assertEqual(record["status"], "recorded_sources")
        prior = [dict(role="assistant", content="Praias da cidade [2]")]
        self.assertEqual(analyze_question("Tem certeza que existem essas praias?", prior).intent,
                         "answer_review")
        for changes in ({"shown_to_model": False}, {"citation_id": "S03"},
                        {"model_evidence": "Turismo em outra cidade."}):
            changed = dict(data, sources=[dict(source, **changes)])
            self.db.execute("UPDATE messages SET research_metadata=? WHERE id=2", (json.dumps(changed),))
            self.assertNotIn("Canoa Quebrada", self.review()[0])
        self.db.execute("UPDATE messages SET research_metadata=? WHERE id=2", (json.dumps(data),))
        self.db.execute("UPDATE messages SET content='E a distância?' WHERE id=1")
        self.assertIn("Retiro", self.review()[0])
        self.assertIn("Qual informação", self.review(supported=True)[0])
