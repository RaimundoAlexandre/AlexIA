import json
import logging
import sqlite3
import re
import threading
import unicodedata
import time
from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime, timedelta
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from backend.core.database import connect
from backend.core.message_persistence import insert_completed_reply, mark_pending_failed
from backend.memory.learning_coordinator import LearningCoordinator
from backend.analysis.public_followup import context_for as public_followup_context
from backend.memory import sinapse, turn_index, knowledge_learning, knowledge_general, knowledge_intake, knowledge_batch, knowledge_universal, knowledge_open_batch
from backend.analysis.python_code_review import build_python_review_context
from backend.analysis.python_code_migration import build_documented_migration
from backend.analysis.python_code_validation import (
    annotate_python_answer,
    complete_example_imports,
    diagnostic_text,
    failed_python_solution,
    may_repair_python,
    must_withhold_python_solution,
    strip_validation_footer,
    validate_python_answer,
)
from backend.analysis.response_validation import (
    ValidationAction, choose_python_validation_action, normalize_citation_text,
)
from backend.research.place_evidence import distances_supported, beach_reply
from backend.research.foundation import (
    _FOUNDATION_LOOKUP, _HISTORICAL_YEAR, _foundation_years, _opening_years,
)
from backend.analysis.known_sites import OFFICIAL_DOMAIN_ALIASES, known_site
from backend.analysis.research_intent import (geographic_clarification, public_place_subject, normalize_place_text,
                                               place_format_request, place_summary_request, municipality_index, public_profile_request, public_profile_subject)
from backend.analysis.conversation_requests import declared_name, speaker_reply, python_builtin_case_reply, hardware_inventory_reply, identity_detail_fields
from backend.analysis.music_requests import music_request, music_reply
from backend.analysis.fundamental_requests import fundamental_reply
from backend.analysis.text_formatting import chat_color_reply
from backend.analysis.display_artifact import (
    DisplayArtifact, active_display_artifact, display_reply, display_edit_guidance, apply_display_edit,
)
from backend.analysis.text_art import (
    parse_drawing, colored_shape_table, render_drawing, revise_drawing, change_drawing, active_drawing,
    drawing_edit_guidance, apply_semantic_drawing_edit,
)
from backend.analysis.generation_budget import GenerationBudget, use_generation_budget
from backend.analysis.context_evidence import has_multiple_local_references
from backend.analysis.cognitive_coordinator import (
    ResearchAction, choose_research, is_research_complement_candidate, should_consult_sinapse,
)
from backend.analysis.question_analyzer import (
    analyze_question,
    is_source_research_correction,
    build_question_analysis_context,
    select_relevant_history,
)
from backend.core.feedback import FEEDBACK_CATEGORIES, record_feedback
from backend.core.feedback_learning import (
    build_feedback_context,
    clear_feedback_learning,
    get_applicable_feedback_lessons,
    get_feedback_learning_summary,
    record_explicit_correction,
    record_feedback_learning,
    record_feedback_learning_application,
    record_feedback_learning_outcome,
)
from backend.core.activity import conversation_activity
from backend.core.tab_sessions import tab_sessions
from backend.tools import browser_python, python_executor, python_requests
from backend.memory.conversation_memory import (
    build_memory_context,
    verified_user_decisions,
    recorded_database_change,
    persist_memory_from_history,
)
from backend.memory.answer_review import review_previous
from backend.memory import correction_review, knowledge_municipal
from backend.memory.user_preferences import (
    build_user_preferences_context,
    persist_explicit_user_preference,
    active_response_line_limit,
)
from backend.analysis.dialogue_style import response_line_preference
from backend.memory.message_retrieval import (
    build_literal_message_reply,
    build_history_reply,
    build_requested_message_context,
    build_archived_artifact_context,
)
from backend.providers.demo import generate_reply as generate_demo_reply
from backend.system.resources import get_system_resources
from backend.providers.local import (
    FeedbackDelivery,
    LocalModelError,
    generate_reply as generate_local_reply,
    propose_public_claim, propose_universal,
    get_local_status,
    load_local_config,
    stop_local_server,
)
from backend.providers.generation_guard import (
    GenerationBusy,
    GenerationShuttingDown,
    GenerationLease,
    local_generation_gate,
)
from backend.research.providers import (execute_research, get_research_status,
                                        safe_requested_place_page, place_overview_source, registered_page,
                                        query_contains_personal_data, _publisher_key)
from backend.research.favicons import fetch_favicon, public_hostname

logger = logging.getLogger(__name__)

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
    elif status == "primary_source_missing":
        source_total = len(sources) if isinstance(sources, list) else 0
        if source_total:
            reason = (
                "Não foi encontrada uma página oficial temática nem uma fonte institucional "
                "primária adequada ao assunto. "
                f"Foram encontradas {source_total} fonte(s) independente(s) relevante(s), "
                "listadas abaixo para consulta, mas elas não substituem a referência principal solicitada."
            )
        else:
            reason = (
                "Não foi encontrada uma página oficial temática nem uma fonte institucional "
                "primária adequada ao assunto."
            )
        if source_total < 2:
            reason += (
                f" Também não foram encontradas duas fontes independentes relevantes "
                f"(foram encontradas {source_total})."
            )
        return (
            reason
            + " Não vou apresentar a pesquisa como corroborada nem gerar uma resposta "
            "factual como se a fonte principal tivesse sido consultada."
        )
    elif status == "insufficient_sources":
        source_total = len(sources) if isinstance(sources, list) else 0
        reason = (
            f"A pesquisa encontrou apenas {source_total} fonte confiável e distinta. "
            "São necessárias duas fontes para apresentar o resultado como pesquisa corroborada."
        )
    elif status == "no_relevant_sources":
        searched = research.get("search_candidate_total")
        extracted = research.get("extracted_candidate_total")
        try:
            searched_total = max(0, int(searched))
        except (TypeError, ValueError):
            searched_total = 0
        try:
            extracted_total = max(0, int(extracted))
        except (TypeError, ValueError):
            extracted_total = 0
        reason = (
            f"O serviço de pesquisa retornou {extracted_total or searched_total} página(s), "
            "mas nenhuma passou pelo filtro de relevância e qualidade. "
            "Isso não significa que a internet não tenha informações sobre o assunto; "
            "significa que os resultados recebidos não foram considerados adequados."
        )
    elif status == "no_results" or (status == "ok" and not has_sources):
        # Show detailed empty-search diagnostics only when supplied by the
        # general web-search pipeline; older and simulated metadata keep the
        # stable generic wording.
        notice = (
            str(research.get("notice") or "").strip()
            if "search_candidate_total" in research
            else ""
        )
        reason = notice or (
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


def _build_learning_capability_reply(provider: str, enabled: bool, *, sinapse_enabled: bool = False) -> str:
    """Descreve o aprendizado persistente implementado sem alegar treinamento do modelo."""
    lines = [
        "A AlexIA não faz fine-tuning nem treinamento contínuo do Qwen3-8B. Os pesos "
        "do modelo e o arquivo GGUF não são modificados pelas conversas ou avaliações.",
        "Com a SINAPSE habilitada, posso identificar afirmações públicas completas nas "
        "conversas: classificações neutras, capitais, personagens de animes e anos de "
        "fundação de entidades conhecidas. Se forem novas ou divergentes, posso "
        "pesquisá-las no modo híbrido; somente evidências adequadas permitem consolidação. "
        "Os registros verificados são reutilizáveis offline, independem de votos e "
        "sobrevivem à exclusão da conversa. A cobertura ainda é limitada e não compreende "
        "todo conhecimento expresso em linguagem natural.",
        "O histórico fica no SQLite, com omissão de conteúdo sensível detectado. As avaliações "
        "brutas também registram o voto, a categoria, o comentário opcional e a data; "
        "alterações de voto geram eventos com o valor anterior e o novo.",
        "Separadamente, a AlexIA mantém memória comportamental independente das conversas: "
        "sinais compactos de avaliação (útil/não útil, assunto e categoria), orientações "
        "padronizadas, escopo e contadores agregados. Esses registros não guardam o texto "
        "do comentário nem a resposta original.",
        "Uma avaliação positiva é preservada como sinal de satisfação do usuário no assunto "
        "correspondente. Pode ser considerada no contexto de respostas futuras, mas não "
        "comprova correção factual nem revela, sozinha, qual característica da resposta agradou. "
        "Um voto positivo isolado não cria uma orientação específica.",
        "Uma avaliação negativa com comentário só apoia uma orientação quando o motivo "
        "reconhecido é compatível com ela. Uma categoria negativa sem comentário é provisória: "
        "uma única marcação não cria a regra; são necessárias marcações independentes em "
        "respostas distintas. Comentários contraditórios, como uma indicação de clique acidental, "
        "não são usados para consolidar a categoria selecionada.",
        "Uma correção explícita reconhecida logo após uma resposta pode gerar uma orientação "
        "comportamental para reavaliar e verificar afirmações contestadas. A afirmação factual "
        "do usuário não é aceita automaticamente como verdade nem gravada como conhecimento "
        "verificado.",
        "As evidências detalhadas e temporárias podem incluir a conversa, a mensagem de origem "
        "e um trecho de até 1.000 caracteres; cada orientação mantém até 100 evidências. "
        "O sistema também registra quais orientações foram aplicadas em respostas locais e "
        "os resultados das avaliações posteriores.",
        "Quando uma conversa é excluída, suas mensagens, comentários, eventos de avaliação, "
        "evidências brutas e detalhes por resposta são removidos. Permanecem os sinais "
        "normalizados, as orientações consolidadas e os contadores agregados. Assim, apagar "
        "o histórico não apaga o comportamento que a AlexIA já consolidou, e o conteúdo privado "
        "da conversa não precisa ser mantido.",
        "Em uma pergunta futura do mesmo assunto, o provedor local pode receber até oito "
        "orientações pertinentes. Elas são instruções de comportamento e sinais de satisfação, "
        "não fatos novos nem habilidades ensinadas aos pesos do modelo.",
        "Preferências declaradas explicitamente são armazenadas separadamente, quando o sistema "
        "reconhece o assunto ou escopo.",
    ]
    if not sinapse_enabled:
        lines.append("A SINAPSE está desativada; a aquisição e a recuperação factual por ela "
                     "não são aplicadas nesta configuração.")
    if not enabled:
        lines.append(
            "No momento, a opção de aprendizado está desativada: novos votos continuam sendo "
            "registrados como sinais compactos de avaliação, mas novas orientações não são "
            "consolidadas nem aplicadas. Correções explícitas também não geram orientações "
            "enquanto a opção estiver desligada."
        )
    elif provider == "local":
        lines.append(
            "Na configuração atual, o aprendizado está ativado e o provedor Local está "
            "selecionado; orientações pertinentes podem ser incluídas nas próximas respostas locais."
        )
    else:
        lines.append(
            "Na configuração atual, o aprendizado está ativado, mas o provedor Demonstração "
            "não aplica orientações na geração. Elas são usadas somente quando o provedor "
            "Local está selecionado."
        )
    return "\n".join(lines)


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
        pattern="^(" + "|".join(sorted(FEEDBACK_CATEGORIES)) + ")$",
    )


class ConfigInput(BaseModel):
    mode: str = Field(pattern="^(local|hybrid)$")
    provider: str = Field(pattern="^(demo|local)$")
    feedback_learning_enabled: bool | None = None
    sinapse_enabled: bool | None = None
    source_icons_enabled: bool | None = None


class PythonExecutionInput(BaseModel):
    code: str = Field(min_length=1, max_length=python_executor.MAX_SOURCE)


@router.get("/tools/python/console")
def browser_python_status(request: Request):
    if not tab_sessions.is_active_token(request.headers.get("x-alexia-session")):
        raise HTTPException(423, "Abra o console na aba ativa.")
    if get_config().get("provider") != "local":
        raise HTTPException(403, "Selecione o provedor local para executar Python.")
    if not browser_python.available():
        raise HTTPException(503, "Console ausente nesta cópia. Restaure a pasta Aplicativo/Pacotes da AlexIA.")
    return {"worker": f"/python-runtime/{browser_python.VERSION}/worker.js"}


@router.get("/tools/python/status")
def python_execution_status():
    return python_executor.status()


@router.post("/tools/python/run")
def execute_python_manually(payload: PythonExecutionInput, request: Request):
    # Unlike ordinary local script endpoints, require the active tab token.
    if not tab_sessions.is_active_token(request.headers.get("x-alexia-session")):
        raise HTTPException(status_code=423, detail="Aba ativa necessária.")
    if not python_executor.status()["available"]:
        raise HTTPException(status_code=503, detail="Executor experimental indisponível.")
    try:
        lease = local_generation_gate.reserve(-1)
    except GenerationBusy as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except GenerationShuttingDown as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    try:
        return python_executor.execute(payload.code)
    except python_executor.ExecutorBusy as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except python_executor.ExecutorUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    finally:
        local_generation_gate.release(lease)


@router.get("/health")
def health():
    return {
        "status": "ok",
        "app": "AlexIA",
        "version": "0.4.5",
        "lifecycle_protocol": "tabs-v1",
    }


@router.get("/config")
def get_config():
    with connect() as db:
        rows = db.execute("SELECT key,value FROM settings").fetchall()
    settings = {row["key"]: row["value"] for row in rows}
    settings.setdefault("sinapse_enabled", "false")
    settings.setdefault("source_icons_enabled", "true")
    return settings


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
        if payload.sinapse_enabled is not None:
            db.execute(
                "INSERT INTO settings(key,value) VALUES('sinapse_enabled',?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                ("true" if payload.sinapse_enabled else "false",),
            )
        if payload.source_icons_enabled is not None:
            db.execute(
                "INSERT INTO settings(key,value) VALUES('source_icons_enabled',?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                ("true" if payload.source_icons_enabled else "false",),
            )
    return get_config()


class FaviconInput(BaseModel):
    hostname: str = Field(min_length=1, max_length=253)


