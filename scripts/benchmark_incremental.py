"""Compara o contexto e o tempo de reprocessamento completo e incremental."""
from __future__ import annotations

from contextlib import closing
import json
from pathlib import Path
import sqlite3
import statistics
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.memory import turn_index
from backend.analysis.question_analyzer import analyze_question, select_relevant_history
from backend.memory.conversation_memory import (
    build_memory_context, ensure_memory_schema, persist_memory_from_history,
)

QUESTION = "O back-end da aplicação será desenvolvido em Python e usará SQLite."


def insert(db, role, text):
    return db.execute("INSERT INTO messages(conversation_id,role,content) VALUES(1,?,?)",
                      (role, text)).lastrowid


def cycle(db, indexed):
    start = time.perf_counter()
    if indexed:
        window = turn_index.load_history(db, 1, QUESTION)
        history, delta = window.selected, window.delta
    else:
        history = [dict(row) for row in db.execute(
            "SELECT id,role,content FROM messages WHERE conversation_id=1 ORDER BY id")]
        delta = history
    selected = select_relevant_history(history, analyze_question(QUESTION, history))
    previous = indexed and bool(window.checkpoint)
    context = build_memory_context(db, 1, delta, QUESTION, incremental=previous)
    uid = insert(db, "user", QUESTION)
    aid = insert(db, "assistant", "Entendido.")
    persist_memory_from_history(db, 1, delta, uid, QUESTION, aid, "Entendido.", incremental=previous)
    if indexed:
        turn_index.advance(db, 1, window, uid, QUESTION, aid)
    return (time.perf_counter() - start)*1000, (context, selected)


def scenario(size):
    with closing(sqlite3.connect(":memory:")) as db:
        db.row_factory = sqlite3.Row
        db.executescript("""
            PRAGMA foreign_keys=ON;
            CREATE TABLE conversations(id INTEGER PRIMARY KEY);
            INSERT INTO conversations VALUES(1);
            CREATE TABLE messages(id INTEGER PRIMARY KEY, conversation_id INTEGER, role TEXT, content TEXT);
            CREATE INDEX msg_idx ON messages(conversation_id, id);
        """)
        ensure_memory_schema(db)
        for i in range(size//2 - 1):
            insert(db, "user", f"{QUESTION} Registro histórico de referência {i}.")
            insert(db, "assistant", f"Entendido. A decisão registrada para este exemplo é manter o registro histórico {i} separado dos demais.")
        first, _ = cycle(db, True)
        db.commit()
        times = {True: [], False: []}
        for step in range(8):
            contexts = {}
            for indexed in ((True, False) if step % 2 else (False, True)):
                ms, contexts[indexed] = cycle(db, indexed)
                db.rollback()
                if step:
                    times[indexed].append(ms)
            if contexts[False] != contexts[True]:
                raise AssertionError("A otimização alterou as evidências ou a seleção de histórico.")
        return {"messages": size, "initial_index_ms": round(first, 3),
                "replay_ms": round(statistics.median(times[False]), 3),
                "incremental_ms": round(statistics.median(times[True]), 3)}


if __name__ == "__main__":
    print(json.dumps([scenario(n) for n in (24, 240, 2400)], indent=2))
