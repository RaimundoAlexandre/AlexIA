import sqlite3
import unittest

from backend.core import feedback_learning as learning


class CorrectionLearningTests(unittest.TestCase):
    def test_repeated_clarification_activates_behavior_without_subject_transfer(self):
        db = sqlite3.connect(":memory:")
        db.row_factory = sqlite3.Row
        self.addCleanup(db.close)
        db.executescript("""
            CREATE TABLE assistant_feedback(id, conversation_id, assistant_message_id,
                                             rating, category, comment);
            CREATE TABLE messages(id INTEGER PRIMARY KEY, conversation_id, role, content);
            CREATE TABLE conversations(id INTEGER PRIMARY KEY);
            INSERT INTO conversations VALUES(1),(2);
            INSERT INTO messages VALUES(10,1,'user','de novo, estou me referindo a Aracati');
        """)
        learning.ensure_feedback_learning_schema(db)
        history = [dict(role="user", content="Pode me falar das praias de lá?"),
                   dict(role="assistant", content="Praias de Fortaleza.")]
        key = "global.correction_reconciliation"
        correction = "de novo, estou me referindo a Aracati"
        self.assertEqual(learning.record_explicit_correction(db, 1, 10, correction, []), [])
        self.assertIn(key, learning.record_explicit_correction(db, 1, 10, correction, history))
        other = "Novamente, estou me referindo ao SQLite."
        db.execute("INSERT INTO messages VALUES(11,2,'user',?)", (other,))
        lessons = learning.get_applicable_feedback_lessons(db, other)
        rule = next(row for row in lessons if row["lesson_key"] == key)
        self.assertNotIn("Aracati", rule["instruction"])
        self.assertNotIn("Fortaleza", rule["instruction"])
        for text in ("O que é SQLite?", "Estou me referindo ao SQLite.",
                     'Traduza "de novo, estou me referindo a Aracati"'):
            self.assertNotIn(key, [row["lesson_key"] for row in
                                  learning.get_applicable_feedback_lessons(db, text)])