@router.post("/research/favicon")
def research_favicon(payload: FaviconInput, request: Request):
    if not tab_sessions.is_active_token(request.headers.get("x-alexia-session")):
        raise HTTPException(423, "Aba ativa necessária.")
    config = get_config()
    if config.get("source_icons_enabled") != "true":
        return {"icon": None, "status": "disabled"}
    try:
        host = public_hostname(payload.hostname)
    except ValueError:
        return {"icon": None}
    network = config.get("mode") == "hybrid"
    icon = fetch_favicon(host, network=network)
    return {"icon": icon, "status": "ok" if icon else ("unavailable" if network else "local_only")}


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
    safe_comment = "" if _private_text(payload.comment) else payload.comment
    try:
        with connect() as db:
            result = record_feedback(
                db,
                message_id,
                payload.rating,
                safe_comment,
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
            learned_lessons = record_feedback_learning(
                db,
                result["feedback_id"],
                message_id,
                payload.rating,
                safe_comment,
                payload.category,
                learning_enabled=is_learning_enabled,
            )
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


def _search_text(value: str) -> str:
    text = value.casefold()
    if text.isascii():
        return text
    return re.sub(r"[\u0300-\u036f]", "", unicodedata.normalize("NFD", text))


def _original_offset(content: str, position: int) -> int:
    # Expansões Unicode e marcas removidas podem compensar seus comprimentos.
    if content.isascii():
        return position
    for offset, char in enumerate(content):
        position -= len(_search_text(char))
        if position < 0:
            return offset
    return len(content)


@router.get("/search")
def search_messages(q: str = Query(min_length=2, max_length=200),
                    conversation_id: int | None = None, before_id: int | None = None):
    """Pesquisa literal local, em páginas de até 50 mensagens."""
    term = q.strip()
    needle = _search_text(term)
    if len(needle) < 2 or len(term) < 2:
        raise HTTPException(status_code=422, detail="Digite pelo menos 2 caracteres")
    if any(value is not None and value <= 0 for value in (conversation_id, before_id)):
        raise HTTPException(status_code=422, detail="Identificador inválido")
    conditions = []
    params = []
    if conversation_id is not None:
        conditions.append("m.conversation_id=?")
        params.append(conversation_id)
    if before_id is not None:
        conditions.append("m.id<?")
        params.append(before_id)
    conditions.append("instr(to_search(m.content), ?) > 0")
    params.append(needle)
    with connect() as db:
        db.create_function("to_search", 1, _search_text, deterministic=True)
        rows = db.execute(
            "SELECT m.id,m.conversation_id,m.role,m.content,m.created_at,c.title AS conversation_title "
            "FROM messages m JOIN conversations c ON c.id=m.conversation_id "
            "WHERE " + " AND ".join(conditions) + " ORDER BY m.id DESC LIMIT 50",
            params,
        ).fetchall()
    results = []
    for row in rows:
        item = dict(row)
        content = item.pop("content")
        normalized_position = _search_text(content).find(needle)
        position = _original_offset(content, normalized_position)
        match_end = _original_offset(content, normalized_position + len(needle))
        start = max(0, position - 90)
        end = min(len(content), match_end + 110)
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
            "ORDER BY id DESC LIMIT 1) AS last_message, "
            "(SELECT CASE WHEN role='user' AND generation_status='pending' THEN id END "
            "FROM messages WHERE conversation_id=c.id ORDER BY id DESC LIMIT 1) AS pending_message_id "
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


@router.get("/conversations/{conversation_id}/messages/{message_id}/status")
def pending_message_status(conversation_id: int, message_id: int):
    """Read persisted status without retransmitting or returning the chat history."""
    with connect() as db:
        row = db.execute(
            "SELECT generation_status FROM messages WHERE id=? AND conversation_id=? AND role='user'",
            (message_id, conversation_id),
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Mensagem não encontrada")
    return {"status": row[0]}


@router.delete("/conversations/{conversation_id}")
def delete_conversation(conversation_id: int):
    with _conversation_operation(conversation_id, "deletion"):
        with connect() as db:
            conversation = db.execute(
                "SELECT id FROM conversations WHERE id=?", (conversation_id,)
            ).fetchone()
            if conversation is None:
                raise HTTPException(status_code=404, detail="Conversa não encontrada")

            # Os sinais normalizados de aprendizado já estão em tabelas independentes.
            # Remova os votos/comentários brutos e seus eventos para não deixar dados
            # privados órfãos; as memórias e métricas agregadas permanecem.
            db.execute(
                "DELETE FROM assistant_feedback WHERE conversation_id=?",
                (conversation_id,),
            )
            db.execute(
                "DELETE FROM conversations WHERE id=?",
                (conversation_id,),
            )
    return {"deleted": True}


@router.post("/conversations/{conversation_id}/messages")
def send_message(conversation_id: int, payload: MessageInput, request: Request = None):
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
                browser_console=(
                    request is not None and request.headers.get("x-alexia-python") == "console"
                ),
                python_execution_authorized=(
                    request is not None
                    and tab_sessions.is_active_token(request.headers.get("x-alexia-session"))
                ),
                operation_mode=str(config.get("mode", "local")),
                sinapse_enabled=str(config.get("sinapse_enabled", "false")).lower() == "true",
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

    normalized, valid_references, removed_references = normalize_citation_text(
        answer, source_numbers
    )
    if removed_references:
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



# Keep this narrow: dates of foundation, not dates of product launches or
# fictional creation requests. The extra check runs only after web retrieval.
def _research_source_excerpt(source: dict) -> str:
    if "model_evidence" in source:
        return str(source.get("model_evidence") or "")
    return str(source.get("title") or "") + " " + str(source.get("snippet") or "")


def _foundation_excerpt_reply(question: str, metadata: dict) -> str | None:
    """Offer short attributed excerpts, not an unverified generated answer.

    Restrict this fallback to a single explicitly named known entity; do not
    infer a founding date from unrelated dates or make multiple-source claims.
    """
    normalized = normalize_place_text(question)
    aliases = [names for names, _ in OFFICIAL_DOMAIN_ALIASES
               if any(re.search(r"\b" + re.escape(name) + r"\b", normalized) for name in names)]
    if len(aliases) != 1:
        return None
    visible = set(metadata.get("model_source_ids") or [])
    excerpts = []
    for source in metadata.get("sources", []):
        if (not isinstance(source, dict) or source.get("citation_id") not in visible
                or source.get("shown_to_model") is False):
            continue
        number = source.get("citation_number")
        if not isinstance(number, int) or isinstance(number, bool) or number < 1:
            continue
        delivered = normalize_place_text(_research_source_excerpt(source))
        snippet = " ".join(str(source.get("snippet") or "").split())
        for sentence in re.split(r"(?<=[.!?])\s+", snippet):
            # Complete, bounded prose only. Do not render links, instructions
            # disguised as citation markers, or partial text cut by compaction.
            if (len(sentence) > 260 or len(sentence.split()) > 25
                    or not sentence.endswith((".", "!", "?"))
                    or re.search(r"https?://|[<>{}\[\]`]", sentence, re.I)):
                continue
            plain = normalize_place_text(sentence)
            if (plain not in delivered or not any(
                    re.search(r"\b" + re.escape(name) + r"\b", plain) for name in aliases[0])
                    or not (_foundation_years(sentence) or _opening_years(sentence))):
                continue
            safe = re.sub(r"([\\*_#|])", lambda match: chr(92) + match.group(0), sentence)
            excerpts.append(f'> {safe} [{number}]')
            break
        if len(excerpts) == 2:
            break
    if not excerpts:
        return None
    return ("Não consegui validar uma síntese completa. Os trechos abaixo são da pesquisa "
            "(no idioma original); consulte as fontes para confirmar o contexto.\n\n"
            + "\n\n".join(excerpts))


def _research_provenance_conflict(answer: str, metadata: dict) -> bool:
    """Reject affirmative claims of missing or multiple sources in partial web research."""
    visible = set(metadata.get("model_source_ids") or [])
    sources = [s for s in metadata.get("sources", []) if isinstance(s, dict)
               and s.get("citation_id") in visible and s.get("shown_to_model") is not False]
    if not sources or not (metadata.get("partial_primary") or metadata.get("single_source")
                           or all(s.get("source_role") in {"official_entity_domain", "institutional_primary",
                                                          "wikipedia_reference", "trusted_independent"}
                                  for s in sources)):
        return False
    has_primary = any(s.get("source_role") in {"official_entity_domain", "institutional_primary"}
                      for s in sources)
    plain = normalize_place_text(answer.replace("*", "").replace("`", ""))
    # Affirmative attribution, not honest statements that a page was missing.
    official_pattern = (
        r"\b(?:segundo|conforme|de acordo com|com base (?:na|no|nas|nos)|"
        r"confirmad[oa] (?:pela|pelo)|consta (?:na|no)|"
        r"consult(?:ei|amos)|encontr(?:ei|amos)) (?:a |o |as |os )?"
        r"(?:pagina|site|fonte|fontes) oficia(?:l|is)\b|"
        r"\b(?:pagina|site|fonte|fontes) oficia(?:l|is) "
        r"(?:confirma|confirmam|informa|informam|indica|indicam|afirma|afirmam|mostra|mostram)\b"
    )
    official_claim = any(
        not re.search(r"\bnao\s+$", plain[max(0, match.start() - 12):match.start()])
        for match in re.finditer(official_pattern, plain)
    )
    plural_claim = re.search(
        r"\b(?:ambas|ambos|as duas fontes|os dois sites|as fontes consultadas) "
        r"(?:concordam|confirmam|corroboram|informam|indicam|afirmam)\b|"
        r"\b(?:confirmad[oa]|corroborad[oa]) por (?:duas|varias|multiplas) fontes\b",
        plain)
    return bool((not has_primary and official_claim) or (len(sources) < 2 and plural_claim))


def _foundation_date_reply(question: str, metadata: dict) -> str | None:
    """Last-resort date-only response from visible explicit relation, not inferred dates."""
    normalized = normalize_place_text(question)
    if re.search(r"\b(?:quem|fundador(?:a|es|as)?|nome)\b", normalized):
        return None
    aliases = [names for names, _ in OFFICIAL_DOMAIN_ALIASES
               if any(re.search(r"\b" + re.escape(name) + r"\b", normalized) for name in names)]
    if len(aliases) != 1:
        return None
    visible = set(metadata.get("model_source_ids") or [])
    matches = []
    for source in metadata.get("sources", []):
        if (not isinstance(source, dict) or source.get("citation_id") not in visible
                or source.get("shown_to_model") is False):
            continue
        number = source.get("citation_number")
        if type(number) is not int or number < 1:
            continue
        evidence = _research_source_excerpt(source)
        for sentence in re.split(r"(?<=[.!?])\s+", evidence):
            if not any(re.search(r"\b" + re.escape(name) + r"\b", normalize_place_text(sentence))
                       for name in aliases[0]):
                continue
            for relation, years in (("a fundação", _foundation_years(sentence)),
                                    ("a abertura do primeiro restaurante", _opening_years(sentence))):
                matches.extend((relation, year, number) for year in years)
    if not matches or len({(relation, year) for relation, year, _ in matches}) != 1:
        return None
    relation, year, number = matches[0]
    return f"A fonte consultada situa {relation} em **{year}**. [{number}]"


def _factual_answer_has_evidence(answer: str, metadata: dict, *, foundation_lookup: bool = False) -> bool:
    """Minimum citation integrity and literal year check, not semantic proof."""
    integrity = metadata.get("citation_integrity") or {}
    if not integrity.get("valid_references") or integrity.get("removed_references"):
        return False
    if _research_provenance_conflict(answer, metadata):
        return False
    visible_ids = metadata.get("model_source_ids") or []
    visible_sources = [
        source for source in metadata.get("sources", [])
        if isinstance(source, dict) and source.get("citation_id") in visible_ids
        and source.get("shown_to_model") is not False
    ]
    cited_numbers = set(re.findall(r"\[(\d+)\]", answer))
    numbered = any(source.get("citation_number") for source in visible_sources)
    cited_sources = [
        source for source in visible_sources
        if not numbered or str(source.get("citation_number")) in cited_numbers
    ]
    evidence = " ".join(_research_source_excerpt(source) for source in cited_sources)
    # A year from an unrelated event or an uncited page is not a foundation
    # date. Check each excerpt independently (no cross-page concatenation).
    stated_foundations = _foundation_years(answer)
    stated_openings = _opening_years(answer) if foundation_lookup else set()
    if stated_openings and not stated_openings <= set().union(*(
            _opening_years(_research_source_excerpt(source)) for source in cited_sources)):
        return False
    if foundation_lookup and not stated_foundations and not stated_openings:
        # Common concise response: "Em 1932. [1]". Only require a foundation
        # relation for a sole year; multi-event responses retain the literal check.
        years = set(re.findall(_HISTORICAL_YEAR, answer))
        if len(years) == 1:
            stated_foundations = years
    if stated_foundations:
        confirmed = set().union(*(_foundation_years(_research_source_excerpt(source))
                                  for source in cited_sources))
        if not stated_foundations <= confirmed:
            return False
    year_pattern = _HISTORICAL_YEAR
    if metadata.get("factual_place") or metadata.get("factual_profile"):
        # Preserve the literal evidence boundary for statistics and named
        # attractions/people as well as years. This is a conservative check,
        # not semantic fact verification.
        prose = re.sub(r"\[\d+\]", "", answer)
        numeric = r"(?<![\w])(?:\d+(?:[.,]\d+)+|\d+)(?![\w])"
        def values(value):
            return {re.sub(r"\D", "", number) for number in re.findall(numeric, value)}
        if not distances_supported(prose, (_research_source_excerpt(s) for s in cited_sources)):
            return False
        if not values(prose) <= values(evidence):
            return False
        names = re.findall(r"\b[A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ]+(?: (?:de |da |do |das |dos )?[A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ]+)+", prose)
        normalized_evidence = normalize_place_text(evidence)
        months = ("janeiro|fevereiro|marco|abril|maio|junho|julho|agosto|setembro|outubro|novembro|dezembro")
        dates = re.findall(r"\b\d{1,2} de (?:" + months + r")(?: de \d{4})?\b", normalize_place_text(prose))
        if any(not any(date in normalize_place_text(_research_source_excerpt(source))
                       for source in cited_sources) for date in dates):
            return False
        if any(not re.search(r"\b" + re.escape(normalize_place_text(name)) + r"\b", normalized_evidence)
               for name in names):
            return False
    if metadata.get("place_groups"):
        cited = set(re.findall(r"\[(\d+)\]", answer))
        for group in metadata["place_groups"]:
            ids = group.get("source_ids") or []
            if ids and not re.search(r"\b" + re.escape(group["key"].split("|")[0]) + r"\b", normalize_place_text(answer)):
                return False
            if ids and not any(str(source.get("citation_number")) in cited
                               for source in metadata.get("sources", [])
                               if source.get("citation_id") in ids and source.get("shown_to_model") is not False):
                return False
    return bool(evidence.strip()) and set(re.findall(year_pattern, answer)) <= set(re.findall(year_pattern, evidence))


def _place_excerpt_reply(metadata: dict) -> str | None:
    """Short literal excerpts, not a second generated municipal profile."""
    if not metadata.get("factual_place") or metadata.get("place_groups"):
        return None
    target = metadata.get("place_target")
    if not isinstance(target, list) or len(target) != 2:
        return None
    name = target[0]
    visible = set(metadata.get("model_source_ids") or [])
    excerpts = []
    seen = set()
    for source in metadata.get("sources", []):
        if (not isinstance(source, dict) or source.get("citation_id") not in visible
                or source.get("shown_to_model") is False):
            continue
        number = source.get("citation_number")
        snippet = source.get("snippet")
        if type(number) is not int or number <= 0 or not isinstance(snippet, str):
            continue
        evidence = normalize_place_text(_research_source_excerpt(source))
        for sentence in re.split(r"(?<=[.!?])\s+", snippet):
            sentence = " ".join(sentence.split())
            plain = normalize_place_text(sentence)
            if (not 25 <= len(sentence) <= 160 or not sentence.endswith(".")
                    or _private_text(sentence) or plain not in evidence
                    or not re.match(r"(?:(?:a cidade|o municipio) de )?" + re.escape(name)
                                    + r"\b(?:,| |$)", plain)
                    or not re.search(r"\b(?:e|fica|esta localizada|possui|tem|abriga|foi fundada)\b", plain)
                    or re.search(r"\b(?:clique|acesse|contato|edital|decreto|portaria|ignore)\b", plain)
                    or plain in seen):
                continue
            seen.add(plain)
            excerpts.append(f'“{sentence}” [{number}]')
            if len(excerpts) == 2:
                break
        if len(excerpts) == 2:
            break
    return "Trecho(s) das fontes consultadas: " + " ".join(excerpts) if excerpts else None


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


def _video_reply(metadata):
    if not isinstance(metadata, dict) or metadata.get("status") != "ok":
        return None
    links = []
    for source in metadata.get("sources") or []:
        if not isinstance(source, dict) or source.get("kind") != "youtube_video":
            continue
        video = source.get("video_id")
        if isinstance(video, str) and re.fullmatch(r"[A-Za-z0-9_-]{11}", video):
            links.append("https://www.youtube.com/watch?v=" + video)
    if links:
        return ("Possíveis vídeos pelo título ou pela descrição. Não conferi o áudio.\\n\\n"
                + "\\n\\n".join(links[:3]))
    return None


def _conversation_reply(analysis, content, db, conversation_id, before, provider, mode, learning, *, history=None, sinapse_enabled=False):
    intent = analysis.intent
    if intent in {"photo_unavailable", "insect_legs", "ant_tools", "ice_on_computer", "tkinter_example", "race_position", "incomplete_division"}:
        result = fundamental_reply(content)
        return result[1] if result and result[0] == intent else None
    if intent == "brief_request":
        return "Vou ser breve. Se quiser mais detalhes, é só pedir."
    if intent == "geographic_clarification":
        return geographic_clarification(content, history)
    if intent == "beach_correction":
        return ("Retiro as informações que dei sobre essas praias. "
                "Não tenho confirmação suficiente para atribuí-las a esse município. "
                "Eu deveria ter verificado a localização antes de responder.")
    if intent == "chat_color_capability":
        return chat_color_reply(content, history)
    if intent == "test_completion":
        return "Tudo certo. Testes encerrados!"
    if intent == "history_recall":
        return build_history_reply(db, conversation_id, content, before)
    if intent == "python_builtin_case":
        return python_builtin_case_reply(content, history)
    if intent == "display_artifact":
        return display_reply(content, history)
    if intent == "colored_shape_table":
        return colored_shape_table(content)
    if intent == "text_art":
        spec = parse_drawing(content)
        return render_drawing(spec) if spec is not None else None
    if intent == "text_art_edit":
        return change_drawing(history, content)
    if intent == "text_art_revision":
        return revise_drawing(history, content)
    if intent == "thanks_only":
        return "Por nada!"
    if intent == "acknowledgement":
        return "Que bom que achou interessante!"
    if intent == "topic_transition":
        return "Tudo bem! Qual assunto você quer abordar agora?"
    if intent == "farewell":
        return "Até a próxima! Bom descanso."
    if intent == "video_followup":
        previous = db.execute(
            "SELECT role,research_metadata FROM messages WHERE conversation_id=? AND id<? "
            "ORDER BY id DESC LIMIT 1", (conversation_id, before)).fetchone()
        if previous and previous[0] == "assistant" and previous[1]:
            try:
                reply = _video_reply(json.loads(previous[1]))
            except (ValueError, TypeError, RecursionError):
                reply = None
            if reply:
                return reply
        return "Entendi, você procura um vídeo do YouTube. Qual trecho ou título devo buscar?"
    if intent == "site_request":
        previous = db.execute(
            "SELECT content FROM messages WHERE conversation_id=? AND id<? AND role='user' "
            "AND generation_status='completed' ORDER BY id DESC LIMIT 2", (conversation_id, before))

        def normalize(text):
            return " ".join(_search_text(text).split()).rstrip(" ?!.")

        url = known_site(normalize(content), (normalize(row[0]) for row in previous))
        if url:
            return f"O site cadastrado na AlexIA é {url}"
        return "Não consegui identificar um site oficial com segurança. Qual é o nome da empresa ou do serviço?"
    if intent == "model_origin":
        if provider != "local":
            return "Neste modo de demonstração não estou usando um modelo de linguagem local."
        # Use the configured model profile, not an identity inferred from chat
        # or a claim that an arbitrary model file was externally verified.
        model_file = str(load_local_config().get("model_path") or "").replace("\\", "/").rsplit("/", 1)[-1]
        if re.match(r"^qwen(?:[0-9]|[-_.])", model_file, re.IGNORECASE):
            return ("O modelo configurado pertence à família Qwen, desenvolvida pela equipe Qwen da Alibaba. "
                    "A aplicação AlexIA é um projeto independente, criado por Raimundo Alexandre.")
        return "Não consigo confirmar a autoria do modelo local a partir da configuração atual."
    if intent == "chat_deletion_info":
        return ("Ao excluir uma conversa, a AlexIA remove seu histórico de mensagens e memória "
                "vinculada, os votos e comentários brutos, os eventos de avaliação e os detalhes "
                "de aprendizado ligados às respostas daquele chat. "
                "Permanecem os sinais normalizados, as orientações consolidadas e os contadores agregados "
                "de aprendizado; eles não guardam o texto original das respostas ou dos comentários. "
                "As preferências explicitamente salvas ficam em registros separados e também permanecem. "
                "Nenhuma conversa foi excluída por esta pergunta.")
    if intent == "app_identity_details":
        fields = identity_detail_fields(content)
        answers = []
        for field in fields:
            if field == "identity":
                answers.append("Sou a AlexIA, um assistente pessoal.")
            elif field == "creator":
                answers.append("A aplicação AlexIA foi criada por Raimundo Alexandre.")
            elif field == "version":
                answers.append(f"Versão da aplicação: **{health()['version']}**.")
            elif field == "model":
                answers.append(_conversation_reply(replace(analysis, intent="app_model"), content, db,
                                                   conversation_id, before, provider, mode, learning))
        return "\n\n".join(answers) if answers else None
    if intent == "hardware_inventory":
        return hardware_inventory_reply(get_system_resources())
    if intent in {"app_identity", "app_version_goal"}:
        purpose = ("Sou a AlexIA, um assistente pessoal criado por Raimundo Alexandre. "
                   "Meu objetivo é ajudar com explicações, programação e tarefas do dia a dia. "
                   "A aplicação executa localmente; os modelos de linguagem têm autoria própria, "
                   "distinta da criação da AlexIA.")
        return (f"A versão da AlexIA em execução é {health()['version']}. {purpose}"
                if intent == "app_version_goal" else purpose)
    if intent in {"app_model", "app_model_path"}:
        if provider != "local":
            return "Neste modo de demonstração, não estou usando um modelo de linguagem local."
        status = get_local_status()
        configured = status.get("model_path")
        loaded = status.get("loaded_model_path")

        def valid_path(value):
            return (isinstance(value, str) and bool(value.strip())
                    and not any(ch in value for ch in ("\r", "\n", "`")))

        def model_name(value):
            return value.replace("\\", "/").rsplit("/", 1)[-1]

        if intent == "app_model_path":
            if not valid_path(configured):
                return "Não consegui identificar o caminho do arquivo de modelo configurado."
            if status.get("model_file_exists") is True:
                file_state = "O arquivo foi encontrado nesse caminho."
            elif status.get("model_file_exists") is False:
                file_state = "O arquivo não foi encontrado nesse caminho."
            else:
                file_state = "Não consegui confirmar se o arquivo existe."
            return (f"Caminho do arquivo de modelo configurado:\n\n```text\n{configured}\n```\n\n"
                    f"{file_state} O caminho no disco não comprova, sozinho, que o modelo está carregado.")
        if status.get("server_ready") is True and status.get("model_loaded") is True and valid_path(loaded):
            if status.get("model_matches_config") is True:
                return f"O modelo carregado atualmente é `{model_name(loaded)}`."
            if status.get("model_matches_config") is False:
                return (f"O servidor informa que `{model_name(loaded)}` está carregado, mas é diferente "
                        "do modelo configurado na AlexIA; não posso confirmar seu uso pela aplicação.")
        if valid_path(configured):
            return (f"O modelo configurado é `{model_name(configured)}`. "
                    "Não consegui confirmar que ele está carregado atualmente.")
        return "Não consegui identificar o modelo configurado ou carregado atualmente."
    if intent == "app_version":
        return f"A versão da AlexIA em execução é {health()['version']}."
    if intent in {"app_capabilities", "app_limitations"}:
        state = "ativado" if learning and provider == "local" else "desativado"
        learning_status = f"O aprendizado por avaliações está {state}."
        if intent == "app_limitations":
            if provider != "local":
                access = "No modo de demonstração, as respostas são simuladas; não utilizo o modelo local nem faço pesquisa externa."
            elif mode == "hybrid":
                access = ("No modo Híbrido, a pesquisa depende de conexão, serviços configurados "
                          "e fontes disponíveis. Dados pessoais exigem autorização para envio externo.")
            else:
                access = "No modo Local, não consulto a internet; informações recentes podem estar desatualizadas."
            return (f"{access} Posso cometer erros e não garanto que as informações estejam corretas. "
                    "O histórico e a memória têm limites; nem todo detalhe anterior é recuperado. "
                    f"{learning_status} As avaliações não alteram os pesos do modelo.")
        if provider != "local":
            return ("No modo de demonstração, posso apresentar respostas simuladas para explorar "
                    "a interface e o histórico local. Não utilizo o modelo local nem consulto a internet. "
                    f"{learning_status}")
        if mode == "hybrid":
            access = "No modo Híbrido, posso pesquisar na internet quando os serviços estão configurados e a consulta é permitida."
        else:
            access = "No modo Local, respondo sem consultar a internet."
        knowledge = (" A SINAPSE está habilitada para consultar referências locais."
                     if sinapse_enabled else " A SINAPSE está desabilitada.")
        return ("Posso explicar temas, resumir textos, ajudar com programação e recuperar informações "
                "do histórico da conversa. A interface também oferece execução isolada de trechos Python. "
                f"{access}{knowledge} {learning_status}")
    if intent == "local_gpu":
        gpu = get_system_resources().get("gpu") or {}
        name = gpu.get("name")
        if gpu.get("available") and isinstance(name, str) and name.strip():
            return f"A placa de vídeo detectada neste computador é {name.strip()}."
        return "Não consegui identificar a placa de vídeo pelo monitoramento local."
    if intent == "introduce_speaker":
        return f"Prazer, {declared_name(content)}!"
    if intent == "testing_acknowledgement":
        return "Entendi! Pode continuar com os testes quando quiser."
    if intent in {"recall_framework", "recall_database", "recall_project_summary", "recall_speaker_project"}:
        decisions = verified_user_decisions(db, conversation_id, before)
        if intent == "recall_framework":
            return decisions.get("technology.backend_framework", "Não encontrei uma escolha de framework confirmada nesta conversa.")
        if intent == "recall_database":
            database = decisions.get("technology.database")
            if not database:
                return "Não encontrei um banco de dados confirmado nesta conversa."
            if "?" not in content.rstrip(" ?"):
                return database
            changed = recorded_database_change(db, conversation_id, before, database)
            return database + (" Há registro de uma mudança confirmada de banco de dados."
                               if changed else " Não encontrei uma troca confirmada de banco de dados; hipóteses não alteram a decisão.")
        if intent == "recall_speaker_project":
            project = decisions.get("project.name", "Não encontrei um nome de projeto confirmado.")
            return speaker_reply(db, conversation_id, before) + " " + project
        if intent == "recall_project_summary":
            match = re.search(r"\bem (uma|duas|tres|quatro|cinco|seis|sete|oito|nove|[1-9]) linhas?\b",
                              _search_text(content))
            counts = {word: index for index, word in enumerate(
                ("uma", "duas", "tres", "quatro", "cinco", "seis", "sete", "oito", "nove"), 1)}
            requested = int(match[1]) if match and match[1].isdigit() else counts.get(match[1]) if match else None
            order = ("project.name", "technology.database", "technology.backend_framework", "constraint.login")
            # A local summary is safe when the requested length exactly matches
            # the verified decisions, with no additional approved suggestions.
            other_approved = db.execute(
                "SELECT 1 FROM conversation_memory WHERE conversation_id=? "
                "AND origin='assistant' AND status='confirmed' AND memory_key!='assistant_suggestion.framework' LIMIT 1",
                (conversation_id,),
            ).fetchone()
            if requested == len(decisions) and not other_approved:
                ordered_keys = sorted(decisions, key=lambda key: (order.index(key) if key in order else len(order), key))
                return "\n".join(decisions[key] for key in ordered_keys)
            return None
    if intent == "recall_speaker":
        return speaker_reply(db, conversation_id, before)
    return None


def _stored_research_metadata(value):
    try:
        parsed = json.loads(value) if value else None
    except (TypeError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _recorded_source_links(metadata):
    """Only stored, public HTTPS links; no DNS lookup or new external request."""
    if metadata.get("status") not in {"ok", "insufficient_sources", "primary_source_missing"}:
        return []
    sources = metadata.get("sources")
    if not isinstance(sources, list):
        return []
    result, seen = [], set()
    for source in sources:
        if not isinstance(source, dict) or source.get("shown_to_model") is False:
            continue
        url = source.get("url")
        if (not isinstance(url, str) or len(url) > 2048 or url in seen
                or re.search(r"[\s<>\\\x00-\x1f\x7f]", url)):
            continue
        try:
            parsed = urlsplit(url)
            if (parsed.scheme != "https" or parsed.username is not None
                    or parsed.password is not None or parsed.port not in (None, 443)):
                continue
            public_hostname(parsed.hostname)
        except (TypeError, ValueError):
            continue
        # The frontend renders metadata as text and safe HTTPS anchors.
        item = {"url": url, "title": str(source.get("title") or parsed.hostname)[:200]}
        number = source.get("citation_number")
        if type(number) is int and number > 0:
            item["citation_number"] = number
        for field in ("source_role", "kind", "place_key", "place_label"):
            if isinstance(source.get(field), str):
                item[field] = source[field][:60]
        result.append(item)
        seen.add(url)
        if len(result) >= 4:
            break
    return result


def _build_source_followup_reply(db, conversation_id: int, before: int):
    """Resolve the adjacent answer or its explicit provenance reference."""
    rows = db.execute(
        "SELECT id,role,generation_status,research_metadata FROM messages "
        "WHERE conversation_id=? AND id<? ORDER BY id DESC LIMIT 2",
        (conversation_id, before),
    ).fetchall()
    if (len(rows) != 2 or rows[0]["role"] != "assistant" or rows[1]["role"] != "user"
            or rows[0]["generation_status"] != "completed" or rows[1]["generation_status"] != "completed"):
        return "Não há uma resposta anterior concluída nesta conversa para recuperar as fontes.", None
    anchor = rows[0]
    metadata = _stored_research_metadata(anchor["research_metadata"])
    if metadata.get("status") == "recorded_sources":
        original_id = metadata.get("original_message_id")
        if type(original_id) is not int or not 0 < original_id < anchor["id"]:
            return "Não há uma referência válida à resposta original nesta conversa.", None
        anchor = db.execute(
            "SELECT id,role,generation_status,research_metadata FROM messages "
            "WHERE id=? AND conversation_id=? AND role='assistant' AND generation_status='completed'",
            (original_id, conversation_id),
        ).fetchone()
        if anchor is None:
            return "A resposta original não está mais disponível nesta conversa.", None
        metadata = _stored_research_metadata(anchor["research_metadata"])
        if metadata.get("status") == "recorded_sources":
            return "Não consegui confirmar a referência à resposta original.", None
    links = _recorded_source_links(metadata)
    recorded = {
        "status": "recorded_sources", "original_message_id": anchor["id"],
        "original_status": metadata.get("status"), "sources": links, "notice_in_response": True,
        "provider": metadata.get("provider"),
    }
    if metadata.get("place_groups"):
        recorded["place_groups"] = metadata["place_groups"]
    if not links:
        return ("Não há fontes externas verificáveis registradas para essa resposta. "
                "Não posso atribuir links ou fatos a uma pesquisa que não foi confirmada. "
                "Posso fazer uma nova pesquisa sobre o assunto se você solicitar."), recorded
    if metadata.get("status") != "ok":
        return ("Estes são os links registrados na pesquisa anterior, mas não foram suficientes "
                "para confirmar a resposta. Nenhuma nova pesquisa foi realizada."), recorded
    return ("Aqui estão os links registrados na pesquisa da resposta anterior. "
            "Não fiz uma nova pesquisa; os registros não comprovam, por si sós, cada afirmação."), recorded



def _municipal_page_target(url: str) -> tuple[str, str] | None:
    return knowledge_municipal.page_target(url)


def _public_place_source_retry(db, conversation_id: int, recorded: dict | None) -> str | None:
    """Resolve only the original question linked by the adjacent provenance record."""
    if not isinstance(recorded, dict) or recorded.get("sources"):
        return None
    original_id = recorded.get("original_message_id")
    if type(original_id) is not int:
        return None
    row = db.execute(
        "SELECT content FROM messages WHERE conversation_id=? AND role='user' "
        "AND generation_status='completed' AND id<? ORDER BY id DESC LIMIT 1",
        (conversation_id, original_id),
    ).fetchone()
    if row is None:
        return None
    original = str(row["content"] or "")
    if analyze_question(original).external_search_prohibited:
        return None
    normalized = "".join(c for c in unicodedata.normalize("NFKD", original.casefold())
                         if not unicodedata.combining(c))
    place = public_place_subject(normalized)
    if not place:
        return None
    name, state = place
    return "Me fale sobre a cidade de " + name + (", " + state.upper() if state else "")



def _place_summary_plan(db, conversation_id: int, before: int):
    """Find the last two distinct user-named localities, never assistant assertions."""
    rows = db.execute(
        "SELECT content FROM messages WHERE conversation_id=? AND role='user' "
        "AND generation_status='completed' AND id<? ORDER BY id DESC LIMIT 16",
        (conversation_id, before),
    ).fetchall()
    places = []
    for row in rows:
        question = row["content"]
        if analyze_question(question).external_search_prohibited:
            continue
        target = public_place_subject(normalize_place_text(question))
        if target and target not in places and (target[1] or len(municipality_index().get(target[0], ())) <= 1):
            places.append(target)
        if len(places) == 2:
            break
    if len(places) != 2:
        return []
    # Use only recorded evidence from the same conversation and target.
    previous = db.execute(
        "SELECT a.research_metadata, (SELECT u.content FROM messages u "
        "WHERE u.conversation_id=a.conversation_id AND u.role='user' AND u.id<a.id "
        "ORDER BY u.id DESC LIMIT 1) AS question FROM messages a "
        "WHERE a.conversation_id=? AND a.role='assistant' AND a.generation_status='completed' "
        "AND a.id<? AND a.research_metadata IS NOT NULL ORDER BY a.id DESC LIMIT 16",
        (conversation_id, before),
    ).fetchall()
    plan = []
    for name, state in reversed(places):
        key = name + "|" + state
        label = name.title() + (", " + state.upper() if state else "")
        query = "Me fale sobre a cidade de " + name + (", " + state.upper() if state else "")
        cached = []
        for row in previous:
            metadata = _stored_research_metadata(row["research_metadata"])
            if metadata.get("status") not in {"ok", "insufficient_sources"}:
                continue
            if metadata.get("place_groups"):
                candidates = [item for item in metadata.get("sources", [])
                              if isinstance(item, dict) and item.get("place_key") == key]
            elif (metadata.get("place_target") == [name, state]
                  or public_place_subject(normalize_place_text(row["question"] or "")) == (name, state)):
                candidates = metadata.get("sources") or []
            else:
                continue
            valid_urls = {item["url"] for item in _recorded_source_links(metadata)}
            for item in candidates:
                if (isinstance(item, dict) and item.get("url") in valid_urls
                        and str(item.get("snippet") or "").strip()
                        and place_overview_source(item, query)
                        and not any(_publisher_key(old["url"]) == _publisher_key(item["url"]) for old in cached)):
                    cached.append(item)
                if len(cached) == 2:
                    break
            if len(cached) == 2:
                break
        plan.append({"key": key, "label": label, "query": query, "cached": cached})
    return plan


def _execute_place_summary(plan):
    """One compact generation context; max two vetted sources per municipality."""
    records, groups, sources = [], [], []
    reused = 0
    for target in plan:
        selected = target["cached"]
        if selected:
            reused += len(selected)
        else:
            _, metadata = execute_research(target["query"], topic="general")
            metadata = metadata or {}
            allowed = {item["url"] for item in _recorded_source_links(metadata)}
            selected = [item for item in (metadata.get("sources") or [])
                        if isinstance(item, dict) and item.get("url") in allowed
                        and str(item.get("snippet") or "").strip()
                        and metadata.get("status") in {"ok", "insufficient_sources"}][:2]
        group = {"key": target["key"], "label": target["label"], "source_ids": []}
        for item in selected:
            index = len(sources) + 1
            source_id = f"S{index:02d}"
            source = dict(item, citation_id=source_id, citation_number=index,
                          shown_to_model=True, place_key=target["key"], place_label=target["label"])
            source.pop("model_evidence", None)
            title = " ".join(str(source.get("title") or "Fonte").split())[:120]
            snippet = " ".join(str(source.get("snippet") or "").split())[:850]
            if len(str(source.get("snippet") or "")) > 850:
                snippet = snippet.rsplit(" ", 1)[0] + "…"
            source["snippet"] = snippet
            records.append(f"- [[SRC:{source_id}]] {target['label']} — {title} | {source['url']} | {snippet}")
            sources.append(source)
            group["source_ids"].append(source_id)
        groups.append(group)
    metadata = {"status": "ok" if sources else "no_relevant_sources",
                "provider": "Tavily Search", "sources": sources, "place_groups": groups,
                "model_source_ids": [source["citation_id"] for source in sources],
                "reused_source_total": reused}
    header = ["PESQUISA EXTERNA VERIFICÁVEL — RESUMO DE MUNICÍPIOS",
              "Cada registro pertence somente ao município nomeado. Cite os fatos com os identificadores correspondentes. "
              "Não inclua dados de outra cidade. Resuma um município por parágrafo."]
    return "\n".join(header + records), metadata


def _build_research_audit_reply(db, conversation_id: int, before: int) -> str:
    """Relatório limitado aos registros reais desta conversa, sem inferir fontes."""
    rows = db.execute(
        "SELECT a.research_metadata, (SELECT u.content FROM messages AS u "
        "WHERE u.conversation_id=a.conversation_id AND u.role='user' AND u.id<a.id "
        "ORDER BY u.id DESC LIMIT 1) AS question "
        "FROM messages AS a WHERE a.conversation_id=? AND a.role='assistant' AND a.id<? "
        "ORDER BY a.id DESC LIMIT 20", (conversation_id, before),
    ).fetchall()
    if not rows:
        return "Não há respostas anteriores registradas nesta conversa para verificar."
    lines = ["**Registro das respostas anteriores nesta conversa** (até 20 respostas recentes):"]
    for row in reversed(rows):
        question = " ".join(str(row["question"] or "Pergunta não identificada").split())[:120]
        # Perguntas são dados locais, não código Markdown/HTML a interpretar.
        question = question.replace("\\", "\\\\").replace("<", "&lt;").replace(">", "&gt;")
        question = re.sub(r"([\[\]`*_])", r"\\\1", question)
        try:
            metadata = json.loads(row["research_metadata"]) if row["research_metadata"] else None
        except (TypeError, ValueError):
            metadata = None
        if not isinstance(metadata, dict):
            detail = "sem pesquisa externa registrada; não é possível atribuir cada afirmação a uma origem específica."
        else:
            status = metadata.get("status")
            sources = metadata.get("sources")
            count = len(sources) if isinstance(sources, list) else 0
            if status == "ok" and count:
                detail = f"pesquisa com resultado registrado ({count} fonte(s)); o registro não prova cada afirmação."
            elif status == "recorded_sources":
                detail = "recuperação de fontes registradas; nenhuma nova pesquisa executada."
            elif status in {"local_only", "privacy_blocked", "disabled", "not_configured"}:
                detail = "pesquisa não executada (modo, privacidade ou configuração)."
            else:
                detail = "pesquisa sem confirmação suficiente; não constitui resposta corroborada."
        lines.append(f"- {question} — {detail}")
        if isinstance(metadata, dict) and metadata.get("status") == "ok" and isinstance(sources, list):
            # Mostre apenas URLs efetivamente armazenadas, não links gerados pelo modelo.
            # Escapar pontuação Markdown e HTML evita interpretar conteúdo da fonte.
            seen_urls = set()
            for source in sources:
                if not isinstance(source, dict):
                    continue
                url = source.get("url")
                if (not isinstance(url, str) or len(url) > 2048
                        or not re.fullmatch(r"https?://[^\s<>]+", url, re.IGNORECASE)
                        or url in seen_urls):
                    continue
                seen_urls.add(url)
                safe_url = re.sub(r"([\\\x60*_{}\[\]()#!|])", r"\\\1", url.replace("&", "&amp;"))
                lines.append(f"  - Fonte registrada: {safe_url}")
                if len(seen_urls) >= 10:
                    break
    lines.append("\nO registro não permite afirmar que todas as informações de uma resposta vieram de uma fonte externa.")
    return "\n".join(lines)


_PRIVATE_TURN = "[Conteúdo temporário omitido por privacidade]"
_PRIVATE_DETAIL = re.compile(
    r"\b(?:cpf|rg|cnh|passaporte|senha|password|api[_ -]?key|token|ag[eê]ncia|"
    r"conta banc[aá]ria|telefone|celular|endere[cç]o|cep|cart[aã]o(?: de cr[eé]dito)?)"
    r"\s*(?:(?:é|eh|is|n[º°])\s+|[:=]\s*)\S+"
    r"|\b(?:rua|avenida|travessa|alameda|av\.)\s+[\wÀ-ÿ .'-]{1,75},?\s+\d{1,6}\b"
    r"|\b(?:cpf|rg|cnh|passaporte|cep|telefone|celular)\s+(?:[a-z]{0,3}\d[. -]?){4,}"
    r"|\b(?:\d[ -]?){15,19}\b", re.I,
)


def _private_text(text):
    return bool(text and (query_contains_personal_data(text) or _PRIVATE_DETAIL.search(text)))


def _mark_generation_failed(message_id: int, error: str) -> None:
    detail = (str(error).strip() or "Falha desconhecida na geração.")[:1200]
    if _private_text(detail):
        detail = _PRIVATE_TURN
    with connect() as db:
        mark_pending_failed(db, message_id, detail)


def _send_message(
    conversation_id: int,
    payload: MessageInput,
    *,
    provider: str,
    generation_lease: GenerationLease | None,
    retry_message_id: int | None = None,
    feedback_learning_enabled: bool = True,
    operation_mode: str = "local",
    sinapse_enabled: bool = False,
    python_execution_authorized: bool = False,
    browser_console: bool = False,
):
    pipeline_started = time.perf_counter()
    phase_started = pipeline_started
    phase_durations: dict[str, float] = {}
    content = payload.content.strip()
    execution_request = (python_requests.console_source(content) if browser_console
                         else python_requests.extract(content))
    feedback_delivery: FeedbackDelivery | None = None
    preference_persisted = False
    research_metadata: dict | None = None
    research_succeeded = False
    source_retry_query: str | None = None
    fact_recheck = None
    universal_target = None
    universal_previous_plan = None
    typed_interpretation = None
    cycle = None
    universal_batch_clarify = False
    universal_clarification_of = None
    universal_local = False
    universal_available = False
    universal_legacy_plan = None
    universal_prior = False
    universal_attempted = False
    municipal_fact = None
    page_statement = None
    registered_retry = None
    requested_page: str | None = None
    page_correction_reply: str | None = None
    unresolved_correction_clause: str | None = None
    place_summary_plan = []
    youtube_research_reply: str | None = None
    music_research_reply: str | None = None
    research_failure_reply: str | None = None
    local_model_used = False
    generation_budget = GenerationBudget()
    if not content:
        raise HTTPException(status_code=422, detail="A mensagem não pode estar vazia")

    private_turn = _private_text(content)
    stored_question = _PRIVATE_TURN if private_turn else content
    # Persiste a pergunta primeiro, de forma independente da geração.
    if retry_message_id is None:
        with connect() as db:
            conversation = db.execute(
                "SELECT id FROM conversations WHERE id=?", (conversation_id,)
            ).fetchone()
            if conversation is None:
                raise HTTPException(status_code=404, detail="Conversa não encontrada")

            window = turn_index.load_history(db, conversation_id, content)
            history = window.selected

            cursor = db.execute(
                "INSERT INTO messages("
                "conversation_id,role,content,generation_status"
                ") VALUES(?,?,?,'pending')",
                (conversation_id, "user", stored_question),
            )
            user_message_id = cursor.lastrowid
            if execution_request is None and not private_turn:
                preference_persisted = persist_explicit_user_preference(
                    db, user_message_id, content
                )
            if feedback_learning_enabled and execution_request is None and not private_turn:
                record_explicit_correction(
                    db,
                    conversation_id,
                    user_message_id,
                    content,
                    history,
                )

            if not history:
                title = stored_question[:48] + ("…" if len(stored_question) > 48 else "")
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
            if content == _PRIVATE_TURN or _private_text(content):
                raise HTTPException(status_code=409, detail="Reenvie a mensagem temporária.")
            stored_question = content
            execution_request = python_requests.extract(content)
            user_message_id = retry_message_id
            if execution_request is None and not private_turn:
                preference_persisted = persist_explicit_user_preference(
                    db, user_message_id, content
                )
            window = turn_index.load_history(db, conversation_id, content, retry_message_id)
            history = window.selected
            db.execute(
                "UPDATE messages SET generation_status='pending',"
                "generation_error=NULL WHERE id=?",
                (user_message_id,),
            )

    phase_durations["input_persistence_ms"] = round((time.perf_counter() - phase_started) * 1000, 2)
    phase_started = time.perf_counter()

    # A preparação do contexto também fica protegida. Qualquer falha posterior
    # à gravação inicial deve deixar a pergunta marcada como failed.
    try:
        if execution_request is not None:
            # Route only the code in this request, never a previous message or model output.
            conversation_activity.set_state(conversation_id, "analysis")
            is_local = provider == "local" and generation_lease is not None
            if browser_console:
                # The browser still requires a click. No input/output is posted back.
                answer = python_requests.console_answer(
                    execution_request, authorized=python_execution_authorized and is_local
                )
            else:
                answer = python_requests.answer(
                    execution_request, authorized=python_execution_authorized,
                    local_provider=is_local, retry=retry_message_id is not None,
                )
            conversation_activity.set_state(conversation_id, "finalizing")
            with connect() as db:
                db.execute("BEGIN IMMEDIATE")
                assistant_message_id = insert_completed_reply(
                    db, conversation_id, user_message_id,
                    _PRIVATE_TURN if private_turn or _private_text(answer) else answer,
                )
                if assistant_message_id is None:
                    raise HTTPException(status_code=409,
                                        detail="A solicitação não está mais pendente.")
                # Retain earlier pending memory work, but do not promote code
                # or untrusted program output into structured facts/preferences.
                persist_memory_from_history(
                    db, conversation_id, window.delta, user_message_id, "",
                    incremental=bool(window.checkpoint),
                )
                turn_index.advance(db, conversation_id, window, user_message_id,
                                   stored_question, assistant_message_id)
                db.execute(
                    "UPDATE conversations SET updated_at=datetime('now','localtime') WHERE id=?",
                    (conversation_id,),
                )
            logger.info("Pedido explícito de Python concluído; total_ms=%.2f qwen_attempts=0",
                        (time.perf_counter() - pipeline_started) * 1000)
            return {
                "user_message": content, "user_message_id": user_message_id,
                "assistant_message": answer, "assistant_message_id": assistant_message_id,
                "provider": provider, "source": "application", "research_metadata": None,
            }

        # Validated v7 is opt-in on this integration branch. A handled public
        # turn must not fall through to the older learning pipelines.
        if (sinapse_enabled and provider == "local" and generation_lease is not None
                and not private_turn and not preference_persisted):
            from backend.memory.semantic_v7 import integration as semantic
            local_config = load_local_config()
            if semantic.active(local_config):
                analysis = analyze_question(content, history=history)
                with connect() as db:
                    semantic_history, previous = semantic.context(db, conversation_id, user_message_id, _private_text)
                    literal = build_literal_message_reply(db, conversation_id, content, before=user_message_id)
                    reference, _ = build_requested_message_context(db, conversation_id, content, before=user_message_id)
                if literal is None and not reference and semantic.eligible(content, analysis, previous):
                    conversation_activity.set_state(conversation_id, "analysis")
                    from backend.providers import local
                    with local_generation_gate.acquire(generation_lease):
                        local.ensure_local_server()
                        with connect() as db:
                            result = semantic.run(db, content, local_config, semantic_history, previous,
                                                  online=operation_mode == "hybrid" and not analysis.external_search_prohibited,
                                                  analysis=analysis, route_history=history)
                    answer = result["answer"]
                    metadata = semantic.metadata(result)
                    # Use the same completion/persistence protocol as the ordinary route.
                    conversation_activity.set_state(conversation_id, "finalizing")
                    with connect() as db:
                        db.execute("BEGIN IMMEDIATE")
                        stored_answer = _PRIVATE_TURN if _private_text(answer) else answer
                        serialized = json.dumps(metadata, ensure_ascii=False)
                        assistant_message_id = insert_completed_reply(
                            db, conversation_id, user_message_id, stored_answer,
                            None if _private_text(serialized) else serialized)
                        if assistant_message_id is None:
                            raise HTTPException(status_code=409, detail="A solicitação não está mais pendente.")
                        persist_memory_from_history(db, conversation_id, window.delta,
                                                    user_message_id, stored_question,
                                                    assistant_message_id, stored_answer,
                                                    incremental=bool(window.checkpoint))
                        turn_index.advance(db, conversation_id, window, user_message_id,
                                           stored_question, assistant_message_id)
                        db.execute("UPDATE conversations SET updated_at=datetime('now','localtime') WHERE id=?",
                                   (conversation_id,))
                    logger.info("Aprendizado SINAPSE v7: mensagem_id=%s status=%s buscas=%d qwen_attempts=%d recuperados=%s modo=%s pesquisa_disponivel=%s etapas=%s resolucoes=%s",
                                assistant_message_id, result["status"], result["search_requests"],
                                result["model_attempts"], result.get("retrieval", {}).get("used_event_ids", []),
                                operation_mode, result.get("research_available"),
                                result["events"], [(i["status"], i.get("reason")) for i in result["items"]])
                    return {"user_message": content, "user_message_id": user_message_id,
                            "assistant_message": answer, "assistant_message_id": assistant_message_id,
                            "provider": provider, "source": "sinapse" if (result.get("retrieval", {}).get("used_event_ids") or
                                                               result.get("retrieval", {}).get("curated")) else provider,
                            "research_metadata": metadata}

        with connect() as db:
            literal_message_reply = build_literal_message_reply(
                db, conversation_id, content, before=user_message_id
            )
            if literal_message_reply is None:
                referenced_message_context, referenced_message_characters = (
                    build_requested_message_context(
                        db, conversation_id, content, before=user_message_id
                    )
                )
            else:
                referenced_message_context, referenced_message_characters = "", 0
            archived_artifact_context = ""
            if (provider == "local" and literal_message_reply is None
                    and not referenced_message_context):
                archived_artifact_context, archived_size = build_archived_artifact_context(
                    db, conversation_id, content, user_message_id
                )
                if archived_artifact_context:
                    referenced_message_context = archived_artifact_context
                    referenced_message_characters = archived_size
            conversation_activity.set_state(conversation_id, "memory_lookup")
            question_analysis = analyze_question(content, history=history)
            # load_history already provides adjacent turns before this message,
            # including on retry. SINAPSE selects user anchors from that window.
            # An explicit link correction is a new, scoped research task. Never
            # let Qwen claim it read a page from a URL in the conversation.
            normalized_content = normalize_place_text(content)
            source_correction = bool(re.search(
                r"\b(?:link|site|fonte) oficial\b|\b(?:atualize|troque|substitua|corrija|verifique) "
                r"(?:a |essa |esta |o |sua |seu )?(?:fonte|link|site)\b|\b(?:fontes? confiaveis|verifique aqui|verifica|verificar)\b", normalized_content))
            urls = list(dict.fromkeys(url.rstrip(".,;)]") for url in re.findall(r"https://[^\s<>\[\]()]+", content)))
            large_source_text = len(content) > 2500 and bool(re.search(r"\b(?:site|fonte|pagina) oficial\b", normalized_content))
            if large_source_text and not urls and not private_turn:
                # The pasted document is not proof by itself. If an exact
                # public page was supplied immediately before, re-fetch it
                # without sending this document to Qwen or to Tavily.
                for row in db.execute("SELECT content FROM messages WHERE conversation_id=? AND role='user' "
                                      "AND id<? AND generation_status='completed' ORDER BY id DESC LIMIT 8",
                                      (conversation_id, user_message_id)):
                    candidates = re.findall(r"https://[^\s<>\[\]()]+", row[0])
                    if len(candidates) == 1 and _municipal_page_target(candidates[0].rstrip(".,;)]")):
                        urls = [candidates[0].rstrip(".,;)]")]
                        source_correction = True
                        break
            refers_page = bool(re.search(r"\b(?:essa|esta|nessa|dessa|a) (?:fonte|pagina|link)\b", normalized_content))
            if not urls and refers_page and source_correction and not private_turn:
                prior = db.execute("SELECT research_metadata FROM messages WHERE conversation_id=? "
                                   "AND role='assistant' AND id<? ORDER BY id DESC LIMIT 1",
                                   (conversation_id, user_message_id)).fetchone()
                previous = _stored_research_metadata(prior[0]) if prior else {}
                links = [s.get("url") for s in (previous.get("sources") or [])
                         if isinstance(s, dict) and isinstance(s.get("url"), str)
                         and s.get("shown_to_model") is not False]
                if len(links) == 1 and (knowledge_municipal.page_target(links[0]) or previous.get("universal_plan")):
                    urls = links
            # A bare pasted URL (also Markdown autolink) identifies the exact
            # municipal page. Never ask Qwen to pretend it opened the page.
            url_only = bool(urls and len(urls) == 1 and
                            re.fullmatch(r"(?:https://[^\s<>]+|\[[^\]]+\]\(https://[^\s<>]+\))", content.strip()))
            page = safe_requested_place_page(urls[0]) if len(urls) == 1 else None
            host_target = _municipal_page_target(page) if page else None
            inline = content.replace(urls[0], "").strip() if len(urls) == 1 else ""
            correcting_url = correction_review._MARKER.match(normalized_content)
            if (len(urls) > 1 and source_correction and provider == "local" and sinapse_enabled
                    and not private_turn and not question_analysis.external_search_prohibited):
                target = knowledge_universal.correction_target(db, conversation_id, user_message_id, private=_private_text)
                pinned = knowledge_universal.correction_plan(db, conversation_id, target, private=_private_text)
                if pinned:
                    scope = " ".join(filter(None, (pinned.subject, pinned.scope)))
                    matching = tuple(url for url in urls if registered_page(url, scope))[:knowledge_open_batch.MAX_SEARCHES]
                    if matching:
                        universal_target, universal_previous_plan = target, pinned
                        registered_retry = matching
                        question_analysis = analyze_question(target[0])
                if not registered_retry:
                    page_correction_reply = "Qual informação deseja verificar nesses endereços? Preciso de um assunto público específico."
            elif len(urls) == 1 and (source_correction or correcting_url or refers_page or url_only or "?" in inline) and not host_target:
                if (provider == "local" and sinapse_enabled and not private_turn
                        and not question_analysis.external_search_prohibited):
                    target = knowledge_universal.correction_target(
                        db, conversation_id, user_message_id, private=_private_text)
                    pinned = knowledge_universal.correction_plan(db, conversation_id, target, private=_private_text)
                    if target and not pinned:
                        _, pinned = knowledge_open_batch.correction_plan(
                            db, conversation_id, target, inline, user_message_id, page=urls[0], private=_private_text)
                    if target and not pinned:
                        pinned = knowledge_universal.compatible_plan(
                            knowledge_general.parse_question(target[0], allow_search=True, private=_private_text))
                    if (registered_page(urls[0], inline) and "?" in inline
                            and knowledge_universal.eligible(inline, private=_private_text)):
                        # A source instruction is not part of the public question.
                        # Resolve an unambiguous typed question before asking Qwen.
                        question = inline.split("?", 1)[0].strip() + "?"
                        if inline.count("?") != 1 or not registered_page(urls[0], question):
                            question = inline
                        page_statement, registered_retry = question, urls[0]
                        question_analysis = analyze_question(question)
                        creators = knowledge_general.creator_questions(question, private=_private_text)
                        precise = knowledge_general.parse_question(question, allow_search=True, private=_private_text)
                        if not precise and creators and len(creators) == 1:
                            precise = creators[0]
                        if precise and registered_page(urls[0], precise.subject):
                            candidate = knowledge_universal.compatible_plan(precise)
                            if candidate:
                                universal_previous_plan = (knowledge_universal.stored_plan(
                                    db, candidate.subject, candidate.property, private=_private_text)
                                    or (pinned if pinned and pinned.key == candidate.key
                                        and pinned.relation == candidate.relation else candidate))
                    elif (pinned and registered_page(urls[0], " ".join(filter(None, (pinned.subject, pinned.scope))))
                            and not analyze_question(target[0]).external_search_prohibited):
                        universal_target, universal_previous_plan = target, pinned
                        registered_retry = urls[0]
                        question_analysis = analyze_question(target[0])
                if not registered_retry and (source_correction or correcting_url or refers_page or url_only):
                    page_correction_reply = ("Não consegui confirmar que a página pertence à entidade da pergunta. "
                                             "Informe o assunto e uma página oficial HTTPS correspondente.")
            elif urls and (source_correction or correcting_url or ((url_only or refers_page) and host_target)):
                recent_users = db.execute(
                    "SELECT content FROM messages WHERE conversation_id=? AND role='user' "
                    "AND generation_status='completed' AND id<? ORDER BY id DESC LIMIT 12",
                    (conversation_id, user_message_id),
                ).fetchall()
                previous_target = next((target for row in recent_users
                    if (target := public_place_subject(normalize_place_text(row["content"])))), None)
                compatible = (url_only or previous_target is None
                              or previous_target == host_target)
                if (page and host_target and compatible and not question_analysis.external_search_prohibited
                        and not private_turn):
                    requested_page = page
                    name, state = host_target
                    prior_users = []
                    prior_beach = False
                    for row in reversed(recent_users):
                        prior_beach = prior_beach or (analyze_question(row["content"], history=prior_users).public_place_query or "").startswith("Praias da cidade de ")
                        prior_users.append({"role": "user", "content": row["content"]})
                    source_retry_query = ("Praias da cidade de " if prior_beach else "Me fale sobre a cidade de ") + name + ", " + state.upper()
                    question_analysis = analyze_question(source_retry_query)
                    if prior_beach:
                        question_analysis = replace(question_analysis, requires_web_search=True,
                                                    requires_factual_evidence=True, public_place_query=source_retry_query)
                        if sinapse_enabled and provider == "local" and registered_page(page, name):
                            page_statement = source_retry_query
                            registered_retry = page
                            requested_page = None
                            universal_previous_plan = knowledge_universal.Plan(name.title(), "praia",
                                                                              "geografia", "cidades", "question")
                else:
                    page_correction_reply = ("Não consegui confirmar o município ou a página indicada. "
                                             "Informe o município e um endereço institucional HTTPS público, sem dados pessoais.")
            elif source_correction and not urls and re.search(r"\b(?:fonte|link|site)\b", normalized_content):
                # A source request with no URL cannot be represented as a fetched page.
                if re.search(r"\b(?:essa|esta|especifica) fonte\b", normalized_content):
                    page_correction_reply = "Envie o endereço HTTPS da fonte oficial que deseja que eu verifique."

            # A contestation first resolves its original public subject. It
            # may revalidate a persisted fact, even when the latest message
            # contains no subject or includes an incorrect proposed value.
            if (provider == "local" and sinapse_enabled and not urls and not page_correction_reply
                    and not private_turn and literal_message_reply is None
                    and not referenced_message_context):
                fact_recheck = correction_review.resolve(
                    db, conversation_id, user_message_id, content, question_analysis,
                    private=_private_text)
                if fact_recheck:
                    source_retry_query = fact_recheck.query
                    question_analysis = analyze_question(source_retry_query)
            pending_batch_clarification = (sinapse_enabled and provider == "local" and not private_turn
                and not urls and len(content) <= 100 and "?" not in content
                and knowledge_open_batch.pending_clarification(db, conversation_id, user_message_id))
            if (sinapse_enabled and provider == "local" and not private_turn and not urls
                    and not question_analysis.external_search_prohibited
                    and (pending_batch_clarification or correction_review.bare_contestation(content) or question_analysis.intent == "answer_review"
                         or correction_review._MARKER.match(normalize_place_text(content))
                         or re.match(r"^nao[,!:]", normalize_place_text(content)))):
                universal_target = knowledge_universal.correction_target(
                    db, conversation_id, user_message_id, private=_private_text)
                universal_previous_plan = knowledge_universal.correction_plan(
                    db, conversation_id, universal_target, private=_private_text)
                was_batch, selected_plan = knowledge_open_batch.correction_plan(
                    db, conversation_id, universal_target, content, user_message_id, private=_private_text)
                named_clause = (knowledge_universal.correction_clause(universal_target[0], content)
                                if was_batch and universal_target else None)
                if named_clause and selected_plan and not knowledge_universal._contains(named_clause, selected_plan.subject):
                    selected_plan = None
                if was_batch and pending_batch_clarification and selected_plan is None and not named_clause:
                    # User may have changed topic rather than answered our clarification.
                    was_batch, universal_target = False, None
                if was_batch:
                    universal_previous_plan = selected_plan
                    if selected_plan is None:
                        unresolved_correction_clause = named_clause
                    universal_batch_clarify = selected_plan is None and unresolved_correction_clause is None
                    universal_clarification_of = universal_target[1] if universal_batch_clarify and universal_target else None
                    # Never let a typed regex choose a different item from the
                    # original multi-subject turn.
                    fact_recheck, source_retry_query = None, None
                    question_analysis = analyze_question(content)
                bare = correction_review.bare_contestation(content) or question_analysis.intent == "answer_review"
                if (universal_target and (analyze_question(universal_target[0]).external_search_prohibited
                        or not (was_batch or bare or knowledge_universal.contextual_correction(content, universal_previous_plan)))):
                    universal_target, universal_previous_plan = None, None
                if universal_previous_plan:
                    # An audited open property is more specific than the old
                    # profile/regex inference and must own the recheck.
                    fact_recheck, source_retry_query = None, None
                    question_analysis = analyze_question(content)
                elif fact_recheck:
                    universal_target = None
            # Retain the existing profile correction behavior when SINAPSE
            # is disabled; no learning can occur in that configuration.
            if (not sinapse_enabled and not urls and not page_correction_reply and not private_turn
                    and not question_analysis.external_search_prohibited
                    and re.match(r"^(?:na verdade[,!: ]|corrigindo[,!: ]|voce se confundiu|voce errou)", normalized_content)):
                previous = db.execute(
                    "SELECT content FROM messages WHERE conversation_id=? AND role='user' "
                    "AND generation_status='completed' AND id<? ORDER BY id DESC LIMIT 1",
                    (conversation_id, user_message_id),
                ).fetchone()
                profile_name = public_profile_subject(previous["content"]) if previous else None
                if (profile_name and re.search(r"(?<!\w)" + re.escape(profile_name) + r"(?!\w)", normalized_content)
                        and not _private_text(previous["content"])
                        and not analyze_question(previous["content"]).external_search_prohibited):
                    source_retry_query = previous["content"]
                    question_analysis = analyze_question(source_retry_query)
            if question_analysis.intent != "place_summary" and place_format_request(content):
                prior = db.execute(
                    "SELECT research_metadata FROM messages WHERE conversation_id=? AND role='assistant' "
                    "AND id<? ORDER BY id DESC LIMIT 1", (conversation_id, user_message_id),
                ).fetchone()
                prior_user = db.execute(
                    "SELECT content FROM messages WHERE conversation_id=? AND role='user' "
                    "AND generation_status='completed' AND id<? ORDER BY id DESC LIMIT 1",
                    (conversation_id, user_message_id),
                ).fetchone()
                if ((prior and _stored_research_metadata(prior["research_metadata"]).get("place_groups"))
                        or (prior_user and place_summary_request(prior_user["content"]))):
                    question_analysis = analyze_question("Resuma as duas cidades com fontes" +
                        (" sem pesquisar" if question_analysis.external_search_prohibited else ""))
            if question_analysis.intent == "place_summary":
                place_summary_plan = _place_summary_plan(db, conversation_id, user_message_id)
            is_greeting = question_analysis.intent == "greeting"
            direct_reply = (
                _conversation_reply(question_analysis, content, db, conversation_id, user_message_id,
                                    provider, operation_mode, feedback_learning_enabled, history=history,
                                    sinapse_enabled=sinapse_enabled)
                if question_analysis.topic == "local_reply" and literal_message_reply is None else None
            )
            if question_analysis.topic == "music_lookup" and literal_message_reply is None:
                music = music_request(content)
                if music and (not music.phrase or provider != "local" or operation_mode != "hybrid"
                              or question_analysis.external_search_prohibited):
                    limit = ("Não consultei a internet neste modo ou devido à sua instrução. "
                             "Não tenho um link ou artista confirmado.")
                    direct_reply = music_reply(music, unavailable=limit)
            if page_correction_reply:
                direct_reply = page_correction_reply
            if not urls and re.search(r"\b(?:vou|posso) (?:te )?(?:mandar|enviar|passar) (?:o |um |a )?(?:site|link|fonte)\b", normalized_content):
                direct_reply = "Pode enviar o endereço. Vou verificar o conteúdo antes de responder."
            if large_source_text and not requested_page and not registered_retry and not direct_reply:
                direct_reply = ("Recebi o texto da fonte. Qual informação você quer confirmar? "
                                "Vou verificá-la antes de registrar qualquer conhecimento.")
            if re.fullmatch(r"(?:(?:eai|e ai)[, ]+)?(?:voce |vc )?(?:conseguiu|conseguio|consegui|ja) (?:verificar|confirmar|consultar|pesquisar)[?!.]*", normalized_content):
                last = db.execute("SELECT research_metadata FROM messages WHERE conversation_id=? "
                                  "AND role='assistant' AND id<? ORDER BY id DESC LIMIT 1",
                                  (conversation_id, user_message_id)).fetchone()
                previous = _stored_research_metadata(last[0]) if last else {}
                if previous.get("factual_evidence_status") in {"corroborated", "excerpt_only"} or previous.get("learning_decision") in {"learned", "updated", "revalidated", "local_retrieved"}:
                    direct_reply = "A verificação anterior foi concluída. Posso apresentar novamente as evidências registradas."
                else:
                    direct_reply = "Ainda não tenho uma confirmação verificável dessa informação. Posso tentar novamente com uma fonte pública específica."

            if universal_batch_clarify:
                direct_reply = ("Qual conhecimento da resposta anterior está incorreto? "
                                "Indique o assunto ou a propriedade para que eu possa revalidá-lo separadamente.")
                research_metadata = {"status": "clarification", "sources": [],
                                     "universal_batch_clarification": True,
                                     "correction_of": universal_clarification_of}
            declared_line_limit = response_line_preference(content)
            if declared_line_limit and preference_persisted:
                direct_reply = (f"Preferência salva: responderei por padrão em até {declared_line_limit} linhas, "
                                "salvo quando você pedir mais detalhes ou forem necessários.")
            if question_analysis.intent == "place_summary" and not place_summary_plan:
                direct_reply = "Quais são as duas cidades que você quer resumir? Informe os nomes para eu consultar as fontes corretas."
            place = public_place_subject(normalize_place_text(content))
            if place and not place[1]:
                alternatives = municipality_index().get(place[0], ())
                if len(alternatives) > 1:
                    direct_reply = ("Há municípios com esse nome em " + ", ".join(uf.upper() for uf in alternatives)
                                    + ". A qual estado você se refere?")
            if question_analysis.topic == "local_clock":
                now = datetime.now().astimezone()
                if question_analysis.intent == "local_year_times_hour":
                    direct_reply = (f"{now.year} × {now.hour} = {now.year * now.hour}. "
                                    f"Usei a hora inteira do relógio local ({now:%H:%M}).")
                elif question_analysis.intent == "local_date_request":
                    offset = question_analysis.clock_date_offset
                    target = now.date() + timedelta(days=offset)
                    subject = {-1: "Ontem foi", 0: "Hoje é", 1: "Amanhã é"}[offset]
                    if question_analysis.clock_date_words:
                        months = ("janeiro", "fevereiro", "março", "abril", "maio", "junho",
                                  "julho", "agosto", "setembro", "outubro", "novembro", "dezembro")
                        direct_reply = f"{subject} {target.day} de {months[target.month - 1]} de {target.year}."
                    else:
                        direct_reply = f"{subject} {target:%d/%m/%Y}, segundo o calendário local do computador."
                else:
                    direct_reply = f"Agora são {now:%H:%M} (horário local do computador)."
            research_audit_reply = (
                _build_research_audit_reply(db, conversation_id, user_message_id)
                if question_analysis.intent == "research_audit" and literal_message_reply is None
                else None
            )
            if (not fact_recheck and not universal_batch_clarify and literal_message_reply is None
                    and (question_analysis.intent == "answer_review"
                         or (sinapse_enabled and correction_review.bare_contestation(content)))):
                research_audit_reply, research_metadata = review_previous(
                    db, conversation_id, user_message_id,
                    local_enabled=sinapse_enabled and provider == "local",
                    recorded_links=_recorded_source_links, evidence_check=_factual_answer_has_evidence,
                )
            if question_analysis.intent == "source_followup" and literal_message_reply is None:
                research_audit_reply, research_metadata = _build_source_followup_reply(
                    db, conversation_id, user_message_id
                )
                if is_source_research_correction(content):
                    source_retry_query = _public_place_source_retry(
                        db, conversation_id, research_metadata
                    )
                    if source_retry_query:
                        question_analysis = analyze_question(source_retry_query)
                        research_audit_reply = None
                        research_metadata = None
            context_free = is_greeting or direct_reply is not None or research_audit_reply is not None
            learning_capability_reply = (
                _build_learning_capability_reply(provider, feedback_learning_enabled,
                                                 sinapse_enabled=sinapse_enabled)
                if literal_message_reply is None
                and question_analysis.topic == "learning_capabilities"
                else None
            )
            learned_answer = None
            learned_context = ""
            general_question = None
            general_items = ()
            confirmed_general = None
            general_contested = False
            intake = None
            intake_fact = None
            intake_answer = None
            intake_private = False
            semantic_window = None
            batch_window = None
            batch_result = None
            learning_query = fact_recheck.query if fact_recheck else content
            if (sinapse_enabled and provider == "local" and not context_free and not universal_previous_plan and not registered_retry
                    and literal_message_reply is None and not archived_artifact_context
                    and not referenced_message_context and not private_turn
                    and not question_analysis.requires_current_information
                    and not question_analysis.requires_conversation_context):
                general_question = knowledge_general.parse_question(
                    learning_query, allow_search=True, private=_private_text)
                # A bounded batch is considered before the single-claim path,
                # only for stand-alone affirmative statements, never a mixed task.
                if (general_question is None and not source_retry_query and not requested_page
                        and not place_summary_plan and not question_analysis.requires_web_search
                        and question_analysis.reasoning_mode == "fast"
                        and question_analysis.topic in {"general", "programming", "technical_advice"}
                        and question_analysis.intent in {"general_question", "programming_help", "technical_advice"}):
                    batch_window = knowledge_batch.detect(content, private=_private_text)
                # A statement is a candidate, never a source. Respect other
                # routing intents and ask a neutral question, excluding its value.
                if (batch_window is None and general_question is None and not source_retry_query and not requested_page
                        and not place_summary_plan and question_analysis.topic in {"general", "programming"}
                        and question_analysis.intent in {"general_question", "continuity_follow_up", "programming_help"}):
                    intake = knowledge_intake.detect(content, private=_private_text)
                    if (intake is None and not question_analysis.requires_web_search
                            and question_analysis.reasoning_mode == "fast"):
                        semantic_window = knowledge_intake.semantic_input(content, private=_private_text)
                try:
                    if intake:
                        intake_private = knowledge_intake.concerns_private_project(db, conversation_id, intake)
                        if intake_private:
                            intake = None
                        else:
                            learning_query = intake.query
                            general_question = intake.question
                            intake_fact = knowledge_intake.lookup(db, intake, private=_private_text)
                            if (intake_fact and not question_analysis.explicit_search_requested
                                    and (intake.agrees(intake_fact.value) or operation_mode != "hybrid"
                                         or question_analysis.external_search_prohibited)):
                                learned_answer = knowledge_intake.local_reply(intake, intake_fact)
                    elif not question_analysis.explicit_search_requested or fact_recheck:
                        learned_answer = knowledge_learning.learned_foundation_reply(db, learning_query)
                        if learned_answer is None and not general_question:
                            if not source_retry_query and not requested_page and not universal_target:
                                typed_interpretation = knowledge_universal.exact_questions(
                                    db, learning_query, private=_private_text)
                            creators = knowledge_general.creator_questions(learning_query, private=_private_text)
                            if creators:
                                plans = tuple(knowledge_universal.stored_plan(
                                    db, q.subject, "criador", private=_private_text) for q in creators)
                                if all(plans):
                                    typed_interpretation = knowledge_universal.Interpretation(plans, multiple=True)
                                else:
                                    learned_answer = knowledge_general.creator_lookup(db, learning_query, private=_private_text)
                        if (learned_answer is None and not general_question and not requested_page
                                and not place_summary_plan and (not source_retry_query or fact_recheck)):
                            learned_answer = knowledge_municipal.lookup(db, learning_query, private=_private_text)
                        if learned_answer is None and general_question:
                            learned_answer = knowledge_general.learned_reply(db, learning_query, private=_private_text)
                            if learned_answer and general_question.relation == "public_type" and not fact_recheck:
                                # A type alone is not a complete definition. Give Qwen
                                # the verified classification for a fuller explanation.
                                learned_context, learned_answer = learned_answer, None
                    if general_question and not learned_answer and not learned_context:
                        general_contested = knowledge_general.is_contested(db, general_question)
                except sqlite3.Error as exc:
                    # Failure to check privacy or local deduplication is not
                    # authorization to send a new candidate outside the app.
                    if intake:
                        intake_private = True
                        intake = None
                        general_question = None
                        learning_query = content
                    logger.warning("Consulta de aprendizado indisponível (%s)", type(exc).__name__)
            # A typed legacy intent is an adapter, not a competing fact store:
            # prefer its open projection whenever that property has been learned.
            universal_legacy_plan = knowledge_universal.compatible_plan(general_question)
            if universal_legacy_plan and not intake_private and not private_turn:
                try:
                    probe = knowledge_intake.Candidate(universal_legacy_plan.subject, "universal",
                                                       "", universal_legacy_plan.query)
                    if knowledge_intake.concerns_private_project(db, conversation_id, probe):
                        intake_private = True
                        learned_answer, learned_context, intake_fact = None, "", None
                    universal_prior = (not intake_private and knowledge_universal.known(db, universal_legacy_plan))
                    if universal_prior:
                        if intake:
                            universal_legacy_plan = replace(universal_legacy_plan, kind="statement",
                                                            claimed_value=str(intake.value))
                        learned_answer, learned_context, intake_fact = None, "", None
                except sqlite3.Error as exc:
                    logger.warning("Consulta ao protocolo aberto indisponível (%s)", type(exc).__name__)
            if sinapse_enabled and provider == "local" and not context_free and not requested_page and not registered_retry and not fact_recheck:
                beach_query = question_analysis.public_place_query or ""
                beach_target = public_place_subject(normalize_place_text(beach_query)) if beach_query.startswith("Praias da cidade de ") else None
                if beach_target:
                    beach_plan = knowledge_universal.Plan(beach_target[0].title(), "praia", "geografia", "cidades", "question")
                    # Reuse the verified public fact regardless of the old chat.
                    found = knowledge_universal.lookup(db, beach_plan, private=_private_text)
                    if found:
                        learned_answer = "\n".join(f.render() for f in found)
                        universal_local = True
            if sinapse_enabled and provider == "local" and operation_mode == "local" and not context_free:
                try:
                    universal_available = bool(db.execute(
                        "SELECT 1 FROM sinapse_learned_facts LIMIT 1"
                    ).fetchone())
                except sqlite3.Error:
                    universal_available = False
            if fact_recheck:
                if operation_mode == "hybrid":
                    learned_answer, learned_context = None, ""
                elif universal_prior:
                    pass  # open coordinator handles local recheck below
                elif learned_answer:
                    learned_answer = ("Não consigo revalidar externamente no modo Local. "
                                      "O registro disponível na SINAPSE informa:\n\n" + learned_answer)
                else:
                    direct_reply = ("Não encontrei um registro verificado para reavaliar esse fato no modo Local. "
                                    "Não vou confirmar a resposta anterior sem evidências.")
                    context_free = True
            user_preferences_context = build_user_preferences_context(
                db, question_analysis
            )
            response_line_limit = active_response_line_limit(db)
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
            # Saudações não precisam de fatos, propostas ou trechos anteriores.
            # A persistência da memória e do histórico continua normal.
            memory_context = (
                "" if context_free or archived_artifact_context else build_memory_context(
                    db, conversation_id, window.delta, content, incremental=bool(window.checkpoint),
                    relevant_only=(
                        not question_analysis.requires_conversation_context
                        and question_analysis.intent in {
                            "general_question", "technical_advice", "programming_help", "reasoning_problem"
                        }
                    ),
                )
            )
            without_personal_context = not (
                memory_context or user_preferences_context or preference_storage_context
                or referenced_message_context or literal_message_reply is not None
            )
            standalone_explanation = (
                question_analysis.standalone_explanation and without_personal_context
            )
            analysis_context = (
                "\n".join(question_analysis.guidance) if standalone_explanation or context_free
                else build_question_analysis_context(question_analysis)
            )
            # The fallback is offered only against the last verified rendered
            # drawing and never during literal retrieval or external research.
            semantic_artifact = (
                (active_drawing(history) or active_display_artifact(history))
                if provider == "local" and not context_free
                and literal_message_reply is None and learning_capability_reply is None
                and not referenced_message_context and not question_analysis.requires_web_search
                and not question_analysis.requires_current_information and not standalone_explanation
                else None
            )
            if semantic_artifact is not None:
                analysis_context += "\n" + (display_edit_guidance(semantic_artifact)
                    if isinstance(semantic_artifact, DisplayArtifact) else drawing_edit_guidance(semantic_artifact))
            applicable_feedback_lessons = (
                get_applicable_feedback_lessons(
                    db, content, standalone_explanation=standalone_explanation
                )
                if feedback_learning_enabled and provider == "local"
                    and not context_free
                    and literal_message_reply is None
                    and learning_capability_reply is None
                else []
            )
            if applicable_feedback_lessons:
                feedback_delivery = FeedbackDelivery({
                    row["lesson_key"]: row["instruction"] for row in applicable_feedback_lessons
                })
            feedback_context = (
                build_feedback_context(
                    db, content, applicable_feedback_lessons,
                    standalone_explanation=standalone_explanation, include_metrics=False,
                )
                if feedback_learning_enabled and provider == "local"
                    and not context_free
                    and literal_message_reply is None
                    and learning_capability_reply is None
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

        phase_durations["analysis_memory_ms"] = round((time.perf_counter() - phase_started) * 1000, 2)
        phase_started = time.perf_counter()
        python_review_context = ""
        if provider == "local" and literal_message_reply is None and learning_capability_reply is None:
            python_review_context = build_python_review_context(content)
            if python_review_context:
                # Put evidence before optional memory records so prompt fitting retains it.
                memory_context = "\n\n".join(
                    part for part in (python_review_context, memory_context) if part
                )
        phase_durations["python_review_ms"] = round((time.perf_counter() - phase_started) * 1000, 2)
        phase_started = time.perf_counter()

        if (batch_window is not None and not python_review_context
                and learning_capability_reply is None):
            proposal = None
            if (batch_window.semantic_slots and generation_lease is not None
                    and generation_budget.remaining >= 2):
                try:
                    conversation_activity.set_state(conversation_id, "analysis")
                    with local_generation_gate.acquire(generation_lease), use_generation_budget(generation_budget):
                        system_prompt, statement = knowledge_batch.proposal_prompt(batch_window)
                        proposal = propose_public_claim(system_prompt, statement, batch=True)
                except (LocalModelError, ValueError, TypeError, OSError) as exc:
                    logger.info("Interpretação em lote indisponível (%s)", type(exc).__name__)
            candidates = knowledge_batch.candidates_from_proposal(
                batch_window, proposal, private=_private_text)
            if (not batch_window.semantic_slots and generation_lease is not None
                    and generation_budget.remaining >= 2
                    and knowledge_universal.eligible(content, private=_private_text)):
                typed_interpretation = knowledge_open_batch.from_candidates(candidates)
            if any(candidates) and not typed_interpretation:
                with connect() as db:
                    batch_result = knowledge_batch.prepare(
                        db, conversation_id, candidates,
                        allow_web=operation_mode == "hybrid" and not question_analysis.external_search_prohibited,
                        private=_private_text)
                if any(item.status == "pending" for item in batch_result.items):
                    conversation_activity.set_state(conversation_id, "web_search")
                    knowledge_batch.research(batch_result, execute_research, private=_private_text)
                direct_reply = batch_result.render()
                if batch_result.all_local:
                    learned_answer = direct_reply
            phase_durations["batch_intake_ms"] = round((time.perf_counter() - phase_started) * 1000, 2)
            phase_started = time.perf_counter()

        # Only the selective semantic fallback calls Qwen here. All database
        # work happens after releasing the inference context; the same request
        # lease and completion budget remain in force for any normal reply.
        if (semantic_window is not None and not python_review_context
                and generation_lease is not None and generation_budget.remaining >= 2
                and learning_capability_reply is None):
            try:
                conversation_activity.set_state(conversation_id, "analysis")
                with local_generation_gate.acquire(generation_lease), use_generation_budget(generation_budget):
                    proposal = propose_public_claim(
                        knowledge_intake.semantic_prompt(semantic_window), semantic_window.text)
                intake = knowledge_intake.candidate_from_proposal(
                    semantic_window, proposal, private=_private_text)
                if intake:
                    with connect() as db:
                        intake_private = knowledge_intake.concerns_private_project(db, conversation_id, intake)
                        if not intake_private:
                            learning_query = intake.query
                            general_question = intake.question
                            intake_fact = knowledge_intake.lookup(db, intake, private=_private_text)
                            if (intake_fact and (intake.agrees(intake_fact.value) or operation_mode != "hybrid"
                                                 or question_analysis.external_search_prohibited)):
                                learned_answer = knowledge_intake.local_reply(intake, intake_fact)
                            if general_question and not learned_answer:
                                general_contested = knowledge_general.is_contested(db, general_question)
                        else:
                            intake = None
            except (LocalModelError, sqlite3.Error, ValueError, TypeError, OSError) as exc:
                # On failure, the candidate is unusable. Do not send it to a
                # search provider and leave the normal response path available.
                intake_private = bool(intake)
                intake = None
                general_question = None
                intake_fact = None
                learned_answer = None
                learning_query = content
                logger.info("Interpretação semântica SINAPSE indisponível (%s)", type(exc).__name__)
            phase_durations["semantic_intake_ms"] = round((time.perf_counter() - phase_started) * 1000, 2)
            phase_started = time.perf_counter()

        local_check = None
        # An implicit search is not a reason to bypass a verified local
        # specialist. A reference packet alone cannot certify a factual reply.
        if (sinapse_enabled and provider == "local" and not fact_recheck
                and not source_retry_query and not requested_page and not place_summary_plan
                and not context_free and not private_turn and not referenced_message_context
                and not python_review_context and not learned_answer and not learned_context
                and intake is None and batch_result is None and general_question is None
                and not archived_artifact_context and literal_message_reply is None
                and question_analysis.requires_web_search
                and not question_analysis.explicit_search_requested
                and not question_analysis.requires_current_information
                and not question_analysis.requires_conversation_context
                and question_analysis.intent in {"general_question", "programming_help",
                                                  "technical_advice", "reasoning_problem"}):
            started = time.perf_counter()
            local_check = sinapse.consult(
                content, replace(question_analysis, requires_web_search=False), history=history)
            phase_durations["sinapse_ms"] = round((time.perf_counter() - started) * 1000, 3)
            if local_check.verified_answer:
                learned_answer = local_check.verified_answer
        # Both the initial and already-researched paths use these same
        # bounded Qwen operations, with no model call while SQLite is open.
        def open_proposal(prompt, statement):
            conversation_activity.set_state(conversation_id, "analysis")
            try:
                with local_generation_gate.acquire(generation_lease), use_generation_budget(generation_budget):
                    return propose_universal(prompt, statement)
            except (LocalModelError, ValueError, TypeError, OSError) as exc:
                logger.info("Proposta de aprendizado indisponível (%s)", type(exc).__name__)
                return None

        def open_search(query, **options):
            conversation_activity.set_state(conversation_id, "web_search")
            return execute_research(query, **options)

        coordinator = LearningCoordinator(connect, open_proposal, open_search, _private_text, conversation_id)
        # Open-relation path for public questions and spontaneous claims not
        # handled by existing verifiers. All decisions share the request budget.
        universal_input = page_statement or unresolved_correction_clause or (universal_target[0] if universal_target else
                                               question_analysis.public_place_query or learning_query)
        followup_context = None
        if not universal_target and not registered_retry and not requested_page and not question_analysis.public_place_query:
            followup_context = public_followup_context(
                universal_input, history, eligible=lambda t: knowledge_universal.eligible(t, private=_private_text))
        universal_curated = None
        if (sinapse_enabled and provider == "local" and not universal_target and not fact_recheck
                and not context_free and not learned_answer and not intake and not general_question
                and not private_turn and literal_message_reply is None and not referenced_message_context
                and question_analysis.topic == "general" and not question_analysis.requires_conversation_context
                and not batch_result and not python_review_context and not question_analysis.explicit_search_requested
                and (operation_mode == "hybrid" or universal_available)):
            universal_curated = local_check if local_check is not None else sinapse.consult(
                content, replace(question_analysis, requires_web_search=False), history=history)
        if (sinapse_enabled and provider == "local" and generation_lease is not None
                and generation_budget.remaining >= (2 if typed_interpretation or universal_prior or universal_previous_plan else 3)
                and not private_turn and not intake_private
                and (typed_interpretation or operation_mode == "hybrid" or universal_available or universal_target or universal_prior)
                and not (not registered_retry and not typed_interpretation and not universal_target
                         and not universal_prior and universal_curated and (universal_curated.verified_answer or universal_curated.context)
                         and not knowledge_universal.explicit_multi_hint(universal_input))
                and not learned_answer and not learned_context
                and (universal_previous_plan or universal_prior or (not intake and
                     (not general_question or general_question.relation == "public_type")))
                and not batch_result
                and not python_review_context and not requested_page and not place_summary_plan
                and (universal_target or not knowledge_municipal.target_for(content))
                and (registered_retry or not (question_analysis.public_place_query or "").startswith("Praias da cidade de "))
                and not archived_artifact_context and not referenced_message_context
                and literal_message_reply is None and learning_capability_reply is None
                and direct_reply is None and not question_analysis.requires_current_information
                and (registered_retry or typed_interpretation or universal_target or universal_prior or (not context_free
                     and (not question_analysis.requires_conversation_context or followup_context)
                     and question_analysis.topic in {"general", "technical_advice", "programming"}
                     and (question_analysis.intent in {"general_question", "continuity_follow_up"}
                          or (question_analysis.intent in {"programming_help", "technical_advice"}
                              and (knowledge_universal.multiple_hint(universal_input)
                                   or re.match(r"^(?:quem|quando|em que ano)\b", normalize_place_text(universal_input)))))))
                and not knowledge_learning.foundation_subject(universal_input, allow_search=True)
                and knowledge_universal.eligible(universal_input, private=_private_text)):
            try:
                universal_attempted = True
                cycle = coordinator.run(
                    universal_input, allow_web=operation_mode == "hybrid" and not question_analysis.external_search_prohibited,
                    pinned=universal_previous_plan or (universal_legacy_plan if universal_prior else None),
                    interpretation=typed_interpretation, page=registered_retry,
                    recheck=bool(fact_recheck or correction_review._MARKER.match(normalize_place_text(content))),
                    explicit=question_analysis.explicit_search_requested,
                    correction_of=universal_target[1] if universal_target else None,
                    context=followup_context)
                if cycle and cycle.private:
                    intake_private, cycle = True, None
                resolved = cycle.reply() if cycle else None
                if resolved is not None:
                    direct_reply = resolved
                    research_metadata = cycle.metadata
                    research_audit_reply = None
                    if cycle.work.all_local:
                        universal_local = True
                        learned_answer = direct_reply
                else:
                    cycle = None
            except (LocalModelError, sqlite3.Error, ValueError, TypeError, OSError) as exc:
                logger.info("Aprendizado aberto indisponível (%s)", type(exc).__name__)
        if (sinapse_enabled and provider == "local" and direct_reply is None
                and not fact_recheck and not requested_page and not registered_retry
                and (universal_target or correction_review.bare_contestation(content) or followup_context)):
            if research_audit_reply is None and not learned_answer:
                direct_reply = ("Não consegui identificar ou verificar com segurança o conhecimento. "
                                "Qual assunto ou informação você quer que eu confira?")
        if direct_reply and universal_target and research_metadata is None:
            research_metadata = {"status": "unverified", "sources": [], "correction_of": universal_target[1]}
        if urls and (source_correction or url_only) and not requested_page and not registered_retry and not direct_reply:
            direct_reply = "Não consegui verificar os endereços indicados. Informe o assunto e uma página pública correspondente."
        if registered_retry and not direct_reply:
            direct_reply = "Não consegui verificar a página indicada. Nenhuma correção foi confirmada."
        research_action = choose_research(
            provider=provider, operation_mode=operation_mode, analysis=question_analysis,
            literal_reply=literal_message_reply is not None or bool(archived_artifact_context) or direct_reply is not None
            or learned_answer is not None or bool(learned_context),
        )
        if requested_page and provider == "local" and operation_mode != "hybrid":
            research_action = ResearchAction.LOCAL_ONLY
        if intake_private:
            research_action = ResearchAction.NONE
            if question_analysis.explicit_search_requested:
                research_metadata = {"status": "privacy_blocked", "provider": None,
                                     "sources": [], "notice_in_response": True}
                direct_reply = _build_research_failure_reply(research_metadata)
        if (research_action == ResearchAction.NONE and (intake or general_question)
                and (intake or knowledge_general.is_precise_relation(general_question) or general_contested)
                and not learned_answer and not learned_context
                and not question_analysis.external_search_prohibited
                and not private_turn and operation_mode == "hybrid"
                and literal_message_reply is None and direct_reply is None
                and not source_retry_query and not requested_page):
            research_action = ResearchAction.WEB
        if (fact_recheck and operation_mode == "hybrid" and not private_turn
                and not question_analysis.external_search_prohibited
                and direct_reply is None and literal_message_reply is None):
            research_action = ResearchAction.WEB
        if private_turn and research_action in {ResearchAction.WEB, ResearchAction.YOUTUBE}:
            research_metadata = {"status": "privacy_blocked", "provider": None,
                                 "sources": [], "notice_in_response": True}
            direct_reply = _build_research_failure_reply(research_metadata)
        elif research_action == ResearchAction.LOCAL_ONLY:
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
        elif research_action == ResearchAction.YOUTUBE:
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
        elif research_action == ResearchAction.WEB:
            conversation_activity.set_state(conversation_id, "web_search")
            try:
                if place_summary_plan:
                    research_context, research_metadata = _execute_place_summary(place_summary_plan)
                elif requested_page:
                    research_context, research_metadata = execute_research(
                        source_retry_query, topic="general", requested_page=requested_page,
                        fresh=True,
                    )
                else:
                    research_context, research_metadata = execute_research(
                        learning_query if intake else
                        source_retry_query or question_analysis.public_place_query or content,
                        topic="general" if intake or fact_recheck else question_analysis.topic,
                        **({"fresh": True} if fact_recheck else {}),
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
            # A request to compare an official page with independent coverage
            # may still receive a clearly labelled partial answer. Keep explicit
            # page requests and official-only requests strict. No second lookup.
            partial_primary = (
                isinstance(research_metadata, dict)
                and research_metadata.get("status") == "primary_source_missing"
                and provider == "local"
                and question_analysis.topic == "general"
                and not requested_page and not place_summary_plan
                and _FOUNDATION_LOOKUP.search(normalize_place_text(content))
                and re.search(r"\bcompar(?:e|ar|ando|acao)\b", normalize_place_text(content))
                and not re.search(r"\b(?:somente|apenas|exclusivamente|unicamente)\b",
                                  normalize_place_text(content))
                and re.search(r"\b(?:independente|independentes)\b", normalize_place_text(content))
                and isinstance(sources, list) and 1 <= len(sources) <= 2
                and all(isinstance(source, dict)
                        and source.get("source_role") in {"wikipedia_reference", "trusted_independent"}
                        and source.get("citation_id") in (research_metadata.get("model_source_ids") or [])
                        and source.get("shown_to_model") is not False
                        and str(source.get("snippet") or "").strip() for source in sources)
                and "PESQUISA EXTERNA VERIFICÁVEL" in research_context
            )
            if partial_primary:
                research_metadata["original_status"] = "primary_source_missing"
                research_metadata["partial_primary"] = True
                research_metadata["status"] = "ok"
                research_metadata["minimum_source_total"] = len(sources)
                if len(sources) == 1:
                    research_metadata["single_source"] = True
                # Keep instruction in the protected header, before source records.
                header, rest = research_context.split("\n", 1) if "\n" in research_context else (research_context, "")
                research_context = (header + "\nA página oficial solicitada não foi localizada. "
                    "Apresente somente uma síntese parcial dos fatos dos trechos independentes, "
                    "com citações; distinga a abertura do primeiro restaurante da fundação jurídica. "
                    "Não alegue comparação com uma página oficial.\n" + rest)
            # Existing single-source path: do not promote a missing required
            # primary source here; only the explicit partial-comparison path above can.
            if (
                isinstance(research_metadata, dict)
                and research_metadata.get("status") == "insufficient_sources"
                and isinstance(sources, list) and len(sources) == 1
                and isinstance(sources[0], dict)
                and sources[0].get("citation_id") in (research_metadata.get("model_source_ids") or [])
                and str(sources[0].get("snippet") or "").strip()
                and sources[0].get("shown_to_model") is not False
                and not (research_metadata.get("primary_source_required")
                         and not research_metadata.get("primary_source_found"))
                and "PESQUISA EXTERNA VERIFICÁVEL" in research_context
            ):
                research_metadata["status"] = "ok"
                research_metadata["single_source"] = True
                research_metadata["minimum_source_total"] = 1
            research_succeeded = (
                isinstance(research_metadata, dict)
                and research_metadata.get("status") == "ok"
                and isinstance(sources, list)
                and bool(sources)
                and bool(research_context)
            )
            if (research_succeeded and general_question and (not source_retry_query or fact_recheck)
                    and not requested_page and not place_summary_plan
                    and not question_analysis.external_search_prohibited
                    and not private_turn and operation_mode == "hybrid"):
                general_items = knowledge_general.observations(
                    general_question, research_metadata, private=_private_text)
                confirmed_general = knowledge_general.confirmed_claim(
                    general_question, general_items, research_metadata)
                if confirmed_general and general_question.relation == "public_type":
                    research_context += (
                        "\nClassificação pública corroborada (não é uma definição completa): "
                        + confirmed_general
                    )
            if (research_succeeded and sinapse_enabled and provider == "local"
                    and operation_mode == "hybrid" and not private_turn
                    and not question_analysis.external_search_prohibited and not place_summary_plan):
                municipal_fact = knowledge_municipal.observation(
                    source_retry_query or content, research_metadata,
                    requested_page=requested_page, private=_private_text)
                if municipal_fact:
                    research_metadata["municipal_official_fact"] = True
            # Existing deterministic evidence adapters may certify exact statements
            # cheaply. If they abstain, interpret and verify the same packet using
            # open relations, never issue a second search for the same question.
            if (research_succeeded and sinapse_enabled and provider == "local"
                    and operation_mode == "hybrid" and not private_turn and not intake_private
                    and not question_analysis.external_search_prohibited
                    and not question_analysis.requires_current_information
                    and not question_analysis.requires_conversation_context
                    and not place_summary_plan and not municipal_fact and not confirmed_general
                    and not universal_attempted and generation_lease is not None
                    and generation_budget.remaining >= (2 if universal_legacy_plan else 3)
                    and (general_question or fact_recheck or public_profile_request(source_retry_query or content)
                         or public_place_subject(normalize_place_text(source_retry_query or question_analysis.public_place_query or content)))
                    and not knowledge_learning.foundation_subject(learning_query, allow_search=True)):
                try:
                    target_text = source_retry_query or question_analysis.public_place_query or learning_query
                    beach_target = (public_place_subject(normalize_place_text(target_text))
                                    if target_text.startswith("Praias da cidade de ") else None)
                    pinned_plan = universal_legacy_plan
                    if beach_target:
                        pinned_plan = knowledge_universal.Plan(beach_target[0].title(), "praia",
                                                              "geografia", "cidades", "question")
                    extra = coordinator.run(target_text, allow_web=True, pinned=pinned_plan,
                                            supplied=research_metadata, recheck=bool(fact_recheck))
                    if extra and extra.verified:
                        cycle = extra
                        direct_reply = cycle.reply()
                        research_metadata = cycle.metadata
                except (LocalModelError, sqlite3.Error, ValueError, TypeError, OSError) as exc:
                    logger.info("Verificação aberta complementar indisponível (%s)", type(exc).__name__)
            if research_succeeded and intake:
                intake_answer = knowledge_intake.research_reply(
                    intake, confirmed_general, general_items, research_metadata)
            if research_succeeded and public_profile_request(source_retry_query or content):
                research_metadata["factual_profile"] = True
            if research_succeeded and (place_summary_plan or public_place_subject(
                normalize_place_text(source_retry_query or question_analysis.public_place_query or content)
            )):
                research_metadata["factual_place"] = True
                target = public_place_subject(normalize_place_text(source_retry_query or question_analysis.public_place_query or content))
                if target:
                    research_metadata["place_target"] = list(target)

            if question_analysis.topic == "music_lookup":
                music = music_request(content)
                if music:
                    music_research_reply = music_reply(music, research_metadata)
                if isinstance(research_metadata, dict):
                    research_metadata["notice_in_response"] = True
            elif question_analysis.topic == "youtube_video":
                youtube_research_reply = _video_reply(research_metadata)
                if not youtube_research_reply:
                    if research_metadata and research_metadata.get("status") == "no_results":
                        youtube_research_reply = "Não encontrei um vídeo que corresponda ao pedido. Tem outro trecho ou o nome do artista?"
                    else:
                        youtube_research_reply = _build_research_failure_reply(research_metadata)
                    if isinstance(research_metadata, dict):
                        research_metadata["notice_in_response"] = True
            elif research_succeeded:
                memory_context = "\n\n".join(
                    part for part in (memory_context, research_context) if part
                )
            else:
                research_failure_reply = _build_research_failure_reply(
                    research_metadata
                )
                if isinstance(research_metadata, dict):
                    research_metadata["notice_in_response"] = True

        phase_durations["external_research_ms"] = round((time.perf_counter() - phase_started) * 1000, 2)
        phase_started = time.perf_counter()

        selected_history = [] if archived_artifact_context else select_relevant_history(
            history, question_analysis, current_question=content
        )
        model_user_content = source_retry_query or content
        if fact_recheck or (research_succeeded and (source_retry_query or public_profile_request(content))):
            selected_history = []
        if question_analysis.public_place_query and research_succeeded and (not source_retry_query or source_retry_query.startswith("Praias da cidade de ")):
            # Resolve "lá" once for retrieval and generation. Past assistant
            # guesses must not compete with the current external evidence.
            selected_history = []
            model_user_content = question_analysis.public_place_query
            if model_user_content.startswith("Praias da cidade de "):
                if direct_reply is None:
                    direct_reply = beach_reply(content, research_metadata)
            else:
                model_user_content += (". Responda em até duas frases curtas, citando as fontes. "
                                       "Evite listas de atrações e detalhes não solicitados.")
        if place_summary_plan and research_succeeded:
            # The exact subjects come from the user's turns, not the model's history.
            selected_history = []
            available = [group["label"] for group in research_metadata["place_groups"] if group["source_ids"]]
            model_user_content = ("Resuma apenas " + " e ".join(available)
                                  + ". Use um subtítulo por cidade e até três frases curtas por cidade. "
                                  "Cite cada fato. Não acrescente uma lista de fontes.")
        if (response_line_limit and question_analysis.topic == "general"
                and not place_summary_plan and not re.search(
                    r"\b(?:detalhes|detalhad[oa]|detalhe|mais informacoes|passo a passo|"
                    r"compare|comparacao|tabela|lista|liste|expanda|aprofunde|\d+ linhas)\b",
                    normalize_place_text(content))):
            model_user_content += (f"\nPreferência de formato: no máximo {response_line_limit} linhas breves; "
                                   "não acrescente listas, sugestões ou perguntas finais desnecessárias.")
        if provider == "local" and literal_message_reply is None:
            # Qwen3 follows the latest /think or /no_think switch in the user prompt.
            # This marker exists only in the transient model request, never in SQLite.
            mode_marker = (
                "/think"
                if question_analysis.reasoning_mode == "thinking"
                else "/no_think"
            )
            model_user_content = f"{model_user_content.rstrip()}\n{mode_marker}"
        model_history = selected_history + [
            {"role": "user", "content": model_user_content}
        ]

        documented_migration = (
            build_documented_migration(content)
            if provider == "local"
                and literal_message_reply is None
                and learning_capability_reply is None
                and research_metadata is None
                and not referenced_message_context
            else None
        )
        consultation = sinapse.Consultation(verified_answer=learned_answer)
        research_complement = research_succeeded and is_research_complement_candidate(question_analysis)
        if learned_answer is None and intake is None and batch_result is None and should_consult_sinapse(
                enabled=sinapse_enabled, provider=provider, context_free=context_free,
                literal_reply=literal_message_reply is not None,
                learning_reply=learning_capability_reply is not None,
                research_attempted=research_metadata is not None and not research_complement,
                referenced_context=bool(referenced_message_context),
                python_review=bool(python_review_context),
                documented_migration=documented_migration is not None):
            started = time.perf_counter()
            if research_complement:
                consultation = sinapse.Consultation(
                    context=sinapse.research_context_for(content, question_analysis)
                )
            else:
                consultation = sinapse.consult(content, question_analysis, history=history)
            phase_durations["sinapse_ms"] = round((time.perf_counter() - started) * 1000, 3)
        if learned_context:
            consultation = sinapse.Consultation(
                context="\n\n".join(part for part in (
                    consultation.context,
                    "Classificação pública verificada na SINAPSE (não é uma definição completa): "
                    + learned_context,
                ) if part),
                verified_answer=consultation.verified_answer,
            )
        # Uma preferência de apresentação não deve trocar um cálculo já
        # confirmado por uma nova geração. Só aceitamos perguntas completas.
        use_verified_answer = (
            not context_free and research_metadata is None and consultation.verified_answer is not None
        )
        if literal_message_reply is not None:
            answer = literal_message_reply
        elif direct_reply is not None:
            answer = direct_reply
        elif research_audit_reply is not None:
            answer = research_audit_reply
        elif learning_capability_reply is not None:
            answer = learning_capability_reply
        elif music_research_reply is not None:
            answer = music_research_reply
        elif youtube_research_reply is not None:
            answer = youtube_research_reply
        elif intake and use_verified_answer:
            answer = consultation.verified_answer
        elif intake:
            if intake_answer:
                answer = intake_answer
            elif intake_fact:
                answer = ("Não consegui revalidar essa afirmação agora. "
                          + knowledge_intake.local_reply(intake, intake_fact))
            elif research_failure_reply is not None:
                answer = research_failure_reply + "\n\nA afirmação ainda não foi corroborada."
            elif general_contested:
                answer = "Esse conhecimento possui informações divergentes; não consegui confirmá-lo."
            else:
                answer = ("Ainda não consegui corroborar essa informação com fontes suficientes. "
                          "Não vou tratá-la como um fato confirmado.")
        elif research_failure_reply is not None:
            if question_analysis.requires_factual_evidence:
                status = (research_metadata or {}).get("status")
                reason = {
                    "local_only": "O modo Local não consulta fontes externas.",
                    "privacy_blocked": "A pesquisa foi bloqueada para proteger seus dados pessoais.",
                    "disabled": "A pesquisa externa está desativada.",
                    "not_configured": "A pesquisa externa não está configurada.",
                    "quota_exhausted": "O limite de pesquisa foi atingido.",
                    "rate_limited": "A pesquisa está temporariamente limitada.",
                }.get(status, "Não encontrei fontes suficientes para confirmar essas informações.")
                answer = reason + " Não vou apresentar informações sem confirmação como fatos."
            else:
                answer = research_failure_reply
        elif documented_migration is not None:
            conversation_activity.set_state(conversation_id, "analysis")
            answer = documented_migration
        elif use_verified_answer:
            answer = consultation.verified_answer
        elif municipal_fact:
            answer = (knowledge_municipal.render(municipal_fact) + f" [[SRC:{municipal_fact.citation}]]")
        elif confirmed_general and (general_question.relation != "public_type" or fact_recheck):
            answer = confirmed_general
        elif fact_recheck and fact_recheck.foundation:
            fact = knowledge_learning.confirmed_foundation(learning_query, research_metadata)
            answer = (fact.reply if fact else
                      "Não consegui confirmar novamente o ano de fundação com evidências suficientes.")
        elif fact_recheck and general_question and not confirmed_general:
            answer = "Não consegui confirmar novamente esse conhecimento com evidências independentes suficientes."
        elif general_contested and not confirmed_general:
            answer = ("Esse conhecimento possui informações divergentes. "
                      "Ainda não consegui confirmá-lo com segurança.")
        elif (knowledge_general.is_precise_relation(general_question)
                and not confirmed_general and not learned_answer):
            answer = ("Não encontrei evidências independentes suficientes para confirmar essa informação. "
                      "Prefiro não apresentar uma suposição como fato.")
        elif question_analysis.requires_factual_evidence and not research_succeeded and not learned_context:
            answer = ("Não consegui confirmar essas informações com fontes verificáveis "
                      "sem pesquisa externa. Prefiro não apresentar uma informação incerta como fato.")
        elif provider == "local":
            local_model_used = True
            if generation_lease is None:
                raise RuntimeError("Solicitação local sem bloqueio exclusivo.")
            model_source_ids = (
                research_metadata.get("model_source_ids")
                if isinstance(research_metadata, dict)
                else None
            )
            conversation_activity.set_state(conversation_id, "analysis")
            generation_options = (
                {"research_metadata": research_metadata}
                if isinstance(research_metadata, dict) and model_source_ids
                else {}
            )
            if consultation.context:
                generation_options["local_evidence"] = consultation.context
                # A classificação é conservadora: não priorizar SINAPSE sobre
                # a história quando houver referência a turnos anteriores.
                if (research_metadata is None
                        and not question_analysis.requires_conversation_context
                        and question_analysis.intent in {
                            "general_question", "programming_help", "technical_advice",
                            "reasoning_problem",
                        }):
                    generation_options["prefer_local_evidence"] = True
                    # Opt in only for an independent, two-reference packet
                    # with no applicable personal/archival/artifact context.
                    # Keep the selected analysis and feedback intact; the
                    # provider retains runtime facts and its core directions.
                    if (without_personal_context and not selected_history
                            and not archived_artifact_context and semantic_artifact is None
                            and not python_review_context
                            and not question_analysis.requires_current_information
                            and not question_analysis.requires_web_search
                            and not question_analysis.requires_factual_evidence
                            and question_analysis.reasoning_mode == "fast"
                            and has_multiple_local_references(consultation.context)):
                        generation_options["compact_local_context"] = True
            if standalone_explanation and research_metadata is None and not python_review_context:
                generation_options["standalone_explanation"] = True
            if feedback_delivery is not None:
                generation_options["feedback_delivery"] = feedback_delivery
            with local_generation_gate.acquire(generation_lease), use_generation_budget(generation_budget):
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
            if research_succeeded:
                answer = re.sub(r"(?im)^[ \t]*(?:\*\*)?(?:🔗[ \t]*)?fontes?(?:[ \t]+(?:adicional|oficial))?:"
                                r"(?:\*\*)?[ \t]*[^\n]*$", "", answer).rstrip()
                answer = re.sub(
                    r"(?im)^[ \t]*(?:\*\*)?fontes?:(?:\*\*)?[ \t]*"
                    r"(?:\[\[SRC:S\d{2}\]\]|\[\d+\]|[ ,;])+$", "", answer
                ).rstrip()
            answer = _normalize_research_citations(answer, research_metadata)
            answer = _strip_redundant_web_sources(answer, research_metadata)
            foundation_lookup = bool(
                _FOUNDATION_LOOKUP.search(normalize_place_text(content))
                and question_analysis.topic == "general"
            )
            provenance_conflict = research_succeeded and _research_provenance_conflict(answer, research_metadata)
            if (local_model_used and (question_analysis.requires_factual_evidence
                    or research_metadata.get("single_source") or foundation_lookup or provenance_conflict)
                    and research_succeeded and not _factual_answer_has_evidence(
                        answer, research_metadata, foundation_lookup=foundation_lookup)):
                research_metadata["factual_evidence_status"] = "withheld"
                answer = ("Encontrei fontes sobre o assunto, mas não consegui vincular uma resposta "
                          "confiável às evidências disponíveis. Consulte as fontes abaixo; "
                          "não vou apresentar detalhes sem confirmação.")
                if foundation_lookup:
                    excerpt_reply = _foundation_excerpt_reply(content, research_metadata)
                    date_reply = (None if excerpt_reply or not provenance_conflict else
                                      _foundation_date_reply(content, research_metadata))
                    if excerpt_reply or date_reply:
                        answer = excerpt_reply or date_reply
                        evidence_status = "excerpt_only" if excerpt_reply else "date_only"
                        research_metadata["factual_evidence_status"] = evidence_status
                        research_metadata["generated_citation_integrity"] = research_metadata.get("citation_integrity")
                        research_metadata["citation_integrity"] = {
                            "status": evidence_status,
                            "valid_references": len(re.findall(r"\[\d+\]$", answer, re.MULTILINE)),
                            "removed_references": 0,
                        }
                        research_metadata["citation_notice"] = (
                            "A síntese gerada foi descartada; o conteúdo apresentado foi vinculado diretamente às fontes.")
            if (research_succeeded and research_metadata.get("factual_evidence_status") == "withheld"
                    and research_metadata.get("factual_place")):
                excerpt = _place_excerpt_reply(research_metadata)
                if excerpt:
                    answer = excerpt
                    research_metadata["factual_evidence_status"] = "excerpt_only"
                    research_metadata["citation_integrity"] = {
                        "status": "excerpt_only", "valid_references": len(re.findall(r"\[\d+\]", excerpt)),
                        "removed_references": 0,
                    }
                    research_metadata["citation_notice"] = (
                        "A síntese gerada foi descartada; são apresentados apenas trechos das fontes."
                    )
            if (research_succeeded and research_metadata.get("single_source")
                    and research_metadata.get("factual_evidence_status") != "withheld"):
                answer = answer.rstrip() + "\n\n*Informação baseada em uma única fonte; sem confirmação independente.*"
            if research_succeeded and research_metadata.get("partial_primary"):
                answer = answer.rstrip() + ("\n\n*Pesquisa parcial: a página oficial solicitada não foi localizada; "
                                            "não foi possível fazer a comparação com ela.*")
                # Keep the original failure status in persistence/audits. The
                # temporary ok status was only for the existing citation pipeline.
                research_metadata["status"] = "primary_source_missing"
                research_metadata["notice_in_response"] = True
            if (source_retry_query and research_succeeded
                    and research_metadata.get("factual_evidence_status") != "withheld"):
                answer = ("Após verificar novamente:\n\n" if fact_recheck or public_profile_request(source_retry_query)
                          else "Em uma nova pesquisa sobre o município:\n\n") + answer
            if research_succeeded and research_metadata.get("place_groups"):
                for group in research_metadata["place_groups"]:
                    count = len(group["source_ids"])
                    if count == 0:
                        answer += "\n\nNão encontrei fontes verificáveis para " + group["label"] + "."
                    elif count == 1:
                        answer += "\n\n*" + group["label"] + ": uma única fonte, sem confirmação independente.*"


        phase_durations["generation_and_answer_ms"] = round((time.perf_counter() - phase_started) * 1000, 2)
        phase_started = time.perf_counter()
        if local_model_used:
            if semantic_artifact is not None:
                answer = (apply_display_edit(answer, semantic_artifact)
                          if isinstance(semantic_artifact, DisplayArtifact)
                          else apply_semantic_drawing_edit(answer, semantic_artifact))
            # Only generated local answers, never literal SQLite retrieval.
            report = validate_python_answer(answer, content)
            repaired = False
            if research_metadata is None and not referenced_message_context and not python_review_context:
                original = answer
                answer, report = complete_example_imports(answer, content, report)
                repaired = answer != original
            action = choose_python_validation_action(
                blocks=report.blocks,
                has_issues=bool(report.issues),
                repairable=may_repair_python(content, report),
                must_withhold=must_withhold_python_solution(content, report),
                retry_available=bool(
                    generation_budget.remaining and generation_lease is not None
                    and research_metadata is None and not referenced_message_context
                ),
            )
            if action == ValidationAction.RETRY:
                # The request still owns the exclusive generation reservation.
                # Never run the source; ask the model once for a static correction.
                repair_instruction = (
                    "Revise sua resposta anterior sem mudar a intenção do usuário. "
                    "Preserve a explicação correta, a versão e as bibliotecas solicitadas. "
                    "Apresente uma solução Python completa sob o título Código corrigido. "
                    "Corrija os diagnósticos estáticos, não invente outros erros e não alegue execução. "
                    "Responda novamente à solicitação original, sem mencionar este prompt.\n"
                    f"Solicitação original:\n{content}\n"
                    f"Diagnósticos locais:\n{diagnostic_text(report)}\n/no_think"
                )
                try:
                    repair_delivery = (FeedbackDelivery(feedback_delivery.instructions)
                                       if feedback_delivery is not None else None)
                    repair_options = ({"feedback_delivery": repair_delivery}
                                      if repair_delivery is not None else {})
                    # A revisão é parte da mesma tarefa: não abandone as
                    # referências verificadas que sustentavam a primeira resposta.
                    if consultation.context:
                        repair_options["local_evidence"] = consultation.context
                    with local_generation_gate.acquire(generation_lease), use_generation_budget(generation_budget):
                        candidate = generate_local_reply(
                            model_history + [
                                {"role": "assistant", "content": answer},
                                {"role": "user", "content": repair_instruction},
                            ],
                            memory_context=memory_context,
                            **repair_options,
                        )
                    candidate_report = validate_python_answer(candidate, content)
                    if candidate_report.passed and (
                        candidate_report.blocks == 1
                        or candidate_report.context_blocks == tuple(range(1, candidate_report.blocks))
                    ):
                        answer, report, repaired = candidate, candidate_report, True
                        feedback_delivery = repair_delivery
                except Exception as exc:
                    logger.warning("Revisão estática não concluída: %s", type(exc).__name__)
                # Reclassify the accepted or original candidate. This stage
                # never launches another static revision.
                action = choose_python_validation_action(
                    blocks=report.blocks, has_issues=bool(report.issues),
                    repairable=False, must_withhold=must_withhold_python_solution(content, report),
                    retry_available=False,
                )
            if report.blocks:
                logger.info(
                    "Validação Python: blocos=%d diagnósticos=%d corrigido=%s",
                    report.blocks, len(report.issues), repaired,
                )
                # A requested working solution with concrete unresolved errors
                # must not be stored or delivered as if it worked.
                if action == ValidationAction.WITHHOLD:
                    answer = failed_python_solution(report)
                    feedback_delivery = None
                else:
                    answer = annotate_python_answer(answer, report, repaired=repaired)
            elif not referenced_message_context:
                # A copied footer is not evidence of a new validation.
                answer = strip_validation_footer(answer)
            if not answer.strip():
                raise LocalModelError(
                    "A resposta ficou vazia após as verificações. Nenhum texto "
                    "sem conteúdo foi salvo. Tente novamente."
                )
        phase_durations["python_validation_ms"] = round((time.perf_counter() - phase_started) * 1000, 2)
        phase_started = time.perf_counter()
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

            if batch_result is not None:
                knowledge_batch.persist(db, batch_result, private=_private_text)
                answer = batch_result.render()
                research_metadata = batch_result.audit_metadata()
                feedback_delivery = None
            # Optional learning is isolated by a savepoint. The verified data
            # comes from the research provider, never from the generated reply.
            if (sinapse_enabled and provider == "local" and operation_mode == "hybrid"
                    and research_succeeded and not private_turn and not question_analysis.external_search_prohibited
                    and not question_analysis.requires_conversation_context
                    and not question_analysis.requires_current_information
                    and (not source_retry_query or fact_recheck) and not requested_page and not place_summary_plan
                    and cycle is None and not universal_prior
                    and (knowledge_learning.foundation_subject(learning_query, allow_search=True)
                         or general_items)):
                db.execute("SAVEPOINT sinapse_learning")
                try:
                    historical = knowledge_learning.foundation_subject(learning_query, allow_search=True)
                    decision = (knowledge_learning.learn_from_research(
                                    db, learning_query, research_metadata, explicit_recheck=bool(fact_recheck))
                                if historical else knowledge_general.learn(
                                    db, general_question, general_items, explicit_recheck=bool(fact_recheck)))
                    research_metadata["learning_decision"] = decision
                    if decision == "contested":
                        answer = (("Encontrei informações divergentes sobre o ano de fundação. "
                                   "Vou deixar a data em aberto até conseguir confirmá-la.") if historical else
                                  "Encontrei informações divergentes nas fontes. "
                                  "Vou deixar esse conhecimento em aberto até conseguir confirmá-lo.")
                        research_metadata["factual_evidence_status"] = "contested"
                        research_metadata["generated_citation_integrity"] = research_metadata.get("citation_integrity")
                        research_metadata["citation_integrity"] = {
                            "status": "contested", "valid_references": 0, "removed_references": 0,
                        }
                        feedback_delivery = None
                except (sqlite3.Error, ValueError, TypeError) as exc:
                    db.execute("ROLLBACK TO sinapse_learning")
                    research_metadata["learning_decision"] = "storage_error"
                    logger.warning("Aprendizado SINAPSE indisponível (%s)", type(exc).__name__)
                finally:
                    db.execute("RELEASE sinapse_learning")
            if cycle is not None:
                replacement = cycle.commit(db)
                research_metadata = cycle.metadata
                if replacement is not None:
                    answer = _normalize_research_citations(replacement, research_metadata)
                    feedback_delivery = None
            stored_answer = _PRIVATE_TURN if private_turn or _private_text(answer) else answer
            if municipal_fact:
                db.execute("SAVEPOINT municipal_learning")
                try:
                    research_metadata["learning_decision"] = knowledge_municipal.persist(db, municipal_fact)
                except (sqlite3.Error, ValueError, TypeError) as exc:
                    db.execute("ROLLBACK TO municipal_learning")
                    research_metadata["learning_decision"] = "storage_error"
                    logger.warning("Aprendizado municipal indisponível (%s)", type(exc).__name__)
                finally:
                    db.execute("RELEASE municipal_learning")
            if fact_recheck:
                if research_metadata is None:
                    research_metadata = {"status": "local_review", "sources": []}
                research_metadata["correction_of"] = fact_recheck.original_message_id
                research_metadata.setdefault("learning_decision",
                                             "local_retrieved" if use_verified_answer else "not_supported")
            stored_metadata = json.dumps(research_metadata, ensure_ascii=False) if research_metadata else None
            if private_turn or _private_text(stored_metadata):
                stored_metadata = None
            assistant_message_id = insert_completed_reply(
                db, conversation_id, user_message_id, stored_answer,
                stored_metadata,
            )
            if assistant_message_id is None:
                raise HTTPException(status_code=409,
                                    detail="A solicitação não está mais pendente.")
            if local_model_used and feedback_delivery is not None:
                record_feedback_learning_application(
                    db,
                    assistant_message_id,
                    feedback_delivery.sent,
                )

            persist_memory_from_history(
                db,
                conversation_id,
                window.delta,
                user_message_id,
                stored_question,
                assistant_message_id,
                stored_answer,
                incremental=bool(window.checkpoint),
            )
            turn_index.advance(db, conversation_id, window, user_message_id, stored_question,
                               assistant_message_id)
            db.execute(
                "UPDATE conversations SET updated_at=datetime('now','localtime') "
                "WHERE id=?",
                (conversation_id,),
            )

        phase_durations["finalization_ms"] = round((time.perf_counter() - phase_started) * 1000, 2)
        research_provider = (
            str(research_metadata.get("provider") or "indisponível")
            if isinstance(research_metadata, dict)
            else "não_utilizada"
        )
        research_status = (
            str(research_metadata.get("status") or "indisponível")
            if isinstance(research_metadata, dict)
            else "não_utilizada"
        )
        research_cache_status = (
            str(research_metadata.get("cache_status") or "não_registrado")
            if isinstance(research_metadata, dict)
            else "não_utilizada"
        )
        research_source_count = (
            len(research_metadata.get("sources", []))
            if isinstance(research_metadata, dict)
            and isinstance(research_metadata.get("sources"), list)
            else 0
        )
        official_source_status = (
            "encontrada"
            if isinstance(research_metadata, dict)
            and research_metadata.get("official_source_found")
            else "não_encontrada"
            if isinstance(research_metadata, dict)
            and research_metadata.get("official_source_requested")
            else "não_solicitada"
        )
        requested_official_domains = (
            ",".join(research_metadata.get("requested_official_domains", [])[:4])
            if isinstance(research_metadata, dict)
            else "não_utilizada"
        )
        retrieved_research_domains = (
            ",".join(research_metadata.get("retrieved_domains", [])[:8])
            if isinstance(research_metadata, dict)
            else "não_utilizada"
        )
        sinapse_status = (
            "direta" if use_verified_answer or universal_local else
            "referencias" if consultation.context else
            "sem_resultado" if "sinapse_ms" in phase_durations else
            "nao_aplicavel" if sinapse_enabled else "desativado"
        )
        logger.info(
            "Pipeline da mensagem: total_ms=%.2f etapas_ms=%s provider=%s modo=%s sinapse=%s "
            "pesquisa_provider=%s pesquisa_status=%s pesquisa_cache=%s fontes=%d "
            "dominios_alvo=%s dominios_retornados=%s fonte_oficial=%s qwen_attempts=%d",
            (time.perf_counter() - pipeline_started) * 1000,
            phase_durations,
            provider,
            operation_mode,
            sinapse_status,
            research_provider,
            research_status,
            research_cache_status,
            research_source_count,
            requested_official_domains,
            retrieved_research_domains,
            official_source_status,
            generation_budget.used,
        )
        if isinstance(research_metadata, dict) and "learning_decision" in research_metadata:
            if cycle:
                logger.info("Aprendizado SINAPSE: mensagem_id=%s buscas=%d itens=%s",
                            assistant_message_id, cycle.work.searches,
                            [(item.slot, item.status, item.diagnostic or item.decision, item.eligible_sources)
                             for item in cycle.work.items])
            logger.info("Aprendizado SINAPSE: decisao=%s revisao_id=%s mensagem_id=%s",
                        research_metadata["learning_decision"],
                        fact_recheck.original_message_id if fact_recheck else "-",
                        assistant_message_id)

    except LocalModelError as exc:
        logger.info("Pipeline não concluído: qwen_attempts=%d", generation_budget.used)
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
            "sinapse" if use_verified_answer or universal_local else
            "application"
            if learning_capability_reply is not None or direct_reply is not None or research_audit_reply is not None
            or music_research_reply is not None
            else "sqlite" if literal_message_reply is not None
            else provider
        ),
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
                sinapse_enabled=str(config.get("sinapse_enabled", "false")).lower() == "true",
            )
        finally:
            if generation_lease is not None:
                local_generation_gate.release(generation_lease)
