import threading
from contextlib import contextmanager

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from backend.core.database import connect
from backend.memory.conversation_memory import (
    build_memory_context,
    persist_memory_from_history,
)
from backend.memory.message_retrieval import (
    build_literal_message_reply,
    build_requested_message_context,
)
from backend.providers.demo import generate_reply as generate_demo_reply
from backend.system.resources import get_system_resources
from backend.providers.local import (
    LocalModelError,
    generate_reply as generate_local_reply,
    get_local_status,
    stop_local_server,
)
from backend.providers.generation_queue import (
    GenerationQueueFull,
    GenerationQueueShuttingDown,
    GenerationTicket,
    local_generation_queue,
)

router = APIRouter()

# One operation per conversation prevents deletion or another generation from
# racing with an in-flight response. This guard is process-local; the database
# transaction below provides a final integrity check as well.
_CONVERSATION_OPERATIONS: dict[int, str] = {}
_CONVERSATION_OPERATIONS_LOCK = threading.Lock()


@contextmanager
def _conversation_operation(conversation_id: int, operation: str):
    with _CONVERSATION_OPERATIONS_LOCK:
        current = _CONVERSATION_OPERATIONS.get(conversation_id)
        if current is not None:
            if operation == "deletion" and current == "generation":
                detail = (
                    "Esta conversa está sendo usada para gerar ou aguarda uma resposta. "
                    "Aguarde a conclusão antes de excluí-la."
                )
            else:
                detail = "Já existe uma operação em andamento nesta conversa."
            raise HTTPException(status_code=409, detail=detail)
        _CONVERSATION_OPERATIONS[conversation_id] = operation

    try:
        yield
    finally:
        with _CONVERSATION_OPERATIONS_LOCK:
            if _CONVERSATION_OPERATIONS.get(conversation_id) == operation:
                _CONVERSATION_OPERATIONS.pop(conversation_id, None)


class MessageInput(BaseModel):
    content: str = Field(min_length=1, max_length=20000)


class ConfigInput(BaseModel):
    mode: str = Field(pattern="^(local|hybrid)$")
    provider: str = Field(pattern="^(demo|local)$")


@router.get("/health")
def health():
    return {"status": "ok", "app": "AlexIA", "version": "0.3.0"}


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


@router.get("/local/status")
def local_status():
    return get_local_status()


@router.get("/local/queue/{conversation_id}")
def local_queue_status(conversation_id: int):
    return local_generation_queue.status_for(conversation_id)


@router.get("/system/resources")
def system_resources():
    """Retorna uma leitura pontual dos recursos disponíveis no computador."""
    return get_system_resources()


@router.post("/local/stop")
def local_stop():
    if not local_generation_queue.begin_shutdown():
        raise HTTPException(
            status_code=409,
            detail=(
                "Não é possível encerrar o modelo enquanto houver uma geração "
                "em andamento ou aguardando na fila. Tente novamente quando a fila estiver vazia."
            ),
        )
    try:
        stop_local_server()
        return {"stopped": True}
    finally:
        local_generation_queue.finish_shutdown()


