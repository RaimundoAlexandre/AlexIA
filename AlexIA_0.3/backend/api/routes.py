import threading
import time
from contextlib import contextmanager

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from backend.core.database import connect
from backend.learning.store import (
    build_learning_context,
    record_feedback,
    record_research_event,
    record_user_observation,
    get_preferred_search_backend,
    review_learning_observation,
)
from backend.research.service import (
    ResearchError,
    build_research_context,
    build_research_query,
    classify_research_category,
    contains_sensitive_query,
    extract_youtube_channel_reference,
    filter_youtube_results_for_channel,
    enrich_research_results,
    format_sources_markdown,
    infer_search_scope,
    is_latest_video_request,
    is_channel_lookup_request,
    extract_youtube_channel_name,
    read_web_page,
    search_web,
    should_research,
)
from backend.research.youtube_provider import (
    LatestVideo,
    YouTubeLookupError,
    fetch_channel_info,
    fetch_latest_video,
    format_channel_info_answer,
    format_latest_video_answer,
)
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


class FeedbackInput(BaseModel):
    rating: int = Field(ge=-1, le=1)
    comment: str = Field(default="", max_length=1000)


class ResearchInput(BaseModel):
    query: str = Field(min_length=2, max_length=500)
    scope: str = Field(default="auto", pattern="^(auto|web|youtube|news)$")
    limit: int = Field(default=5, ge=1, le=10)


class ResearchReadInput(BaseModel):
    url: str = Field(min_length=8, max_length=2048)


class LearningObservationReviewInput(BaseModel):
    status: str = Field(pattern="^(confirmed|rejected)$")


@router.get("/health")
def health():
    return {"status": "ok", "app": "AlexIA", "version": "0.4.0"}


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


@router.post("/research/search")
def research_search(payload: ResearchInput):
    """Executa uma pesquisa externa solicitada explicitamente."""
    if contains_sensitive_query(payload.query):
        raise HTTPException(
            status_code=422,
            detail=(
                "A consulta parece conter dados pessoais ou identificadores. "
                "A AlexIA não enviou essa informação ao mecanismo externo. "
                "Reformule a pesquisa sem esses dados."
            ),
        )
    try:
        return search_web(payload.query, scope=payload.scope, limit=payload.limit)
    except ResearchError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post("/research/read")
def research_read(payload: ResearchReadInput):
    """Extrai o texto principal de uma página pública e validada."""
    if contains_sensitive_query(payload.url):
        raise HTTPException(
            status_code=422,
            detail="O endereço parece conter dados pessoais ou identificadores; a AlexIA não o acessou.",
        )
    try:
        return read_web_page(payload.url)
    except ResearchError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post("/messages/{message_id}/feedback")
def message_feedback(message_id: int, payload: FeedbackInput):
    """Registra uma avaliação explícita para uma resposta da AlexIA."""
    if payload.rating not in (-1, 1):
        raise HTTPException(status_code=422, detail="Use 1 para útil ou -1 para não útil.")
    try:
        with connect() as db:
            result = record_feedback(
                db, message_id, payload.rating, payload.comment
            )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"saved": True, **result}


@router.get("/learning/preferences")
def learning_preferences():
    """Lista preferências gerais armazenadas localmente."""
    with connect() as db:
        rows = db.execute(
            """
            SELECT id, content, status, source_conversation_id,
                   source_message_id, created_at, updated_at
            FROM learned_preferences
            ORDER BY updated_at DESC, id DESC
            """
        ).fetchall()
    return [dict(row) for row in rows]


@router.delete("/learning/preferences/{preference_id}")
def delete_learning_preference(preference_id: int):
    """Remove uma preferência da memória global."""
    with connect() as db:
        cursor = db.execute(
            "DELETE FROM learned_preferences WHERE id=?",
            (preference_id,),
        )
    if cursor.rowcount == 0:
        raise HTTPException(status_code=404, detail="Preferência aprendida não encontrada.")
    return {"deleted": True, "id": preference_id}


