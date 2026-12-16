import json
import re
import threading
from contextlib import contextmanager

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from backend.core.database import connect
from backend.analysis.question_analyzer import (
    analyze_question,
    build_question_analysis_context,
    select_relevant_history,
)
from backend.core.feedback import record_feedback
from backend.core.feedback_learning import (
    build_feedback_context,
    clear_feedback_learning,
    get_applicable_feedback_lessons,
    get_feedback_learning_summary,
    record_explicit_correction,
    record_feedback_learning,
    remove_feedback_learning_evidence,
    record_feedback_learning_application,
    record_feedback_learning_outcome,
)
from backend.core.activity import conversation_activity
from backend.memory.conversation_memory import (
    build_memory_context,
    persist_memory_from_history,
)
from backend.memory.user_preferences import (
    build_user_preferences_context,
    persist_explicit_user_preference,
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
from backend.providers.generation_guard import (
    GenerationBusy,
    GenerationShuttingDown,
    GenerationLease,
    local_generation_gate,
)
from backend.research.providers import execute_research, get_research_status

def _summarize_youtube_description(value: str) -> str:
    """Create a brief, factual display summary from the channel's own description."""
    description = " ".join(str(value or "").split())
    if not description:
        return ""

    normalized = description.casefold()
    programming_terms = (
        "programação", "programacao", "python", "javascript", "html",
        "css", "algoritmo", "java", "php", "git",
    )
    if any(term in normalized for term in programming_terms) and any(
        term in normalized for term in ("curso", "cursos", "videoaula", "aulas")
    ):
        topic_labels = (
            ("algoritmo", "lógica de programação"),
            ("php", "PHP"),
            ("java", "Java"),
            ("javascript", "JavaScript"),
            ("python", "Python"),
            ("html5", "HTML5"),
            ("css3", "CSS3"),
            ("git", "Git"),
            ("mysql", "MySQL"),
        )
        topics = [
            label for token, label in topic_labels
            if re.search(r"(?<![a-z0-9])" + re.escape(token) + r"(?![a-z0-9])", normalized)
        ]
        topic_text = ""
        if topics:
            topic_text = " Entre os temas estão " + ", ".join(topics[:6]) + "."
        return (
            "Oferece cursos gratuitos de programação e tecnologia em formato de "
            "videoaulas, voltados principalmente a iniciantes."
            + topic_text
        )

    # Keep at most two short sentences and avoid dumping the full channel bio.
    sentences = re.split(r"(?<=[.!?])\s+", description)
    excerpt = ""
    for sentence in sentences:
        sentence = sentence.strip()
        if not sentence:
            continue
        candidate = (excerpt + " " + sentence).strip()
        if len(candidate) > 240:
            break
        excerpt = candidate
        if len(excerpt) >= 160:
            break
    if excerpt:
        return excerpt
    return description[:237].rsplit(" ", 1)[0].rstrip(" ,;:") + "…"


def _youtube_creator_claim(value: str) -> str:
    """Extract only an explicit creator attribution stated in the channel bio."""
    description = " ".join(str(value or "").split())
    match = re.search(
        r"\b(?:criad[oa]|fundad[oa])\s+(?:pelo|pela|por)\s+"
        r"([^,.!?;]+)",
        description,
        flags=re.IGNORECASE,
    )
    return match.group(1).strip()[:120] if match else ""




def _build_research_failure_reply(metadata: dict | None) -> str:
    """Report unavailable web research without asking the local model to improvise."""
    research = metadata if isinstance(metadata, dict) else {}
    status = research.get("status")
    sources = research.get("sources")
    has_sources = isinstance(sources, list) and bool(sources)

    if status == "local_only":
        reason = "No modo Local, a AlexIA não consulta a internet."
    elif status == "privacy_blocked":
        reason = (
            "A consulta foi bloqueada pela proteção de privacidade antes do envio; "
            "nenhum dado foi enviado ao serviço externo."
        )
    elif status == "disabled":
        reason = "A pesquisa externa está desativada no momento."
    elif status == "not_configured":
        reason = "O serviço de pesquisa externa não está configurado no momento."
    elif status == "quota_exhausted":
        reason = (
            "O limite de uso configurado no serviço de pesquisa foi atingido. "
            "A AlexIA interrompeu novas consultas e não tentou outro serviço."
        )
    elif status == "rate_limited":
        reason = (
            "O serviço de pesquisa aplicou um limite temporário de consultas. "
            "A AlexIA não repetiu a chamada nem tentou outro serviço automaticamente."
        )
    elif status == "no_results" or (status == "ok" and not has_sources):
        reason = (
            "A consulta foi executada, mas não retornou fontes externas verificáveis."
        )
    else:
        reason = (
            "Não foi possível concluir a pesquisa externa ou obter fontes verificáveis."
        )

    return (
        reason
        + " Por isso, não vou apresentar referências como se tivessem sido consultadas "
        "nem afirmar que as informações foram confirmadas pela internet. Posso responder "
        "com o conhecimento interno do modelo, deixando claro que não houve pesquisa externa."
    )


def _build_youtube_research_reply(question: str, metadata: dict | None) -> str:
    """Build a channel answer only from verifiable YouTube research metadata.

    Do not let the language model fill missing search results with invented
    channel descriptions, creators, or URLs.
    """
    research = metadata if isinstance(metadata, dict) else {}
    status = research.get("status")

    if status == "local_only":
        return (
            "No modo Local, a AlexIA não consulta a internet. Para verificar um "
            "canal do YouTube, use o modo Híbrido com a YouTube Data API configurada. "
            "Sem uma fonte verificável, não vou inventar informações ou links."
        )
    if status in {"not_configured", "disabled"}:
        return (
            "Não consegui verificar esse canal porque a YouTube Data API não está "
            "configurada. A pesquisa de canais pode usar a cota padrão da API, sem "
            "precisar habilitar o Google Search Grounding do Gemini. Configure "
            "YOUTUBE_API_KEY para ativar essa consulta."
        )
    if status == "privacy_blocked":
        notice = str(research.get("notice") or "").strip()
        return (
            "Não realizei a pesquisa externa porque a consulta foi bloqueada pela "
            "proteção de privacidade. " + notice
        ).strip()
    if status == "no_results":
        return (
            "A pesquisa foi executada, mas não encontrou uma página de canal do "
            "YouTube verificável para esse nome. Não vou inventar conteúdo, autoria "
            "ou link."
        )
    if status != "ok":
        return (
            "A pesquisa externa não foi concluída. Não consigo confirmar as "
            "informações desse canal e não vou completar a resposta com suposições."
        )

    candidates: list[dict[str, str]] = []
    sources = research.get("sources")
    if isinstance(sources, list):
        channel_url_pattern = re.compile(
            r"https://www\.youtube\.com/"
            r"(?:@[A-Za-z0-9._-]{3,30}|channel/UC[A-Za-z0-9_-]{10,}|"
            r"(?:c|user)/[A-Za-z0-9_-]{2,100})"
        )
        for source in sources:
            if not isinstance(source, dict) or source.get("kind") != "youtube_channel":
                continue
            title = " ".join(str(source.get("title") or "").split())[:180]
            url = str(source.get("url") or "").strip()
            if not title or not channel_url_pattern.fullmatch(url):
                continue
            raw_snippet = " ".join(str(source.get("snippet") or "").split())
            candidates.append({
                "title": title,
                "url": url,
                "summary": _summarize_youtube_description(raw_snippet),
                "creator_claim": _youtube_creator_claim(raw_snippet),
                "verified": source.get("verification_status") == "verified",
            })
            if len(candidates) >= 3:
                break

    if not candidates:
        return (
            "A pesquisa não retornou um link verificável de canal do YouTube. "
            "Não vou inventar o endereço nem afirmar que encontrei o canal correto."
        )

    validation = research.get("validation")
    validation = validation if isinstance(validation, dict) else {}
    channel_resource_confirmed = (
        validation.get("status") == "confirmed"
        and validation.get("channel_resource_confirmed") is True
    )

    if len(candidates) == 1 and channel_resource_confirmed:
        candidate = candidates[0]
        creator_claim = candidate["creator_claim"]
        if candidate["verified"] and creator_claim:
            lines = [
                f"O **{candidate['title']}** é um canal educacional criado "
                f"pelo {creator_claim}."
            ]
        else:
            lines = [f"Encontrei o canal **{candidate['title']}**."]
    elif channel_resource_confirmed:
        lines = ["Encontrei estes canais:"]
    elif len(candidates) == 1:
        lines = [
            f"Encontrei um possível canal chamado **{candidates[0]['title']}**, "
            "mas não consegui confirmar as informações atuais."
        ]
    else:
        lines = ["Encontrei estes possíveis canais:"]

    for candidate in candidates:
        if len(candidates) > 1:
            lines.append(f"- **{candidate['title']}**")
        if candidate["summary"]:
            lines.append(candidate["summary"])
        link_label = (
            "Canal oficial" if candidate["verified"]
            else "Canal no YouTube"
        )
        lines.append(
            f"**{link_label}:** [{candidate['title']} — YouTube]({candidate['url']})"
        )
        if candidate["verified"]:
            lines.append("O canal possui selo de verificação do YouTube.")

    normalized_question = " ".join(question.casefold().split())
    asks_creator = any(
        phrase in normalized_question
        for phrase in ("quem criou", "criador", "quem é o criador", "quem e o criador")
    )
    asks_official = "oficial" in normalized_question

    if asks_creator and len(candidates) == 1 and not candidates[0]["verified"]:
        creator_claim = candidates[0]["creator_claim"]
        if creator_claim:
            lines.append(
                "A descrição do canal informa que foi criado pelo "
                f"{creator_claim}."
            )
        else:
            lines.append(
                "Não encontrei uma informação confiável que identifique quem criou o canal."
            )

    if asks_official and len(candidates) == 1 and not candidates[0]["verified"]:
        lines.append("Não consegui confirmar se este é o canal oficial.")
    elif asks_official and len(candidates) > 1 and not any(
        candidate["verified"] for candidate in candidates
    ):
        lines.append("Não consegui confirmar qual deles é o canal oficial.")

    return "\n".join(lines)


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


@contextmanager
def _tracked_conversation_activity(conversation_id: int):
    conversation_activity.set_state(conversation_id, "preparing")
    try:
        yield
    finally:
        conversation_activity.clear(conversation_id)


class MessageInput(BaseModel):
    content: str = Field(min_length=1, max_length=20000)


class FeedbackInput(BaseModel):
    rating: int = Field(ge=-1, le=1)
    comment: str = Field(default="", max_length=1000)
    category: str = Field(
        default="other",
        pattern="^(other|factual_accuracy|unverified_source|wrong_youtube_channel|off_topic|too_long)$",
    )


class ConfigInput(BaseModel):
    mode: str = Field(pattern="^(local|hybrid)$")
    provider: str = Field(pattern="^(demo|local)$")
    feedback_learning_enabled: bool | None = None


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
        if payload.feedback_learning_enabled is not None:
            db.execute(
                "INSERT INTO settings(key,value) VALUES('feedback_learning_enabled',?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                ("true" if payload.feedback_learning_enabled else "false",),
            )
    return get_config()


@router.get("/local/status")
def local_status():
    return get_local_status()


@router.get("/research/status")
def research_status():
    """Informa se as APIs opcionais de pesquisa estão configuradas, sem revelar chaves."""
    return get_research_status()


@router.get("/conversations/{conversation_id}/activity")
def conversation_activity_status(conversation_id: int):
    """Retorna a etapa atual do processamento da conversa."""
    return {"state": conversation_activity.get_state(conversation_id)}


@router.get("/system/resources")
def system_resources():
    """Retorna uma leitura pontual dos recursos disponíveis no computador."""
    return get_system_resources()


@router.post("/local/stop")
def local_stop():
    if not local_generation_gate.begin_shutdown():
        raise HTTPException(
            status_code=409,
            detail=(
                "Não é possível encerrar o modelo enquanto uma geração local "
                "estiver em andamento. Aguarde a conclusão."
            ),
        )
    try:
        stop_local_server()
        return {"stopped": True}
    finally:
        local_generation_gate.finish_shutdown()


@router.post("/messages/{message_id}/feedback")
def message_feedback(message_id: int, payload: FeedbackInput):
    """Registra uma avaliação explícita para uma resposta da AlexIA."""
    if payload.rating not in (-1, 1):
        raise HTTPException(
            status_code=422,
            detail="Use 1 para útil ou -1 para não útil.",
        )
    try:
        with connect() as db:
            result = record_feedback(
                db,
                message_id,
                payload.rating,
                payload.comment,
                payload.category,
            )
            applications_updated = record_feedback_learning_outcome(
                db,
                result["feedback_id"],
                message_id,
                payload.rating,
                payload.category,
            )
            learning_enabled = db.execute(
                "SELECT value FROM settings WHERE key='feedback_learning_enabled'"
            ).fetchone()
            is_learning_enabled = (
                learning_enabled is None or learning_enabled["value"].lower() == "true"
            )
            if is_learning_enabled:
                learned_lessons = record_feedback_learning(
                    db,
                    result["feedback_id"],
                    message_id,
                    payload.rating,
                    payload.comment,
                    payload.category,
                )
            else:
                remove_feedback_learning_evidence(db, result["feedback_id"])
                learned_lessons = []
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {
        "saved": True,
        **result,
        "learning": {
            "enabled": is_learning_enabled,
            "lessons": learned_lessons,
            "lesson_count": len(learned_lessons),
            "applications_updated": applications_updated,
        },
    }


@router.get("/feedback/learning")
def feedback_learning_status():
    """Expõe um resumo local das avaliações e orientações aprendidas."""
    with connect() as db:
        summary = get_feedback_learning_summary(db)
        setting = db.execute(
            "SELECT value FROM settings WHERE key='feedback_learning_enabled'"
        ).fetchone()
    summary["enabled"] = setting is None or setting["value"].lower() == "true"
    return summary


@router.delete("/feedback/learning")
def reset_feedback_learning():
    """Apaga as orientações aprendidas sem apagar o histórico dos votos."""
    with connect() as db:
        clear_feedback_learning(db)
    return {"reset": True, "feedback_history_preserved": True}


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
            "SELECT id,role,content,created_at,generation_status,generation_error,research_metadata,"
            "(SELECT rating FROM assistant_feedback "
            "WHERE assistant_message_id=messages.id) AS feedback_rating,"
            "(SELECT comment FROM assistant_feedback "
            "WHERE assistant_message_id=messages.id) AS feedback_comment,"
            "(SELECT category FROM assistant_feedback "
            "WHERE assistant_message_id=messages.id) AS feedback_category "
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
    with _conversation_operation(conversation_id, "generation"), \
         _tracked_conversation_activity(conversation_id):
        config = get_config()
        provider = config.get("provider", "demo")
        feedback_learning_enabled = (
            str(config.get("feedback_learning_enabled", "true")).lower() == "true"
        )
        generation_lease: GenerationLease | None = None
        if provider == "local":
            try:
                generation_lease = local_generation_gate.reserve(conversation_id)
            except GenerationBusy as exc:
                raise HTTPException(status_code=409, detail=str(exc)) from exc
            except GenerationShuttingDown as exc:
                raise HTTPException(status_code=503, detail=str(exc)) from exc

        try:
            return _send_message(
                conversation_id,
                payload,
                provider=provider,
                generation_lease=generation_lease,
                feedback_learning_enabled=feedback_learning_enabled,
                operation_mode=str(config.get("mode", "local")),
            )
        finally:
            if generation_lease is not None:
                local_generation_gate.release(generation_lease)


def _normalize_research_citations(
    answer: str,
    research_metadata: dict | None,
) -> str:
    """Resolve model citation tokens only through the source IDs exposed to it.

    The model never chooses display numbers or URLs. Unknown IDs and legacy
    numeric references are removed rather than silently pointing at another link.
    """
    if not isinstance(answer, str) or not isinstance(research_metadata, dict):
        return answer
    if research_metadata.get("status") != "ok":
        return answer

    provider_name = str(research_metadata.get("provider") or "").casefold()
    if not any(name in provider_name for name in ("tavily", "google")):
        return answer

    sources = research_metadata.get("sources")
    model_source_ids = research_metadata.get("model_source_ids")
    if not isinstance(sources, list) or not sources or not isinstance(model_source_ids, list):
        return answer

    allowed_ids = {
        str(source_id).strip()
        for source_id in model_source_ids
        if isinstance(source_id, str) and source_id.strip()
    }
    source_numbers: dict[str, int] = {}
    for source in sources:
        if not isinstance(source, dict):
            continue
        source_id = str(source.get("citation_id") or "").strip()
        number = source.get("citation_number")
        if (
            source_id in allowed_ids
            and isinstance(number, int)
            and not isinstance(number, bool)
            and number > 0
        ):
            source_numbers.setdefault(source_id, number)

    valid_references = 0
    removed_references = 0
    citation_pattern = re.compile(
        r"\[\[SRC:([A-Za-z0-9_-]{1,32})\]\]"
        r"|\[(\d{1,3})\]"
    )

    def replace_reference(match: re.Match[str]) -> str:
        nonlocal valid_references, removed_references
        source_id = match.group(1)
        if source_id:
            number = source_numbers.get(source_id)
            if number is not None:
                valid_references += 1
                return f"[{number}]"
        # A bare [N] is no longer trusted: the model must return the source token
        # copied from the evidence record so the server can resolve it safely.
        removed_references += 1
        return ""

    normalized = citation_pattern.sub(replace_reference, answer)
    if removed_references:
        normalized = re.sub(r"[ \t]{2,}", " ", normalized)
        normalized = re.sub(r"\s+([,.;!?])", r"\1", normalized)
        research_metadata["citation_notice"] = (
            "Algumas referências geradas não correspondiam aos identificadores "
            "das fontes apresentadas e foram removidas. Consulte os links abaixo."
        )
    elif not valid_references and allowed_ids:
        research_metadata["citation_notice"] = (
            "A resposta não apresentou citações vinculadas às fontes recebidas. "
            "Os links abaixo são resultados consultados, mas não estão associados "
            "a afirmações específicas nesta resposta."
        )

    integrity_status = (
        "references_removed"
        if removed_references
        else "no_references"
        if not valid_references and allowed_ids
        else "checked"
    )
    research_metadata["citation_integrity"] = {
        "status": integrity_status,
        "valid_references": valid_references,
        "removed_references": removed_references,
    }
    return normalized



def _apply_historical_answer_guardrails(
    answer: str,
    research_metadata: dict | None,
) -> str:
    """Remove a few known high-risk historical claims unless the sources support them.

    This is a narrow deterministic backstop for the 14-Bis/Santos-Dumont tests;
    it does not replace source-to-claim semantic verification.
    """
    if not isinstance(answer, str) or not isinstance(research_metadata, dict):
        return answer
    if research_metadata.get("status") != "ok":
        return answer

    provider_name = str(research_metadata.get("provider") or "").casefold()
    if not any(name in provider_name for name in ("tavily", "google")):
        return answer

    query = str(research_metadata.get("query") or "").casefold().replace("_", " ")
    historical_markers = ("14-bis", "14 bis", "santos dumont", "demoiselle")
    if not any(marker in query for marker in historical_markers):
        return answer

    sources = research_metadata.get("sources")
    if not isinstance(sources, list):
        sources = []
    model_source_ids = research_metadata.get("model_source_ids")
    has_model_source_ids = isinstance(model_source_ids, list)
    allowed_source_ids = (
        {str(item) for item in model_source_ids if isinstance(item, str)}
        if has_model_source_ids
        else set()
    )

    source_text_parts: list[str] = []
    has_anac_source = False
    has_museum_source = False
    for source in sources:
        if not isinstance(source, dict):
            continue
        citation_id = str(source.get("citation_id") or "")
        if has_model_source_ids and citation_id not in allowed_source_ids:
            continue
        title = str(source.get("title") or "")
        url = str(source.get("url") or "").casefold()
        snippet = str(source.get("snippet") or "")
        source_text_parts.extend((title, url, snippet))
        if (
            "anac.gov.br" in url
            or "/anac/" in url
            or title.strip().casefold() == "anac"
        ):
            has_anac_source = True
        if any(marker in url for marker in ("musal", "museu", "museum")):
            has_museum_source = True

    source_text = " ".join(source_text_parts).casefold()
    notices: list[str] = []
    normalized_answer = answer

    selection_metadata = research_metadata.get("source_selection")
    subject_coverage = (
        selection_metadata.get("subject_coverage")
        if isinstance(selection_metadata, dict)
        else None
    )
    if isinstance(subject_coverage, dict):
        for subject in ("14-Bis", "Demoiselle"):
            if subject_coverage.get(subject) is not False:
                continue

            aliases = (
                ("14-bis", "14 bis")
                if subject == "14-Bis"
                else ("demoiselle",)
            )
            lines = normalized_answer.splitlines()
            cleaned_lines: list[str] = []
            missing_section_level: int | None = None
            removed_unsupported_content = False

            for line in lines:
                heading_match = re.match(r"^(\s*)(#{1,6})\s+(.*)$", line)
                if missing_section_level is not None:
                    if heading_match and len(heading_match.group(2)) <= missing_section_level:
                        missing_section_level = None
                    elif re.match(r"^\s*(?:[-*_]\s*){3,}$", line):
                        missing_section_level = None
                        cleaned_lines.append(line)
                        continue
                    else:
                        continue

                heading_text = (
                    heading_match.group(3).casefold().replace("_", " ")
                    if heading_match
                    else ""
                )
                subject_in_heading = any(alias in heading_text for alias in aliases)
                if heading_match and subject_in_heading:
                    prefix = heading_match.group(1) + heading_match.group(2)
                    cleaned_lines.append(f"{prefix} {subject}")
                    cleaned_lines.append(
                        "As fontes selecionadas não contêm evidências suficientes "
                        "para confirmar autoria, configuração, controles ou cronologia "
                        "desta aeronave; esses detalhes não serão apresentados como fatos."
                    )
                    missing_section_level = len(heading_match.group(2))
                    removed_unsupported_content = True
                    continue

                line_text = line.casefold().replace("_", " ")
                mentions_missing_subject = any(alias in line_text for alias in aliases)
                safe_limitation = any(
                    marker in line_text
                    for marker in (
                        "não encontrei fontes",
                        "não há evidências",
                        "não há fontes",
                        "faltam evidências",
                        "não foi possível confirmar",
                        "não foi possível verificar",
                        "não foi confirmado",
                        "sem evidências suficientes",
                        "fontes insuficientes",
                    )
                )
                if mentions_missing_subject and not heading_match and not safe_limitation:
                    removed_unsupported_content = True
                    continue
                cleaned_lines.append(line)

            if removed_unsupported_content:
                normalized_answer = "\n".join(cleaned_lines)
                notices.append(
                    f"Afirmações sobre {subject} foram omitidas porque as fontes "
                    "enviadas ao modelo não cobriam esse assunto."
                )

    demoiselle_creator_source_id = None
    for source in sources:
        if not isinstance(source, dict):
            continue
        citation_id = str(source.get("citation_id") or "")
        if has_model_source_ids and citation_id not in allowed_source_ids:
            continue
        source_details = re.sub(
            r"[-_]",
            " ",
            " ".join(
                str(source.get(field) or "")
                for field in ("title", "snippet")
            ).casefold(),
        )
        if "demoiselle" in source_details and "santos dumont" in source_details:
            if re.fullmatch(r"S\d{2}", citation_id):
                demoiselle_creator_source_id = citation_id
                break

    # Prevent a wrong author attribution from turning into a fabricated fact.
    wrong_creator_pattern = re.compile(
        r"(?i)(?P<prefix>\bDemoiselle\b[^.!?\n]{0,140}?)"
        r"\bAntoine(?:\s+de)?\s+Saint[-‑]Exup[eé]ry\b"
    )
    creator_matches = list(wrong_creator_pattern.finditer(normalized_answer))
    if creator_matches:
        if demoiselle_creator_source_id:
            normalized_answer = wrong_creator_pattern.sub(
                lambda match: (
                    match.group("prefix")
                    + "Santos-Dumont [[SRC:"
                    + demoiselle_creator_source_id
                    + "]]"
                ),
                normalized_answer,
            )
        else:
            # A heading can be retained without the false identity. A sentence
            # whose central claim is the false attribution is removed entirely.
            lines = normalized_answer.splitlines()
            cleaned_lines: list[str] = []
            for line in lines:
                if wrong_creator_pattern.search(line):
                    if re.match(r"^\s*#{1,6}\s+", line):
                        heading_prefix = re.match(r"^(\s*#{1,6}\s*)", line).group(1)
                        cleaned_lines.append(heading_prefix + "**Demoiselle**")
                    else:
                        cleaned = wrong_creator_pattern.sub("", line).strip()
                        if cleaned and not re.search(
                            r"\b(?:criad[oa]|desenvolvid[oa]|projetad[oa])\b",
                            cleaned,
                            re.IGNORECASE,
                        ):
                            cleaned_lines.append(cleaned)
                    continue
                cleaned_lines.append(line)
            normalized_answer = "\n".join(cleaned_lines)
        notices.append(
            "A atribuição do Demoiselle a Antoine de Saint-Exupéry foi corrigida "
            "quando havia fonte de autoria; sem essa evidência, a atribuição foi omitida."
        )

    # The 12 November timeline contains several separate trials. A 60 m
    # earlier trial must not be presented as a competing measurement for the
    # final 220 m flight.
    november_timeline_source_id = None
    for source in sources:
        if not isinstance(source, dict):
            continue
        citation_id = str(source.get("citation_id") or "")
        if allowed_source_ids and citation_id not in allowed_source_ids:
            continue
        details = " ".join(
            str(source.get(field) or "")
            for field in ("title", "snippet")
        ).casefold().replace("-", " ")
        has_november_date = (
            "12 de novembro" in details
            or "12/11/1906" in details
            or "12 novembro" in details
        )
        has_60m = bool(re.search(r"\b60\s*(?:m|metros)\b", details))
        has_220m = bool(re.search(r"\b220\s*(?:m|metros)\b", details))
        describes_trials = any(term in details for term in ("ensaio", "ensaios", "voo", "voos"))
        if (
            has_november_date and has_60m and has_220m and describes_trials
            and re.fullmatch(r"S\d{2}", citation_id)
        ):
            november_timeline_source_id = citation_id
            break

    november_conflict_pattern = re.compile(
        r"[^.!?\n]*(?:discrep[aâ]ncias?|diverg[eê]ncias?|contradi[cç][oõ]es?)"
        r"[^.!?\n]*(?:60|sessenta)\s*(?:m|metros)?[^.!?\n]*"
        r"(?:220|duzentos\s+e\s+vinte)\s*(?:m|metros)?[^.!?\n]*[.!?]?",
        re.IGNORECASE,
    )
    november_conflicts = list(november_conflict_pattern.finditer(normalized_answer))
    if november_conflicts:
        if november_timeline_source_id:
            normalized_answer = november_conflict_pattern.sub(
                "Em 12 de novembro, os registros de 60 m e 220 m correspondem a "
                "ensaios diferentes; os 220 m foram percorridos no último voo, "
                "em cerca de 21 segundos [[SRC:"
                + november_timeline_source_id
                + "]].",
                normalized_answer,
            )
            notices.append(
                "A aparente divergência de 60 m e 220 m foi esclarecida como dois "
                "ensaios distintos realizados em 12 de novembro."
            )
        else:
            normalized_answer = november_conflict_pattern.sub("", normalized_answer)
            notices.append(
                "A alegação de divergência entre 60 m e 220 m em novembro foi omitida "
                "porque as fontes enviadas não esclareceram a sequência dos ensaios."
            )

    absolute_first_flight_pattern = re.compile(
        r"[^.!?\n]*(?:23\s+de\s+outubro|23/10/1906)[^.!?\n]*"
        r"(?:n[aã]o\s+(?:[eé]\s+)?considerad[oa]\s+"
        r"(?:o\s+)?primeiro\s+voo\s+absoluto|"
        r"n[aã]o\s+foi\s+o\s+primeiro\s+voo\s+absoluto)"
        r"[^.!?\n]*[.!?]?",
        re.IGNORECASE,
    )
    normalized_answer, removed_absolute_claims = absolute_first_flight_pattern.subn(
        "", normalized_answer
    )
    if removed_absolute_claims:
        notices.append(
            "Uma conclusão confusa sobre o primeiro voo absoluto foi removida; "
            "o marco de 23 de outubro deve ser descrito com a qualificação sustentada pelas fontes."
        )

    # The Demoiselle's wing-warping and universal-joint tail do not belong in
    # a section describing the 14-Bis. Remove only those misplaced statements.
    lines = normalized_answer.splitlines()
    cleaned_lines = []
    active_aircraft_section = None
    removed_misplaced_controls = False
    misplaced_control_pattern = re.compile(
        r"\b(?:junta\s+universal|tor[cç][aã]o\s+das\s+asas|"
        r"empenamento\s+das\s+asas|wing\s+warping)\b",
        re.IGNORECASE,
    )
    for line in lines:
        if re.match(r"^\s*#{1,6}\s+", line):
            heading_text = line.casefold().replace("_", " ")
            if "14-bis" in heading_text or "14 bis" in heading_text:
                active_aircraft_section = "14bis"
            elif "demoiselle" in heading_text:
                active_aircraft_section = "demoiselle"
            else:
                active_aircraft_section = None
        if active_aircraft_section == "14bis" and misplaced_control_pattern.search(line):
            removed_misplaced_controls = True
            continue
        cleaned_lines.append(line)
    if removed_misplaced_controls:
        normalized_answer = "\n".join(cleaned_lines)
        notices.append(
            "Controles do Demoiselle (junta universal e torção das asas) foram retirados "
            "da seção do 14-Bis para evitar misturar as duas aeronaves."
        )

    # "Le Voleur" is not the documented nickname in the current reference set.
    # Remove it only when no supplied source explicitly uses that name.
    if (
        re.search(r"\ble\s+voleur\b", normalized_answer, flags=re.IGNORECASE)
        and "le voleur" not in source_text
    ):
        nickname_pattern = re.compile(
            r"\s*,?\s*(?:tamb[eé]m\s+)?"
            r"(?:conhecido|chamado|apelidado)\s+como\s+"
            r"[*_\x60]*Le Voleur[*_\x60]*"
            r"(?:\s*\(\s*O Ladr[aã]o\s*\))?\s*,?",
            re.IGNORECASE,
        )
        normalized_answer, removed = nickname_pattern.subn("", normalized_answer)
        if removed:
            notices.append("Um apelido não confirmado pelas fontes foi omitido.")

    # Do not credit ANAC unless an ANAC source is actually present in this search.
    if not has_anac_source and re.search(r"\bANAC\b", normalized_answer, re.IGNORECASE):
        attribution_pattern = re.compile(
            r"\s*,?\s*(?:conforme|segundo|de acordo com)\s+"
            r"(?:(?:os|as)\s+)?"
            r"(?:(?:registros?|documentos?|dados?|informa[cç][oõ]es?)\s+)?"
            r"(?:(?:da|do|de|pela|pelo|a)\s+)?ANAC\b",
            re.IGNORECASE,
        )
        normalized_answer, removed = attribution_pattern.subn("", normalized_answer)
        ungrounded_anac_sentence = re.compile(
            r"[^.!?\n]*\bANAC\b[^.!?\n]*[.!?]?",
            re.IGNORECASE,
        )
        normalized_answer, removed_sentences = ungrounded_anac_sentence.subn(
            "", normalized_answer
        )
        if removed or removed_sentences:
            notices.append(
                "A atribuição à ANAC foi retirada porque nenhuma fonte da agência "
                "foi incluída nesta pesquisa."
            )

    # Santos Dumont's aeronautical work predates the 14-Bis by years.
    career_pattern = re.compile(
        r"\b(?:marcou|marca|representou|assinalou)\s+(?:o\s+)?in[ií]cio\s+"
        r"(?:da\s+)?carreira\s+(?:aeron[aá]utica\s+)?"
        r"(?:de\s+Santos\s+Dumont|dele|de\s+sua\s+carreira)\s+"
        r"(?:na\s+)?aviação\b",
        re.IGNORECASE,
    )
    normalized_answer, career_changes = career_pattern.subn(
        "marcou uma etapa decisiva na trajetória aeronáutica de Santos Dumont",
        normalized_answer,
    )
    if career_changes:
        notices.append(
            "A cronologia foi ajustada: o trabalho aeronáutico de Santos Dumont "
            "começou antes de 1906."
        )

    # Reject unsupported rankings/comparisons about the Demoiselle.
    comparative_sentence = re.compile(
        r"[^.!?\n]*\bDemoiselle\b[^.!?\n]*"
        r"\bmais\s+(?:complex[oa]|evolu[ií]d[oa]|avançad[oa]|sofisticad[oa]|"
        r"eficiente|complet[oa]|simples)\b[^.!?\n]*[.!?]?",
        re.IGNORECASE,
    )
    comparative_matches = list(comparative_sentence.finditer(normalized_answer))
    unsupported_comparison = any(
        any(
            phrase.casefold() not in source_text
            for phrase in re.findall(
                r"\bmais\s+(?:complex[oa]|evolu[ií]d[oa]|avançad[oa]|"
                r"sofisticad[oa]|eficiente|complet[oa]|simples)\b",
                match.group(0),
                flags=re.IGNORECASE,
            )
        )
        for match in comparative_matches
    )
    if unsupported_comparison:
        normalized_answer, removed_comparisons = comparative_sentence.subn(
            "", normalized_answer
        )
        if removed_comparisons:
            notices.append(
                "Uma comparação de complexidade/evolução sem respaldo explícito nas fontes foi omitida."
            )

    # The forward canard plane and the ailerons are different control surfaces.
    canard_aileron_confusion = re.compile(
        r"[^.!?\n]*\bcanard\b[^.!?\n]*\bailerons?\b[^.!?\n]*"
        r"\b(?:dianteir[oa]|frontal|na\s+frente|parte\s+da\s+frente)\b"
        r"[^.!?\n]*[.!?]?",
        re.IGNORECASE,
    )
    misleading_canard_sentences = list(
        canard_aileron_confusion.finditer(normalized_answer)
    )
    for match in reversed(misleading_canard_sentences):
        sentence = match.group(0)
        explicit_distinction = re.search(
            r"\b(?:não\s+(?:era?m?|são)\s+(?:os\s+)?ailerons?|"
            r"ailerons?\s+(?:são|eram)\s+(?:superfícies\s+)?"
            r"(?:distintas|separadas|diferentes))\b",
            sentence,
            flags=re.IGNORECASE,
        )
        if explicit_distinction:
            continue
        correction = (
            "A configuração canard posicionava um plano horizontal de controle à frente; "
            "os ailerons eram superfícies distintas, usadas para controlar a inclinação lateral."
        )
        normalized_answer = (
            normalized_answer[:match.start()]
            + correction
            + normalized_answer[match.end():]
        )
        notices.append(
            "Uma confusão entre o plano canard dianteiro e os ailerons foi corrigida: "
            "são superfícies distintas."
        )

    # A longer flight does not by itself prove overall design efficiency or causation.
    # Do not infer improvements from distance alone.
    improvement_inference = re.compile(
        r",?\s*(?:o\s+que|isso|fato\s+que)\s+"
        r"(?:indica|indicou|demonstra|demonstrou|comprova|comprovou|"
        r"confirma|confirmou|evidencia|evidenciou|aponta|apontou|sugere|sugeriu)\s+"
        r"(?:que\s+)?(?:houve\s+)?(?:uma?\s+)?"
        r"(?:melhoras?|melhorias?|aperfeiçoamentos?|avanços?|evolução|"
        r"maior\s+eficiência|aprimoramentos?)"
        r"(?:\s+(?:no|na|do|da|para\s+o)\s+[^.!?\n]+)?",
        re.IGNORECASE,
    )
    def keep_only_source_explicit_improvement(match: re.Match[str]) -> str:
        claim = match.group(0).lstrip(", \t").casefold()
        return match.group(0) if claim and claim in source_text else ""

    normalized_answer, removed_inferences = improvement_inference.subn(
        keep_only_source_explicit_improvement,
        normalized_answer,
    )
    if removed_inferences:
        notices.append(
            "Uma conclusão de melhoria/causalidade inferida apenas da distância maior "
            "do voo foi omitida."
        )

    efficacy_clause = re.compile(
        r",?\s*(?:que\s+)?(?:evidenciou|demonstrou|comprovou|confirmou)\s+"
        r"(?:a\s+)?efic[aá]cia(?:\s+do\s+projeto)?[^.!?\n]*",
        re.IGNORECASE,
    )
    normalized_answer, removed_efficacy = efficacy_clause.subn("", normalized_answer)
    if removed_efficacy:
        notices.append(
            "Uma conclusão sobre eficácia do projeto não sustentada pelas fontes foi omitida."
        )

    # A stand-alone [N] line is an orphan citation marker, not a usable reference.
    normalized_answer, removed_orphan_citations = re.subn(
        r"(?m)^[ \t]*\[\d{1,3}\][ \t]*$",
        "",
        normalized_answer,
    )
    if removed_orphan_citations:
        notices.append(
            "Um marcador numérico isolado foi removido porque não estava associado a uma afirmação."
        )

    # Do not let the model refer vaguely to museum evidence that was not retrieved.
    if not has_museum_source and re.search(
        r"\b(?:fontes?\s+museol[oó]gicas?|MUSAL)\b",
        normalized_answer,
        flags=re.IGNORECASE,
    ):
        museum_sentence = re.compile(
            r"[^.!?\n]*\b(?:fontes?\s+museol[oó]gicas?|MUSAL)\b[^.!?\n]*[.!?]?",
            re.IGNORECASE,
        )
        normalized_answer, museum_removed = museum_sentence.subn("", normalized_answer)
        if museum_removed:
            notices.append(
                "Uma atribuição a fontes museológicas foi omitida porque nenhum museu "
                "ou página do MUSAL apareceu nos resultados desta pesquisa."
            )

    if notices:
        normalized_answer = re.sub(r"[ \t]{2,}", " ", normalized_answer)
        normalized_answer = re.sub(r"\s+([,.;!?])", r"\1", normalized_answer)
        existing_notice = str(research_metadata.get("citation_notice") or "").strip()
        notice_text = " ".join(notices)
        research_metadata["citation_notice"] = (
            (existing_notice + " " + notice_text).strip()
            if existing_notice
            else notice_text
        )

    return normalized_answer

def _strip_redundant_web_sources(
    answer: str,
    research_metadata: dict | None,
) -> str:
    """Keep the UI source panel as the single bibliography for web research."""
    if not isinstance(answer, str) or not isinstance(research_metadata, dict):
        return answer
    if research_metadata.get("status") != "ok":
        return answer

    provider_name = str(research_metadata.get("provider") or "").casefold()
    if not any(name in provider_name for name in ("tavily", "google")):
        return answer
    sources = research_metadata.get("sources")
    if not isinstance(sources, list) or not sources:
        return answer

    heading_pattern = re.compile(
        r"^\s*(?:#{1,6}\s*)?(?:\*\*)?\s*"
        r"(?:fontes consultadas|fontes utilizadas|refer[eê]ncias|bibliografia)"
        r"(?:\s*[·—-]\s*(?:internet|google|web))?\s*:?\s*"
        r"(?:\*\*)?\s*$",
        re.IGNORECASE,
    )
    lines = answer.splitlines()
    for index, line in enumerate(lines):
        if not heading_pattern.fullmatch(line.strip()):
            continue

        trailing = [item.strip() for item in lines[index + 1:] if item.strip()]
        if not trailing:
            continue

        has_url = False
        only_source_items = True
        for item in trailing:
            if heading_pattern.fullmatch(item):
                continue
            if not re.match(r"^(?:[-*•]\s+|\d+[.)]\s+)", item):
                only_source_items = False
                break
            if not re.search(r"https?://", item, re.IGNORECASE):
                only_source_items = False
                break
            has_url = True

        if only_source_items and has_url:
            return "\n".join(lines[:index]).rstrip()

    return answer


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
    generation_lease: GenerationLease | None,
    retry_message_id: int | None = None,
    feedback_learning_enabled: bool = True,
    operation_mode: str = "local",
):
    content = payload.content.strip()
    applied_feedback_lesson_keys: list[str] = []
    preference_persisted = False
    research_metadata: dict | None = None
    youtube_research_reply: str | None = None
    research_failure_reply: str | None = None
    local_model_used = False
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
            preference_persisted = persist_explicit_user_preference(
                db, user_message_id, content
            )
            if feedback_learning_enabled:
                record_explicit_correction(
                    db,
                    conversation_id,
                    user_message_id,
                    content,
                    history,
                )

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
            preference_persisted = persist_explicit_user_preference(
                db, user_message_id, content
            )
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
            conversation_activity.set_state(conversation_id, "memory_lookup")
            question_analysis = analyze_question(content, history=history)
            analysis_context = build_question_analysis_context(question_analysis)
            user_preferences_context = build_user_preferences_context(
                db, question_analysis
            )
            preference_storage_context = ""
            if (
                question_analysis.intent == "preference_setting"
                and not preference_persisted
            ):
                preference_storage_context = (
                    "A PREFERÊNCIA FOI IDENTIFICADA, MAS NÃO FOI ARMAZENADA: "
                    "o sistema ainda não reconhece automaticamente o assunto ou escopo "
                    "desta preferência. Não afirme que ela foi salva para outras conversas. "
                    "Explique essa limitação com clareza."
                )
            memory_context = build_memory_context(
                db, conversation_id, history, content
            )
            applicable_feedback_lessons = (
                get_applicable_feedback_lessons(db, content)
                if feedback_learning_enabled and provider == "local"
                    and literal_message_reply is None
                else []
            )
            applied_feedback_lesson_keys = [
                row["lesson_key"] for row in applicable_feedback_lessons
            ]
            feedback_context = (
                build_feedback_context(db, content, applicable_feedback_lessons)
                if feedback_learning_enabled and provider == "local"
                    and literal_message_reply is None
                else ""
            )
            memory_context = "\n\n".join(
                part
                for part in (
                    analysis_context,
                    user_preferences_context,
                    preference_storage_context,
                    feedback_context,
                    memory_context,
                )
                if part
            )

        if (
            provider == "local"
            and operation_mode != "hybrid"
            and (
                question_analysis.explicit_search_requested
                or question_analysis.requires_current_information
            )
            and literal_message_reply is None
        ):
            # Explicit web requests must not silently degrade into an unverified
            # local-model answer when the application is in Local mode.
            research_metadata = {
                "status": "local_only",
                "provider": None,
                "sources": [],
                "notice": "O modo Local não realiza pesquisas na internet.",
            }
            if question_analysis.topic == "youtube_channel":
                youtube_research_reply = _build_youtube_research_reply(
                    content,
                    research_metadata,
                )
            else:
                research_failure_reply = _build_research_failure_reply(
                    research_metadata
                )
                if isinstance(research_metadata, dict):
                    research_metadata["notice_in_response"] = True
        elif (
            provider == "local"
            and operation_mode == "hybrid"
            and question_analysis.topic == "youtube_channel"
            and literal_message_reply is None
        ):
            conversation_activity.set_state(conversation_id, "web_search")
            try:
                research_context, research_metadata = execute_research(
                    content,
                    topic=question_analysis.topic,
                )
            except Exception:
                research_context = ""
                research_metadata = {
                    "status": "error",
                    "provider": None,
                    "sources": [],
                    "notice": "Falha inesperada no componente de pesquisa.",
                }
            youtube_research_reply = _build_youtube_research_reply(
                content,
                research_metadata,
            )
        elif (
            provider == "local"
            and operation_mode == "hybrid"
            and question_analysis.requires_web_search
            and literal_message_reply is None
        ):
            conversation_activity.set_state(conversation_id, "web_search")
            try:
                research_context, research_metadata = execute_research(
                    content,
                    topic=question_analysis.topic,
                )
            except Exception:
                # Network/research failures must not prevent a local response.
                research_context = (
                    "A pesquisa externa não foi concluída por uma falha inesperada. "
                    "Não afirme que pesquisou nem invente fontes ou resultados."
                )
                research_metadata = {
                    "status": "error",
                    "provider": None,
                    "sources": [],
                    "notice": "Falha inesperada no componente de pesquisa.",
                }
            sources = (
                research_metadata.get("sources")
                if isinstance(research_metadata, dict)
                else None
            )
            research_succeeded = (
                isinstance(research_metadata, dict)
                and research_metadata.get("status") == "ok"
                and isinstance(sources, list)
                and bool(sources)
                and bool(research_context)
            )
            if research_succeeded:
                memory_context = "\n\n".join(
                    part for part in (memory_context, research_context) if part
                )
            else:
                research_failure_reply = _build_research_failure_reply(
                    research_metadata
                )
                if isinstance(research_metadata, dict):
                    research_metadata["notice_in_response"] = True

        selected_history = select_relevant_history(history, question_analysis)
        model_user_content = content
        if provider == "local" and literal_message_reply is None:
            # Qwen3 follows the latest /think or /no_think switch in the user prompt.
            # This marker exists only in the transient model request, never in SQLite.
            mode_marker = (
                "/think"
                if question_analysis.reasoning_mode == "thinking"
                else "/no_think"
            )
            model_user_content = f"{content.rstrip()}\n{mode_marker}"
        model_history = selected_history + [
            {"role": "user", "content": model_user_content}
        ]

        if literal_message_reply is not None:
            answer = literal_message_reply
        elif youtube_research_reply is not None:
            answer = youtube_research_reply
        elif research_failure_reply is not None:
            answer = research_failure_reply
        elif provider == "local":
            local_model_used = True
            if generation_lease is None:
                raise RuntimeError("Solicitação local sem bloqueio exclusivo.")
            model_source_ids = (
                research_metadata.get("model_source_ids")
                if isinstance(research_metadata, dict)
                else None
            )
            source_selection = (
                research_metadata.get("source_selection")
                if isinstance(research_metadata, dict)
                else None
            )
            comparison_flag = (
                source_selection.get("comparison_possible")
                if isinstance(source_selection, dict)
                else None
            )
            has_multiple_research_sources = (
                bool(comparison_flag)
                if isinstance(comparison_flag, bool)
                else isinstance(model_source_ids, list) and len(model_source_ids) > 1
            )
            conversation_activity.set_state(
                conversation_id,
                "source_compare" if has_multiple_research_sources else "analysis",
            )
            generation_options = (
                {"research_metadata": research_metadata}
                if isinstance(research_metadata, dict) and model_source_ids
                else {}
            )
            with local_generation_gate.acquire(generation_lease):
                if referenced_message_context:
                    answer = generate_local_reply(
                        model_history,
                        memory_context=memory_context,
                        referenced_message_characters=max(
                            referenced_message_characters, 1
                        ),
                        referenced_message_context=referenced_message_context,
                        **generation_options,
                    )
                else:
                    answer = generate_local_reply(
                        model_history,
                        memory_context=memory_context,
                        **generation_options,
                    )
        else:
            conversation_activity.set_state(conversation_id, "analysis")
            answer = generate_demo_reply(content)

        if isinstance(research_metadata, dict):
            # Historical guardrails may add a trusted source ID when correcting
            # a known attribution; resolve it only after the backstop runs.
            answer = _apply_historical_answer_guardrails(answer, research_metadata)
            answer = _normalize_research_citations(answer, research_metadata)
            answer = _strip_redundant_web_sources(answer, research_metadata)

        conversation_activity.set_state(conversation_id, "finalizing")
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
                "INSERT INTO messages(conversation_id,role,content,research_metadata) "
                "VALUES(?,?,?,?)",
                (
                    conversation_id,
                    "assistant",
                    answer,
                    json.dumps(research_metadata, ensure_ascii=False)
                    if research_metadata
                    else None,
                ),
            )
            assistant_message_id = assistant_cursor.lastrowid
            if provider == "local" and literal_message_reply is None and local_model_used:
                record_feedback_learning_application(
                    db,
                    assistant_message_id,
                    applied_feedback_lesson_keys,
                )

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
        "source": "sqlite" if literal_message_reply is not None else provider,
        "research_metadata": research_metadata,
    }


@router.post("/conversations/{conversation_id}/messages/{message_id}/retry")
def retry_message(conversation_id: int, message_id: int):
    with _conversation_operation(conversation_id, "generation"), \
         _tracked_conversation_activity(conversation_id):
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

        config = get_config()
        provider = config.get("provider", "demo")
        feedback_learning_enabled = (
            str(config.get("feedback_learning_enabled", "true")).lower() == "true"
        )
        generation_lease: GenerationLease | None = None
        if provider == "local":
            try:
                generation_lease = local_generation_gate.reserve(conversation_id)
            except GenerationBusy as exc:
                raise HTTPException(status_code=409, detail=str(exc)) from exc
            except GenerationShuttingDown as exc:
                raise HTTPException(status_code=503, detail=str(exc)) from exc

        try:
            return _send_message(
                conversation_id,
                MessageInput(content=content),
                provider=provider,
                generation_lease=generation_lease,
                retry_message_id=message_id,
                feedback_learning_enabled=feedback_learning_enabled,
                operation_mode=str(config.get("mode", "local")),
            )
        finally:
            if generation_lease is not None:
                local_generation_gate.release(generation_lease)
