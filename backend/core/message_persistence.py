"""Guard message state transitions inside the caller's SQLite transaction."""
import sqlite3


def insert_completed_reply(db: sqlite3.Connection, conversation_id: int,
                           user_message_id: int, answer: str,
                           research_metadata: str | None = None) -> int | None:
    """Finalize only a pending user message; caller owns commit and rollback."""
    if not db.in_transaction:
        raise RuntimeError("Finalização exige uma transação ativa.")
    cursor = db.execute(
        "UPDATE messages SET generation_status='completed',generation_error=NULL "
        "WHERE id=? AND conversation_id=? AND role='user' AND generation_status='pending'",
        (user_message_id, conversation_id),
    )
    if cursor.rowcount != 1:
        return None
    return db.execute(
        "INSERT INTO messages(conversation_id,role,content,research_metadata) VALUES(?,?,?,?)",
        (conversation_id, "assistant", answer, research_metadata),
    ).lastrowid


def mark_pending_failed(db: sqlite3.Connection, message_id: int, detail: str) -> bool:
    """Never downgrade a committed reply or overwrite an earlier failure."""
    cursor = db.execute(
        "UPDATE messages SET generation_status='failed',generation_error=? "
        "WHERE id=? AND role='user' AND generation_status='pending'",
        (detail, message_id),
    )
    return cursor.rowcount == 1
