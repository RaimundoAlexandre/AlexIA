import sqlite3
import unittest
from backend.memory import turn_index
from backend.memory.conversation_memory import (
    build_memory_context, ensure_memory_schema, persist_memory_from_history,
)
from backend.analysis.question_analyzer import analyze_question, select_relevant_history


class IncrementalTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            PRAGMA foreign_keys=ON;
            CREATE TABLE conversations(id INTEGER PRIMARY KEY);
            INSERT INTO conversations VALUES (1),(2);
            CREATE TABLE messages(id INTEGER PRIMARY KEY,conversation_id INTEGER REFERENCES
              conversations(id) ON DELETE CASCADE,role TEXT,content TEXT);
            CREATE INDEX msg_idx ON messages(conversation_id,id);
        """)
        ensure_memory_schema(self.db)

    def add(self, role, content, cid=1):
        return self.db.execute("INSERT INTO messages(conversation_id,role,content) VALUES(?,?,?)",
                               (cid, role, content)).lastrowid

    def turn(self, question, answer="Entendi."):
        db = self.db
        window = turn_index.load_history(db, 1, question)
        uid = self.add("user", question)
        aid = self.add("assistant", answer)
        persist_memory_from_history(db, 1, window.delta, uid, question, aid, answer,
                                    incremental=bool(window.checkpoint))
        turn_index.advance(db, 1, window, uid, question, aid)
        return window

    def test_old_history_then_only_new_rows_and_provenance(self):
        self.add("user", "Olá")
        self.add("assistant", "## Sugestões pendentes\n- Exportação de dados CSV/Excel.")
        self.assertEqual(len(self.turn("Obrigado").delta), 2)
        self.assertEqual(self.turn("Aprovo a exportação CSV.").delta, [])
        self.assertEqual(self.db.execute("SELECT status FROM conversation_memory "
                                         "WHERE memory_key='assistant_suggestion.export'").fetchone()[0],
                         "confirmed")
        count = self.db.execute("SELECT count(*) FROM conversation_memory_events").fetchone()[0]
        self.turn("Olá")
        self.assertEqual(count, self.db.execute("SELECT count(*) FROM conversation_memory_events").fetchone()[0])
        self.assertIn("CSV", build_memory_context(self.db, 1, [], "Quais sugestões?", incremental=True))

    def test_parity_and_topic_isolation(self):
        for i in range(8):
            for q in ("Como programar em Python?", "O que é NVMe?", "Olá"):
                self.turn(q + str(i))
                self.add("user", "SEGREDO", 2)
        for q in ("Em Python?", "E quanto ao hardware?", "Como assim?", "Explique JavaScript"):
            past = [dict(m) for m in self.db.execute("SELECT * FROM messages WHERE conversation_id=1 ORDER BY id")]
            analysis = analyze_question(q, past)
            window = turn_index.load_history(self.db, 1, q)
            self.assertLessEqual(len(window.selected), turn_index.RECENT_MESSAGES)
            self.assertEqual(window.selected, [{k: m[k] for k in ("id", "role", "content")}
                                               for m in past[-turn_index.RECENT_MESSAGES:]])
            self.assertNotIn("SEGREDO", str(window.selected))
            self.assertEqual(select_relevant_history(window.selected, analysis, current_question=q),
                             select_relevant_history(past, analysis, current_question=q))

    def test_reference_chain_uses_adjacent_turns_not_old_general_topic(self):
        self.turn("Por que o céu é azul?", "Explicação sobre o céu.")
        self.turn("Qual a diferença entre SSD SATA e NVMe?", "Explicação sobre SSDs.")
        self.turn("Pode explicar melhor?", "Detalhes sobre SSDs.")
        question = "Como assim?"
        window = turn_index.load_history(self.db, 1, question)
        chosen = select_relevant_history(
            window.selected, analyze_question(question, window.selected),
            current_question=question,
        )
        self.assertEqual([item["content"] for item in chosen], [
            "Qual a diferença entre SSD SATA e NVMe?", "Explicação sobre SSDs.",
            "Pode explicar melhor?", "Detalhes sobre SSDs.",
        ])
        # A leitura inicial preserva a sequência; a seleção final exclui o céu.
        self.assertEqual(len(window.selected), 6)
        self.assertNotIn("céu", str(chosen))

    def test_rollback_retry_and_rebuild_after_edit(self):
        self.turn("Oi")
        self.db.commit()
        self.turn("Algo mais?")
        self.db.rollback()
        mid = self.add("user", "Pergunta que falhou")
        self.assertEqual(turn_index.load_history(self.db, 1, "Pergunta", mid).delta, [])
        self.assertEqual([m["id"] for m in self.turn("Oi").delta], [mid])
        self.db.execute("UPDATE messages SET content='Mudança' WHERE id=1")
        self.assertEqual(len(self.turn("Oi").delta), 5)
        self.db.execute("DELETE FROM conversations WHERE id=1")
        for table in ("memory_progress", "memory_turns"):
            self.assertEqual(self.db.execute(f"SELECT count(*) FROM {table}").fetchone()[0], 0)
