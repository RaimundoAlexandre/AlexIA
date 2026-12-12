from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.core.database import connect
from backend.providers.demo import generate_reply

router = APIRouter()


class MessageInput(BaseModel):
    content: str = Field(min_length=1, max_length=20000)


class ConfigInput(BaseModel):
    mode: str = Field(pattern="^(local|hybrid)$")
    provider: str = Field(pattern="^(demo|local|openai|gemini|claude)$")


@router.get("/health")
def health():
    return {"status": "ok", "app": "AlexIA", "version": "0.2.0", "provider": "demo"}


@router.get("/config")
def get_config():
    with connect() as db:
        rows = db.execute("SELECT key,value FROM settings").fetchall()
    return {row["key"]: row["value"] for row in rows}


@router.put("/config")
def update_config(payload: ConfigInput):
    with connect() as db:
        db.execute("UPDATE settings SET value=? WHERE key='mode'", (payload.mode,))
        db.execute("UPDATE settings SET value=? WHERE key='provider'", (payload.provider,))
    return get_config()


@router.get("/conversations")
def list_conversations():
    with connect() as db:
        rows = db.execute('''
            SELECT c.id,c.title,c.created_at,c.updated_at,
            (SELECT content FROM messages WHERE conversation_id=c.id
             ORDER BY id DESC LIMIT 1) AS last_message
            FROM conversations c ORDER BY c.updated_at DESC,c.id DESC
        ''').fetchall()
    return [dict(row) for row in rows]


@router.post("/conversations")
def create_conversation():
    with connect() as db:
        cursor = db.execute("INSERT INTO conversations(title) VALUES(?)", ("Nova conversa",))
        conversation_id = cursor.lastrowid
    return get_conversation(conversation_id)


@router.get("/conversations/{conversation_id}")
def get_conversation(conversation_id: int):
    with connect() as db:
        conversation = db.execute(
            "SELECT * FROM conversations WHERE id=?", (conversation_id,)
        ).fetchone()
        if conversation is None:
            raise HTTPException(status_code=404, detail="Conversa nao encontrada")
        messages = db.execute(
            "SELECT id,role,content,created_at FROM messages WHERE conversation_id=? ORDER BY id",
            (conversation_id,),
        ).fetchall()
    return {"conversation": dict(conversation), "messages": [dict(row) for row in messages]}


@router.delete("/conversations/{conversation_id}")
def delete_conversation(conversation_id: int):
    with connect() as db:
        cursor = db.execute("DELETE FROM conversations WHERE id=?", (conversation_id,))
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Conversa nao encontrada")
    return {"deleted": True}


@router.post("/conversations/{conversation_id}/messages")
def send_message(conversation_id: int, payload: MessageInput):
    content = payload.content.strip()
    if not content:
        raise HTTPException(status_code=422, detail="A mensagem nao pode estar vazia")

    with connect() as db:
        exists = db.execute(
            "SELECT id FROM conversations WHERE id=?", (conversation_id,)
        ).fetchone()
        if exists is None:
            raise HTTPException(status_code=404, detail="Conversa nao encontrada")
        count = db.execute(
            "SELECT COUNT(*) FROM messages WHERE conversation_id=?", (conversation_id,)
        ).fetchone()[0]
        db.execute(
            "INSERT INTO messages(conversation_id,role,content) VALUES(?,?,?)",
            (conversation_id, "user", content),
        )
        if count == 0:
            title = content[:48] + ("…" if len(content) > 48 else "")
            db.execute(
                "UPDATE conversations SET title=?,updated_at=datetime('now','localtime') WHERE id=?",
                (title, conversation_id),
            )
        answer = generate_reply(content)
        db.execute(
            "INSERT INTO messages(conversation_id,role,content) VALUES(?,?,?)",
            (conversation_id, "assistant", answer),
        )
        db.execute(
            "UPDATE conversations SET updated_at=datetime('now','localtime') WHERE id=?",
            (conversation_id,),
        )
    return {"user_message": content, "assistant_message": answer, "provider": "demo"}