@router.get("/messages/{message_id}")
def get_message_location(message_id: int):
    """Retorna a conversa proprietária de uma mensagem."""
    with connect() as db:
        row = db.execute(
            "SELECT m.id,m.conversation_id,m.role,m.content,m.created_at,c.title AS conversation_title "
            "FROM messages m JOIN conversations c ON c.id=m.conversation_id WHERE m.id=?",
            (message_id,),
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Mensagem não encontrada")
    return dict(row)


@router.get("/search")
def search_messages(q: str = Query(min_length=2, max_length=200)):
    """Pesquisa mensagens persistidas em todas as conversas locais."""
    term = q.strip()
    if len(term) < 2:
        raise HTTPException(status_code=422, detail="Digite pelo menos 2 caracteres")
    with connect() as db:
        rows = db.execute(
            "SELECT m.id,m.conversation_id,m.role,m.content,m.created_at,c.title AS conversation_title "
            "FROM messages m JOIN conversations c ON c.id=m.conversation_id "
            "WHERE instr(lower(m.content), lower(?)) > 0 ORDER BY m.id DESC LIMIT 50",
            (term,),
        ).fetchall()
    results = []
    needle = term.casefold()
    for row in rows:
        item = dict(row)
        content = item.pop("content")
        position = content.casefold().find(needle)
        if position < 0:
            position = 0
        start = max(0, position - 90)
        end = min(len(content), position + len(term) + 110)
        snippet = content[start:end].replace("\n", " ")
        if start:
            snippet = "…" + snippet
        if end < len(content):
            snippet += "…"
        item["snippet"] = snippet
        results.append(item)
    return results


@router.get("/conversations")
def list_conversations():
    with connect() as db:
        rows = db.execute(
            "SELECT c.id,c.title,c.created_at,c.updated_at,"
            "(SELECT content FROM messages WHERE conversation_id=c.id "
            "ORDER BY id DESC LIMIT 1) AS last_message "
            "FROM conversations c ORDER BY c.updated_at DESC,c.id DESC"
        ).fetchall()
    return [dict(row) for row in rows]


@router.post("/conversations")
def create_conversation():
    with connect() as db:
        cursor = db.execute(
            "INSERT INTO conversations(title) VALUES(?)", ("Nova conversa",)
        )
        conversation_id = cursor.lastrowid
    return get_conversation(conversation_id)


@router.get("/conversations/{conversation_id}")
def get_conversation(conversation_id: int):
    with connect() as db:
        conversation = db.execute(
            "SELECT * FROM conversations WHERE id=?", (conversation_id,)
        ).fetchone()
        if conversation is None:
            raise HTTPException(status_code=404, detail="Conversa não encontrada")
        messages = db.execute(
            "SELECT id,role,content,created_at FROM messages "
            "WHERE conversation_id=? ORDER BY id",
            (conversation_id,),
        ).fetchall()
    return {
        "conversation": dict(conversation),
        "messages": [dict(row) for row in messages],
    }


@router.delete("/conversations/{conversation_id}")
def delete_conversation(conversation_id: int):
    with _conversation_operation(conversation_id, "deletion"):
        with connect() as db:
            cursor = db.execute(
                "DELETE FROM conversations WHERE id=?", (conversation_id,)
            )
            if cursor.rowcount == 0:
                raise HTTPException(status_code=404, detail="Conversa não encontrada")
    return {"deleted": True}


@router.post("/conversations/{conversation_id}/messages")
def send_message(conversation_id: int, payload: MessageInput):
    with _conversation_operation(conversation_id, "generation"):
        provider = get_config().get("provider", "demo")
        ticket: GenerationTicket | None = None
        if provider == "local":
            try:
                # Reserve the FIFO position before loading history or preparing memory.
                ticket = local_generation_queue.enqueue(conversation_id)
            except GenerationQueueFull as exc:
                raise HTTPException(status_code=429, detail=str(exc)) from exc
            except GenerationQueueShuttingDown as exc:
                raise HTTPException(status_code=503, detail=str(exc)) from exc

        try:
            return _send_message(
                conversation_id,
                payload,
                provider=provider,
                queue_ticket=ticket,
            )
        finally:
            if ticket is not None:
                # Literal SQLite replies do not use the model and must leave no queue entry.
                local_generation_queue.cancel(ticket)


def _send_message(
    conversation_id: int,
    payload: MessageInput,
    *,
    provider: str,
    queue_ticket: GenerationTicket | None,
):
    content = payload.content.strip()
    if not content:
        raise HTTPException(status_code=422, detail="A mensagem não pode estar vazia")

    # Lê o histórico e monta a memória sem persistir a nova pergunta ainda.
    with connect() as db:
        conversation = db.execute(
            "SELECT id FROM conversations WHERE id=?", (conversation_id,)
        ).fetchone()
        if conversation is None:
            raise HTTPException(status_code=404, detail="Conversa não encontrada")
        rows = db.execute(
            "SELECT id,role,content FROM messages WHERE conversation_id=? ORDER BY id",
            (conversation_id,),
        ).fetchall()
        history = [dict(row) for row in rows]
        literal_message_reply = build_literal_message_reply(
            db, conversation_id, content
        )
        if literal_message_reply is None:
            referenced_message_context, referenced_message_characters = (
                build_requested_message_context(db, conversation_id, content)
            )
        else:
            # Exact reproduction is deterministic: the LLM must not copy or
            # reinterpret archived text, which could introduce omissions.
            referenced_message_context, referenced_message_characters = "", 0
        memory_context = build_memory_context(
            db, conversation_id, history, content
        )

    model_history = history + [{"role": "user", "content": content}]
    try:
        if literal_message_reply is not None:
            answer = literal_message_reply
        elif provider == "local":
            if queue_ticket is None:
                raise RuntimeError("Solicitação local sem reserva na fila FIFO.")
            with local_generation_queue.acquire(queue_ticket):
                if referenced_message_context:
                    answer = generate_local_reply(
                        model_history,
                        memory_context=memory_context,
                        # A nonzero sentinel selects the compact reference prompt even
                        # when every requested ID is missing in this conversation.
                        referenced_message_characters=max(referenced_message_characters, 1),
                        referenced_message_context=referenced_message_context,
                    )
                else:
                    answer = generate_local_reply(
                        model_history,
                        memory_context=memory_context,
                    )
        else:
            answer = generate_demo_reply(content)
    except LocalModelError as exc:
        # Não grava a pergunta nem a memória se o modelo não conseguiu responder.
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    # Acquire the SQLite write reservation before checking existence. This
    # serializes persistence against deletions from another process and avoids
    # leaving a response tied to a conversation that no longer exists.
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        conversation = db.execute(
            "SELECT id FROM conversations WHERE id=?", (conversation_id,)
        ).fetchone()
        if conversation is None:
            raise HTTPException(
                status_code=404,
                detail="A conversa foi excluída antes de a resposta ser salva.",
            )

        # Persiste pergunta, resposta e memória juntas, somente após resposta válida.
        user_cursor = db.execute(
            "INSERT INTO messages(conversation_id,role,content) VALUES(?,?,?)",
            (conversation_id, "user", content),
        )
        user_message_id = user_cursor.lastrowid

        if not history:
            title = content[:48] + ("…" if len(content) > 48 else "")
            db.execute(
                "UPDATE conversations SET title=?,updated_at=datetime('now','localtime') WHERE id=?",
                (title, conversation_id),
            )
        assistant_cursor = db.execute(
            "INSERT INTO messages(conversation_id,role,content) VALUES(?,?,?)",
            (conversation_id, "assistant", answer),
        )
        assistant_message_id = assistant_cursor.lastrowid
        persist_memory_from_history(
            db,
            conversation_id,
            history,
            user_message_id,
            content,
            assistant_message_id,
            answer,
        )
        db.execute(
            "UPDATE conversations SET updated_at=datetime('now','localtime') WHERE id=?",
            (conversation_id,),
        )

    return {
        "user_message": content,
        "user_message_id": user_message_id,
        "assistant_message": answer,
        "assistant_message_id": assistant_message_id,
        "provider": provider,
        "source": "sqlite" if literal_message_reply is not None else provider,
    }
