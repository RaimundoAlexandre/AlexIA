"""Índice derivado de turnos. A transação da resposta também avança a memória."""
from __future__ import annotations

from dataclasses import dataclass
import sqlite3

from backend.analysis.question_analyzer import analyze_question, _refers_to_latest_explanation


@dataclass
class History:
    selected: list[dict]
    delta: list[dict]
    checkpoint: int


def ensure_turn_schema(db: sqlite3.Connection):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS memory_turns (
            conversation_id INTEGER NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
            first_id INTEGER NOT NULL,
            last_id INTEGER NOT NULL,
            topic TEXT NOT NULL,
            PRIMARY KEY(conversation_id, first_id)
        ) WITHOUT ROWID;
        CREATE INDEX IF NOT EXISTS memory_turn_topic
          ON memory_turns(conversation_id, topic, first_id);
        CREATE TABLE IF NOT EXISTS memory_progress (
            conversation_id INTEGER PRIMARY KEY REFERENCES conversations(id) ON DELETE CASCADE,
            last_id INTEGER NOT NULL
        );
        CREATE TRIGGER IF NOT EXISTS memory_message_edit
        AFTER UPDATE OF content, role, conversation_id, id ON messages BEGIN
          UPDATE memory_progress SET last_id=-1
          WHERE conversation_id IN (OLD.conversation_id, NEW.conversation_id);
        END;
        CREATE TRIGGER IF NOT EXISTS memory_message_delete
        AFTER DELETE ON messages BEGIN
          UPDATE memory_progress SET last_id=-1 WHERE conversation_id=OLD.conversation_id
            AND last_id >= OLD.id;
        END;
        CREATE TRIGGER IF NOT EXISTS memory_message_backfill
        AFTER INSERT ON messages BEGIN
          UPDATE memory_progress SET last_id=-1 WHERE conversation_id=NEW.conversation_id
            AND last_id >= NEW.id;
        END;
    """)


def load_history(db, conversation_id: int, question: str, before: int = 2**63 - 1) -> History:
    progress = db.execute("SELECT last_id FROM memory_progress WHERE conversation_id=?",
                          (conversation_id,)).fetchone()
    checkpoint = int(progress[0]) if progress else 0
    if checkpoint == -1:
        # Exclusão/edição fora do fluxo normal. Recriar apenas índices derivados.
        for table in ("conversation_memory", "memory_turns", "memory_progress"):
            db.execute(f"DELETE FROM {table} WHERE conversation_id=?", (conversation_id,))
        checkpoint = 0

    def messages(start, stop):
        return [dict(row) for row in db.execute(
            "SELECT id,role,content FROM messages WHERE conversation_id=? "
            "AND id>=? AND id<? ORDER BY id", (conversation_id, start, stop))]

    delta = messages(checkpoint + 1, before)
    if not checkpoint:
        return History(delta, delta, 0)

    # O classificador usa apenas a presença de histórico para detectar continuação.
    topic = analyze_question(question, history=[{"role": "user", "content": ""}]).topic
    spans = set()
    # Retomadas anafóricas precisam dos turnos realmente adjacentes.
    # A seleção temática poderia pular a âncora de uma cadeia de retomadas.
    selectors = (("", (), 2),) if _refers_to_latest_explanation(question) else (
        (" AND topic=?", (topic,), 2), ("", (), 1),
    )
    for condition, args, limit in selectors:
        spans.update(tuple(row) for row in db.execute(
            "SELECT first_id,last_id FROM memory_turns WHERE conversation_id=?" + condition +
            " ORDER BY first_id DESC LIMIT ?", (conversation_id, *args, limit)))
    recent = [msg for start, end in sorted(spans) for msg in messages(start, end+1)]
    return History(recent + delta, delta, checkpoint)


def advance(db, conversation_id: int, history: History, question_id: int,
            question: str, answer_id: int) -> None:
    # Executado somente após persistir tanto a resposta quanto as memórias.
    turns = []
    for msg in history.delta + [{"id": question_id, "role": "user", "content": question}]:
        if msg["role"] == "user":
            turns.append([conversation_id, msg["id"], msg["id"],
                          analyze_question(msg["content"]).topic])
        elif turns:
            turns[-1][2] = msg["id"]
    turns[-1][2] = answer_id
    db.executemany("INSERT INTO memory_turns VALUES(?,?,?,?)", turns)
    db.execute("INSERT INTO memory_progress VALUES(?,?) ON CONFLICT(conversation_id) "
               "DO UPDATE SET last_id=excluded.last_id", (conversation_id, answer_id))