@router.get("/learning/observations")
def learning_observations(status: str = Query(default="pending", pattern="^(pending|confirmed|rejected)$")):
    """Lista observações de aprendizagem para revisão explícita."""
    with connect() as db:
        rows = db.execute(
            """
            SELECT id, observation_type, content, status, created_at, updated_at
            FROM learning_observations
            WHERE status=?
            ORDER BY created_at DESC, id DESC
            LIMIT 100
            """,
            (status,),
        ).fetchall()
    return [dict(row) for row in rows]


@router.put("/learning/observations/{observation_id}")
def review_observation(
    observation_id: int,
    payload: LearningObservationReviewInput,
):
    """Confirma ou rejeita uma correção pendente, sem promoção automática."""
    try:
        with connect() as db:
            result = review_learning_observation(
                db, observation_id, payload.status
            )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"saved": True, **result}


@router.get("/learning/tool-performance")
def learning_tool_performance(category: str | None = Query(default=None, max_length=40)):
    """Mostra métricas agregadas, sem expor as consultas privadas."""
    with connect() as db:
        if category:
            rows = db.execute(
                """
                SELECT re.category, re.provider,
                       COUNT(*) AS searches,
                       SUM(re.success) AS successful,
                       ROUND(AVG(re.latency_ms), 1) AS average_latency_ms,
                       ROUND(AVG(re.success), 3) AS success_rate
                FROM research_events AS re
                WHERE re.category=?
                GROUP BY re.category,re.provider
                ORDER BY success_rate DESC, average_latency_ms ASC
                """,
                (category,),
            ).fetchall()
        else:
            rows = db.execute(
                """
                SELECT re.category, re.provider,
                       COUNT(*) AS searches,
                       SUM(re.success) AS successful,
                       ROUND(AVG(re.latency_ms), 1) AS average_latency_ms,
                       ROUND(AVG(re.success), 3) AS success_rate
                FROM research_events AS re
                GROUP BY re.category,re.provider
                ORDER BY re.category, success_rate DESC, average_latency_ms ASC
                """
            ).fetchall()
    return [dict(row) for row in rows]


@router.get("/learning/summary")
def learning_summary():
    """Retorna indicadores de aprendizagem sem expor conteúdo privado."""
    with connect() as db:
        feedback = db.execute(
            "SELECT COUNT(*) AS total, "
            "SUM(CASE WHEN rating=1 THEN 1 ELSE 0 END) AS positive, "
            "SUM(CASE WHEN rating=-1 THEN 1 ELSE 0 END) AS negative "
            "FROM assistant_feedback"
        ).fetchone()
        preferences = db.execute(
            "SELECT COUNT(*) FROM learned_preferences WHERE status='confirmed'"
        ).fetchone()[0]
        pending = db.execute(
            "SELECT COUNT(*) FROM learning_observations WHERE status='pending'"
        ).fetchone()[0]
        research = db.execute(
            "SELECT COUNT(*) AS total, "
            "SUM(CASE WHEN success=1 THEN 1 ELSE 0 END) AS successful "
            "FROM research_events"
        ).fetchone()
    return {
        "feedback": {
            "total": feedback["total"] or 0,
            "positive": feedback["positive"] or 0,
            "negative": feedback["negative"] or 0,
        },
        "confirmed_preferences": preferences,
        "pending_observations": pending,
        "research": {
            "total": research["total"] or 0,
            "successful": research["successful"] or 0,
        },
    }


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
            "SELECT id,role,content,created_at,generation_status,generation_error,"
            "(SELECT rating FROM assistant_feedback "
            "WHERE assistant_message_id=messages.id) AS feedback_rating "
            "FROM messages WHERE conversation_id=? ORDER BY id",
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


def _mark_generation_failed(message_id: int, error: str) -> None:
    detail = (str(error).strip() or "Falha desconhecida na geração.")[:1200]
    with connect() as db:
        db.execute(
            "UPDATE messages SET generation_status='failed',generation_error=? "
            "WHERE id=? AND role='user'",
            (detail, message_id),
        )


