"""Persistência local das avaliações explícitas das respostas da AlexIA."""

from __future__ import annotations

import sqlite3
from typing import Any


def ensure_feedback_schema(db: sqlite3.Connection) -> None:
    """Cria as tabelas de avaliações e o histórico de alterações de forma idempotente."""
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS assistant_feedback (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            conversation_id INTEGER NOT NULL,
            assistant_message_id INTEGER NOT NULL UNIQUE,
            rating INTEGER NOT NULL CHECK(rating IN (-1, 1)),
            comment TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
            updated_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
        );

        CREATE TABLE IF NOT EXISTS assistant_feedback_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            feedback_id INTEGER NOT NULL,
            previous_rating INTEGER,
            rating INTEGER NOT NULL CHECK(rating IN (-1, 1)),
            comment TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
            FOREIGN KEY(feedback_id) REFERENCES assistant_feedback(id) ON DELETE CASCADE
        );

        CREATE INDEX IF NOT EXISTS idx_feedback_conversation
            ON assistant_feedback(conversation_id, created_at);
        """
    )


def record_feedback(
    db: sqlite3.Connection,
    assistant_message_id: int,
    rating: int,
    comment: str = "",
) -> dict[str, Any]:
    """Registra ou atualiza a avaliação de uma mensagem do assistente."""
    if rating not in (-1, 1):
        raise ValueError("A avaliação deve ser 1 (útil) ou -1 (não útil).")

    safe_comment = (comment or "").strip()[:1000]
    message = db.execute(
        "SELECT id,conversation_id,role FROM messages WHERE id=?",
        (assistant_message_id,),
    ).fetchone()
    if message is None or message["role"] != "assistant":
        raise LookupError("A mensagem de resposta não foi encontrada.")

    previous = db.execute(
        "SELECT id,rating FROM assistant_feedback WHERE assistant_message_id=?",
        (assistant_message_id,),
    ).fetchone()
    previous_rating = previous["rating"] if previous is not None else None

    db.execute(
        """
        INSERT INTO assistant_feedback (
            conversation_id, assistant_message_id, rating, comment
        ) VALUES (?, ?, ?, ?)
        ON CONFLICT(assistant_message_id) DO UPDATE SET
            rating=excluded.rating,
            comment=excluded.comment,
            updated_at=datetime('now','localtime')
        """,
        (message["conversation_id"], assistant_message_id, rating, safe_comment),
    )
    feedback = db.execute(
        "SELECT id FROM assistant_feedback WHERE assistant_message_id=?",
        (assistant_message_id,),
    ).fetchone()
    db.execute(
        """
        INSERT INTO assistant_feedback_events (
            feedback_id, previous_rating, rating, comment
        ) VALUES (?, ?, ?, ?)
        """,
        (feedback["id"], previous_rating, rating, safe_comment),
    )
    return {
        "feedback_id": feedback["id"],
        "assistant_message_id": assistant_message_id,
        "rating": rating,
        "updated": previous_rating is not None,
    }