def _send_message(
    conversation_id: int,
    payload: MessageInput,
    *,
    provider: str,
    queue_ticket: GenerationTicket | None,
    retry_message_id: int | None = None,
):
    content = payload.content.strip()
    if not content:
        raise HTTPException(status_code=422, detail="A mensagem não pode estar vazia")

    # Persiste a pergunta primeiro, de forma independente da geração.
    if retry_message_id is None:
        with connect() as db:
            conversation = db.execute(
                "SELECT id FROM conversations WHERE id=?", (conversation_id,)
            ).fetchone()
            if conversation is None:
                raise HTTPException(status_code=404, detail="Conversa não encontrada")

            rows = db.execute(
                "SELECT id,role,content FROM messages "
                "WHERE conversation_id=? ORDER BY id",
                (conversation_id,),
            ).fetchall()
            history = [dict(row) for row in rows]

            cursor = db.execute(
                "INSERT INTO messages("
                "conversation_id,role,content,generation_status"
                ") VALUES(?,?,?,'pending')",
                (conversation_id, "user", content),
            )
            user_message_id = cursor.lastrowid

            if not history:
                title = content[:48] + ("…" if len(content) > 48 else "")
                db.execute(
                    "UPDATE conversations SET title=?,"
                    "updated_at=datetime('now','localtime') WHERE id=?",
                    (title, conversation_id),
                )
    else:
        # Retry reutiliza a pergunta anterior, sem duplicá-la.
        with connect() as db:
            conversation = db.execute(
                "SELECT id FROM conversations WHERE id=?", (conversation_id,)
            ).fetchone()
            if conversation is None:
                raise HTTPException(status_code=404, detail="Conversa não encontrada")

            saved = db.execute(
                "SELECT id,role,content,generation_status FROM messages "
                "WHERE id=? AND conversation_id=?",
                (retry_message_id, conversation_id),
            ).fetchone()
            if saved is None or saved["role"] != "user":
                raise HTTPException(status_code=404, detail="Mensagem não encontrada")
            if saved["generation_status"] != "failed":
                raise HTTPException(
                    status_code=409,
                    detail="Somente mensagens com falha podem ser tentadas novamente.",
                )

            latest = db.execute(
                "SELECT MAX(id) FROM messages WHERE conversation_id=?",
                (conversation_id,),
            ).fetchone()[0]
            if latest != retry_message_id:
                raise HTTPException(
                    status_code=409,
                    detail="Existem mensagens posteriores. Não é possível repetir.",
                )

            content = saved["content"]
            user_message_id = retry_message_id
            rows = db.execute(
                "SELECT id,role,content FROM messages "
                "WHERE conversation_id=? AND id<>? ORDER BY id",
                (conversation_id, retry_message_id),
            ).fetchall()
            history = [dict(row) for row in rows]
            db.execute(
                "UPDATE messages SET generation_status='pending',"
                "generation_error=NULL WHERE id=?",
                (user_message_id,),
            )

    # A preparação do contexto também fica protegida. Qualquer falha posterior
    # à gravação inicial deve deixar a pergunta marcada como failed.
    try:
        with connect() as db:
            literal_message_reply = build_literal_message_reply(
                db, conversation_id, content
            )
            if literal_message_reply is None:
                referenced_message_context, referenced_message_characters = (
                    build_requested_message_context(db, conversation_id, content)
                )
            else:
                referenced_message_context, referenced_message_characters = "", 0
            memory_context = build_memory_context(
                db, conversation_id, history, content
            )
            learning_context = build_learning_context(db)

        if learning_context:
            memory_context = "\n\n".join(
                part for part in (memory_context, learning_context) if part
            )

        model_history = history + [{"role": "user", "content": content}]
        research_requested = should_research(content)
        research_payload = None
        research_error = None
        research_backend_metrics = []
        research_latency_ms = 0
        research_scope = "none"
        research_category = classify_research_category(content)
        research_backend = "auto"
        research_context = None
        youtube_direct_answer = None

        if research_requested:
            if provider != "local":
                research_error = (
                    "A pesquisa foi solicitada, mas o provedor de demonstração está ativo. "
                    "Selecione o modelo local nas configurações para pesquisar e analisar fontes."
                )
            elif contains_sensitive_query(content):
                research_error = (
                    "A pesquisa não foi enviada porque a consulta parece conter dados pessoais "
                    "ou identificadores. Reformule sem esses dados."
                )
                research_scope = "blocked_privacy"
            else:
                started_at = time.perf_counter()
                selected_scope = infer_search_scope(content)
                research_scope = selected_scope
                try:
                    if selected_scope == "youtube" and is_latest_video_request(content):
                        channel_reference = extract_youtube_channel_reference(content, history)
                        channel_name = extract_youtube_channel_name(content)
                        target = channel_reference or channel_name
                        if target:
                            youtube_started = time.perf_counter()
                            try:
                                latest_video = fetch_latest_video(target)
                                youtube_direct_answer = format_latest_video_answer(latest_video)
                                research_backend = "youtube_html"
                                research_payload = {
                                    "provider": "youtube_html",
                                    "scope": "youtube",
                                    "backend": "youtube_html",
                                    "results": [latest_video.to_dict()],
                                    "count": 1,
                                }
                                research_latency_ms = int(
                                    (time.perf_counter() - youtube_started) * 1000
                                )
                                research_backend_metrics = [{
                                    "backend": "youtube_html",
                                    "result_count": 1,
                                    "success": True,
                                    "latency_ms": research_latency_ms,
                                }]
                            except YouTubeLookupError as exc:
                                research_backend = "youtube_html"
                                research_payload = {
                                    "provider": "youtube_html",
                                    "scope": "youtube",
                                    "backend": "youtube_html",
                                    "results": exc.candidates,
                                    "count": len(exc.candidates),
                                }
                                research_latency_ms = int(
                                    (time.perf_counter() - youtube_started) * 1000
                                )
                                if exc.reason == "ambiguous_channel" and exc.candidates:
                                    choices = "\n".join(
                                        f'- [{item["title"]}]({item["url"]})'
                                        for item in exc.candidates
                                    )
                                    youtube_direct_answer = (
                                        "Encontrei mais de um canal com esse nome. "
                                        "Qual deles é o correto?\n\n" + choices
                                    )
                                    research_backend_metrics = [{
                                        "backend": "youtube_html",
                                        "result_count": len(exc.candidates),
                                        "success": True,
                                        "latency_ms": research_latency_ms,
                                    }]
                                else:
                                    research_error = str(exc)
                                    research_backend_metrics = [{
                                        "backend": "youtube_html",
                                        "result_count": 0,
                                        "success": False,
                                        "latency_ms": research_latency_ms,
                                    }]
                        else:
                            research_error = (
                                "Não identifiquei o nome do canal nem um link na conversa. "
                                "Informe o nome do canal ou envie o link uma vez."
                            )
                    elif selected_scope == "youtube" and is_channel_lookup_request(content):
                        channel_reference = extract_youtube_channel_reference(content, history)
                        channel_name = extract_youtube_channel_name(content)
                        target = channel_reference or channel_name
                        if target:
                            youtube_started = time.perf_counter()
                            try:
                                channel_info = fetch_channel_info(target)
                                youtube_direct_answer = format_channel_info_answer(channel_info)
                                research_backend = "youtube_html"
                                research_payload = {
                                    "provider": "youtube_html",
                                    "scope": "youtube",
                                    "backend": "youtube_html",
                                    "results": [channel_info.to_dict()],
                                    "count": 1,
                                }
                                research_latency_ms = int(
                                    (time.perf_counter() - youtube_started) * 1000
                                )
                                research_backend_metrics = [{
                                    "backend": "youtube_html",
                                    "result_count": 1,
                                    "success": True,
                                    "latency_ms": research_latency_ms,
                                }]
                            except YouTubeLookupError as exc:
                                research_backend = "youtube_html"
                                research_payload = {
                                    "provider": "youtube_html",
                                    "scope": "youtube",
                                    "backend": "youtube_html",
                                    "results": exc.candidates,
                                    "count": len(exc.candidates),
                                }
                                research_latency_ms = int(
                                    (time.perf_counter() - youtube_started) * 1000
                                )
                                if exc.reason == "ambiguous_channel" and exc.candidates:
                                    choices = "\n".join(
                                        f'- [{item["title"]}]({item["url"]})'
                                        for item in exc.candidates
                                    )
                                    youtube_direct_answer = (
                                        "Encontrei mais de um canal com esse nome. "
                                        "Qual deles é o correto?\n\n" + choices
                                    )
                                    research_backend_metrics = [{
                                        "backend": "youtube_html",
                                        "result_count": len(exc.candidates),
                                        "success": True,
                                        "latency_ms": research_latency_ms,
                                    }]
                                else:
                                    research_error = str(exc)
                                    research_backend_metrics = [{
                                        "backend": "youtube_html",
                                        "result_count": 0,
                                        "success": False,
                                        "latency_ms": research_latency_ms,
                                    }]
                        else:
                            research_error = (
                                "Não identifiquei qual canal você deseja pesquisar. "
                                "Informe o nome do canal ou envie seu link."
                            )
                    else:
                        with connect() as db:
                            research_backend = get_preferred_search_backend(
                                db, research_category, selected_scope
                            )
                        search_query = build_research_query(content, history)
                        research_payload = search_web(
                            search_query,
                            scope=selected_scope,
                            limit=10 if selected_scope == "youtube" else 6,
                            backend=research_backend,
                        )
                        research_backend_metrics = research_payload.get("backend_metrics", [])
                        research_scope = research_payload["scope"]
                        research_backend = research_payload["backend"]
                        if research_payload["results"]:
                            if selected_scope == "youtube":
                                channel_reference = extract_youtube_channel_reference(
                                    content, history
                                )
                                if channel_reference:
                                    research_payload["results"] = filter_youtube_results_for_channel(
                                        research_payload["results"], channel_reference
                                    )
                                    if not research_payload["results"]:
                                        research_error = (
                                            "A pesquisa encontrou vídeos, mas não conseguiu confirmar "
                                            "que pertencem ao canal indicado pelo usuário. "
                                            "Não vou atribuir vídeos a esse canal sem confirmação."
                                        )
                            if research_payload["results"]:
                                research_payload["results"] = enrich_research_results(
                                    research_payload["results"], selected_scope, max_pages=2
                                )
                                research_context = build_research_context(
                                    research_payload["results"]
                                )
                        else:
                            research_error = (
                                "A pesquisa foi executada, mas o mecanismo não retornou resultados."
                            )
                except ResearchError as exc:
                    research_error = str(exc)
                    research_backend_metrics = getattr(exc, "backend_metrics", [])
                    research_scope = getattr(exc, "scope", None) or research_scope
                    research_category = getattr(exc, "category", None) or research_category
                finally:
                    if not research_latency_ms:
                        research_latency_ms = int(
                            (time.perf_counter() - started_at) * 1000
                        )

        if research_requested and research_error:
            answer = (
                "Não consegui concluir a pesquisa externa. "
                + research_error
                + " Não consultei fontes utilizáveis e não vou inventar resultados."
            )
        elif youtube_direct_answer:
            answer = youtube_direct_answer
        elif research_requested and research_payload and not research_payload["results"]:
            answer = (
                "A pesquisa foi executada, mas não encontrei resultados utilizáveis. "
                "Tente reformular o assunto ou utilizar outros termos."
            )
        elif literal_message_reply is not None and not research_requested:
            answer = literal_message_reply
        elif provider == "local":
            if queue_ticket is None:
                raise RuntimeError("Solicitação local sem reserva na fila FIFO.")
            with local_generation_queue.acquire(queue_ticket):
                generation_options = {"memory_context": memory_context}
                if referenced_message_context:
                    generation_options.update(
                        referenced_message_characters=max(
                            referenced_message_characters, 1
                        ),
                        referenced_message_context=referenced_message_context,
                    )
                if research_context:
                    generation_options["research_context"] = research_context
                answer = generate_local_reply(model_history, **generation_options)
            if research_payload and research_payload["results"] and not youtube_direct_answer:
                answer += format_sources_markdown(research_payload["results"])
        elif research_requested:
            answer = (
                "A pesquisa externa está disponível no modo com modelo local. "
                "Selecione o provedor local para que a AlexIA possa analisar os resultados."
            )
        else:
            answer = generate_demo_reply(content)

        # A conclusão da pergunta e a inserção da resposta são atômicas.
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

            db.execute(
                "UPDATE messages SET generation_status='completed',"
                "generation_error=NULL WHERE id=? AND conversation_id=?",
                (user_message_id, conversation_id),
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
            previous_assistant = next(
                (
                    message["id"]
                    for message in reversed(history)
                    if message.get("role") == "assistant"
                ),
                None,
            )
            record_user_observation(
                db,
                conversation_id,
                user_message_id,
                content,
                related_assistant_message_id=previous_assistant,
            )
            if research_requested and provider == "local" and research_scope != "blocked_privacy":
                backend_metrics = research_backend_metrics
                if backend_metrics:
                    any_backend_succeeded = any(
                        metric["success"] for metric in backend_metrics
                    )
                    for metric in backend_metrics:
                        feedback_message_id = (
                            assistant_message_id
                            if metric["success"] or not any_backend_succeeded
                            else None
                        )
                        record_research_event(
                            db,
                            conversation_id,
                            user_message_id,
                            feedback_message_id,
                            research_category,
                            f"{(research_payload or {}).get('provider', 'ddgs')}:{metric['backend']}",
                            metric["result_count"],
                            metric["success"],
                            metric.get("latency_ms", research_latency_ms),
                        )
                else:
                    record_research_event(
                        db,
                        conversation_id,
                        user_message_id,
                        assistant_message_id,
                        research_category,
                        f"{(research_payload or {}).get('provider', 'ddgs')}:{research_backend}",
                        0,
                        False,
                        research_latency_ms,
                    )
            db.execute(
                "UPDATE conversations SET updated_at=datetime('now','localtime') "
                "WHERE id=?",
                (conversation_id,),
            )

    except LocalModelError as exc:
        _mark_generation_failed(user_message_id, str(exc))
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        _mark_generation_failed(user_message_id, str(exc))
        raise

    return {
        "user_message": content,
        "user_message_id": user_message_id,
        "assistant_message": answer,
        "assistant_message_id": assistant_message_id,
        "provider": provider,
        "source": (
            "research" if research_requested and research_payload and research_payload["results"]
            else "sqlite" if literal_message_reply is not None and not research_requested
            else provider
        ),
    }


@router.post("/conversations/{conversation_id}/messages/{message_id}/retry")
def retry_message(conversation_id: int, message_id: int):
    with _conversation_operation(conversation_id, "generation"):
        with connect() as db:
            message = db.execute(
                "SELECT id,role,content,generation_status FROM messages "
                "WHERE id=? AND conversation_id=?",
                (message_id, conversation_id),
            ).fetchone()
            if message is None or message["role"] != "user":
                raise HTTPException(status_code=404, detail="Mensagem não encontrada")
            if message["generation_status"] != "failed":
                raise HTTPException(
                    status_code=409,
                    detail="Esta mensagem não está marcada como falha.",
                )
            latest = db.execute(
                "SELECT MAX(id) FROM messages WHERE conversation_id=?",
                (conversation_id,),
            ).fetchone()[0]
            if latest != message_id:
                raise HTTPException(
                    status_code=409,
                    detail="Existem mensagens posteriores. Não é possível repetir.",
                )
            content = message["content"]

        provider = get_config().get("provider", "demo")
        ticket: GenerationTicket | None = None
        if provider == "local":
            try:
                ticket = local_generation_queue.enqueue(conversation_id)
            except GenerationQueueFull as exc:
                raise HTTPException(status_code=429, detail=str(exc)) from exc
            except GenerationQueueShuttingDown as exc:
                raise HTTPException(status_code=503, detail=str(exc)) from exc

        try:
            return _send_message(
                conversation_id,
                MessageInput(content=content),
                provider=provider,
                queue_ticket=ticket,
                retry_message_id=message_id,
            )
        finally:
            if ticket is not None:
                local_generation_queue.cancel(ticket)

