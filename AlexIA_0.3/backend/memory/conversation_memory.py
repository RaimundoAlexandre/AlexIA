"""Conversation-scoped memory with deterministic extraction and provenance.

Rules are intentionally conservative and do not require a second LLM call.
Memory records are an index into the conversation history, not an infallible source
of truth; source messages and state-change events remain available for verification.
"""

from __future__ import annotations

import hashlib
import re
import sqlite3
import unicodedata
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class MemoryCandidate:
    memory_key: str
    category: str
    content: str
    status: str = "confirmed"
    origin: str = "user"
    source_message_id: int | None = None
    source_role: str | None = None
    evidence_excerpt: str = ""


def ensure_memory_schema(db: sqlite3.Connection) -> None:
    """Create current memory and audit-event tables; safe to run on every startup."""
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS conversation_memory (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            conversation_id INTEGER NOT NULL,
            memory_key TEXT NOT NULL,
            category TEXT NOT NULL,
            content TEXT NOT NULL,
            origin TEXT NOT NULL CHECK(origin IN ('user', 'assistant')),
            status TEXT NOT NULL CHECK(
                status IN ('confirmed', 'pending', 'rejected', 'deferred')
            ),
            source_message_id INTEGER,
            created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
            updated_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
            UNIQUE(conversation_id, memory_key),
            FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE,
            FOREIGN KEY(source_message_id) REFERENCES messages(id) ON DELETE SET NULL
        );
        CREATE INDEX IF NOT EXISTS idx_conversation_memory_lookup
            ON conversation_memory(conversation_id, status);

        CREATE TABLE IF NOT EXISTS conversation_memory_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            memory_id INTEGER NOT NULL,
            conversation_id INTEGER NOT NULL,
            memory_key TEXT NOT NULL,
            origin TEXT NOT NULL CHECK(origin IN ('user', 'assistant')),
            status TEXT NOT NULL CHECK(
                status IN ('confirmed', 'pending', 'rejected', 'deferred')
            ),
            content TEXT NOT NULL,
            event_type TEXT NOT NULL,
            evidence_type TEXT NOT NULL,
            source_message_id INTEGER,
            created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
            FOREIGN KEY(memory_id) REFERENCES conversation_memory(id) ON DELETE CASCADE,
            FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE,
            FOREIGN KEY(source_message_id) REFERENCES messages(id) ON DELETE SET NULL,
            UNIQUE(memory_id, source_message_id, status, content, origin)
        );
        CREATE INDEX IF NOT EXISTS idx_memory_events_lookup
            ON conversation_memory_events(conversation_id, memory_key, created_at);

        CREATE TABLE IF NOT EXISTS conversation_memory_progress (
            conversation_id INTEGER PRIMARY KEY,
            last_processed_message_id INTEGER NOT NULL DEFAULT 0
                CHECK(last_processed_message_id >= 0),
            updated_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
            FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
        );
        """
    )


def _normalize(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value)
    return "".join(char for char in decomposed if not unicodedata.combining(char)).lower()


def extract_general_user_statements(content: str) -> list[MemoryCandidate]:
    """Capture explicit preferences, decisions, constraints, and goals across topics.

    This rule-based layer stores the user's own short statements verbatim. It does
    not infer facts from questions, uncertain language, or assistant messages.
    """
    if not isinstance(content, str) or not content.strip():
        return []

    candidates: dict[str, MemoryCandidate] = {}
    segments = re.split(r"[\r\n]+|(?<=[.!?])\s+", content)
    uncertain = re.compile(
        r"\b(ainda nao|nao sei se|talvez|estou pensando|em avaliacao|"
        r"nao decidi|nao escolhi|nao tenho certeza|pode ser que)\b"
    )
    rules = (
        (
            "user_preference",
            re.compile(
                r"\b(prefiro|gosto de|nao gosto de|minha preferencia|"
                r"eu valorizo|para mim e importante|e importante para mim)\b"
            ),
            "Preferência declarada: ",
        ),
        (
            "user_decision",
            re.compile(
                r"\b(decidi|escolhi|optei por|vamos usar|vou usar|"
                r"fica definido|esta definido|confirmo a escolha|"
                r"decidi nao usar|decidi nao incluir)\b"
            ),
            "Decisão declarada: ",
        ),
        (
            "user_constraint",
            re.compile(
                r"\b(nao quero|nao pode|nao devem?|nao devera|"
                r"e obrigatorio|precisa ser|tem que ser|deve ser|"
                r"sem autorizacao|somente com autorizacao)\b"
            ),
            "Restrição declarada: ",
        ),
        (
            "user_goal",
            re.compile(
                r"\b(meu objetivo e|quero aprender|estou desenvolvendo|"
                r"estou construindo|meu projeto e|pretendo desenvolver)\b"
            ),
            "Objetivo declarado: ",
        ),
    )

    for raw_segment in segments:
        statement = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s*", "", raw_segment).strip()
        statement = statement.strip(" \t-•\"'")
        if len(statement) < 18 or len(statement) > 320 or statement.endswith("?"):
            continue

        normalized = _normalize(statement)
        if uncertain.search(normalized):
            continue

        for key_category, pattern, label in rules:
            if not pattern.search(normalized):
                continue
            digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:16]
            key = f"general.{key_category}.{digest}"
            candidates[key] = MemoryCandidate(
                memory_key=key,
                category=key_category,
                content=label + statement,
                status="confirmed",
                origin="user",
            )
            break

    return list(candidates.values())


def extract_user_memory_candidates(content: str) -> list[MemoryCandidate]:
    """Extract explicit project facts plus general user preferences and decisions.

    Domain-specific rules remain conservative. A separate rule layer preserves
    short, explicit user preferences, decisions, constraints, and goals across
    topics without inferring facts from questions or uncertain statements.
    """
    if not isinstance(content, str) or not content.strip():
        return []

    text = _normalize(content)
    candidates: dict[str, MemoryCandidate] = {}

    def add(key: str, category: str, value: str, status: str = "confirmed") -> None:
        candidates[key] = MemoryCandidate(key, category, value, status)

    if re.search(r"\b(aplicativo|aplicacao|app)\s+web\b", text):
        add("project.platform", "project", "Plataforma: aplicativo web.")

    if re.search(r"controle de gastos(?: pessoais)?", text):
        add(
            "project.goal",
            "project",
            "Objetivo: desenvolver um aplicativo web de controle de gastos pessoais.",
        )

    if "python" in text and re.search(r"\b(back.?end|servidor)\b", text):
        add("technology.backend", "technology", "Back-end: Python.")

    if "sqlite" in text:
        add("technology.database", "technology", "Banco de dados: SQLite.")

    login_is_excluded = (
        re.search(r"\bsem (?:um )?(?:sistema de )?login\b", text) is not None
        or re.search(
            r"\bnao (?:quero|queremos|ter|tera|teremos|usar|utilizar|incluir|havera)\b"
            r".{0,60}\blogin\b",
            text,
        ) is not None
    )
    login_is_included = (
        not login_is_excluded
        and re.search(
            r"\b(?:quero|decidi|vou|vamos|vai|incluir|inclua|teremos|tera|com)\b"
            r".{0,50}\blogin\b",
            text,
        ) is not None
    )
    if login_is_excluded:
        add(
            "constraint.login",
            "constraint",
            "Restrição confirmada: não haverá sistema de login na primeira versão.",
        )
    elif login_is_included:
        add(
            "constraint.login",
            "constraint",
            "Decisão atualizada: o sistema de login está previsto para a primeira versão.",
        )

    not_approved = re.search(
        r"nao (?:escolhi|escolhemos|confirmei|confirmamos|aprovei|aprovamos|"
        r"decidi|decidimos)|ainda nao (?:foi|foram|esta|estao) "
        r"(?:escolhido|escolhidos|definido|definidos|aprovado|aprovados)",
        text,
    ) is not None
    explicitly_selected = re.search(
        r"\b(?:escolho|escolhi|escolhemos|decidimos usar|decidi usar|"
        r"vamos usar|quero usar|confirmo|aprovo|fica definido)\b",
        text,
    ) is not None

    frontend_mentioned = any(term in text for term in ("html", "css", "javascript"))
    if frontend_mentioned:
        if not_approved:
            add(
                "technology.frontend",
                "technology",
                "Tecnologias de front-end ainda não escolhidas; HTML, CSS e JavaScript foram apenas mencionados como sugestões.",
                "pending",
            )
        elif explicitly_selected:
            add(
                "technology.frontend",
                "technology",
                "Tecnologias de front-end confirmadas pelo usuário: HTML, CSS e JavaScript.",
            )

    flask_mentioned = "flask" in text
    fastapi_mentioned = "fastapi" in text
    framework_selection = re.search(
        r"(?<!nao )\b(?:escolho|escolhi|escolhemos|decidi usar|decidimos usar|"
        r"vou usar|vamos usar|quero usar|confirmo|aprovo)\s+(?:o )?(flask|fastapi)\b",
        text,
    )
    if framework_selection:
        selected = "FastAPI" if framework_selection.group(1) == "fastapi" else "Flask"
        add(
            "technology.backend_framework",
            "technology",
            f"Framework Python confirmado pelo usuário: {selected}.",
        )
    elif flask_mentioned or fastapi_mentioned:
        framework_pending = (
            not_approved
            or (flask_mentioned and fastapi_mentioned)
            or any(
                phrase in text
                for phrase in ("sugestao", "sugeriu", "em avaliacao", "nao foi escolhido")
            )
        )
        if framework_pending:
            add(
                "technology.backend_framework",
                "technology",
                "Framework Python ainda não escolhido; Flask e FastAPI permanecem em avaliação.",
                "pending",
            )

    add_feature_terms = re.search(r"\b(adicionar|adicao|incluir|inclusao)\b", text)
    list_feature_terms = re.search(r"\b(visualizar|listar|listagem)\b", text)
    if add_feature_terms and list_feature_terms and "gasto" in text and not_approved:
        add(
            "project.initial_features",
            "feature",
            "Adicionar e visualizar gastos foram propostas, mas ainda não foram confirmadas como funcionalidades da primeira versão.",
            "pending",
        )

    mood_feature = "interpretacao de humor" in text or (
        "humor" in text and "personalidade" in text
    )
    deferred_language = any(
        phrase in text
        for phrase in ("outro momento", "em outro momento", "nao agora", "futuramente", "mais tarde")
    )
    if mood_feature and deferred_language:
        add(
            "future.mood_personality",
            "future_proposal",
            "Interpretação de humor e personalidade: proposta futura, adiada para avaliação posterior.",
            "deferred",
        )

    # Preserve explicit user-authored preferences and decisions across domains.
    for candidate in extract_general_user_statements(content):
        candidates[candidate.memory_key] = candidate

    return list(candidates.values())


def extract_assistant_suggestions(content: str) -> list[MemoryCandidate]:
    """Record suggestions explicitly presented by AlexIA, never as user decisions.

    Extraction is limited to clearly marked suggestion/recommendation sections or
    lines with explicit recommendation language. Only known project topics are
    retained in this first deterministic implementation.
    """
    if not isinstance(content, str) or not content.strip():
        return []

    lines = content.splitlines()
    in_suggestion_section = False
    captured: dict[str, MemoryCandidate] = {}

    topic_rules = [
        (
            "assistant_suggestion.frontend",
            "Tecnologias de front-end",
            ("front-end", "frontend", "html", "javascript", "css"),
            "AlexIA apresentou HTML, CSS e JavaScript como opções de front-end.",
        ),
        (
            "assistant_suggestion.framework",
            "Framework Python",
            ("flask", "fastapi"),
            "AlexIA apresentou Flask e/ou FastAPI como opções de framework Python; nenhuma escolha do usuário foi registrada.",
        ),
        (
            "assistant_suggestion.initial_features",
            "Funcionalidades iniciais",
            ("adicionar", "visualizar", "listar", "gastos"),
            "AlexIA sugeriu adicionar e visualizar gastos na primeira versão.",
        ),
        (
            "assistant_suggestion.categories",
            "Categorias",
            ("categoria", "categorias"),
            "AlexIA sugeriu classificar gastos por categorias.",
        ),
        (
            "assistant_suggestion.filters",
            "Filtros",
            ("filtrar", "filtro", "filtros"),
            "AlexIA sugeriu filtros para gastos, como data ou categoria.",
        ),
        (
            "assistant_suggestion.charts",
            "Gráficos",
            ("gráfico", "graficos", "chart.js"),
            "AlexIA sugeriu gráficos para visualizar os gastos.",
        ),
        (
            "assistant_suggestion.export",
            "Exportação",
            ("csv", "excel", "exportação", "exportar"),
            "AlexIA mencionou exportação de dados, por exemplo CSV/Excel.",
        ),
        (
            "assistant_suggestion.currency",
            "Moeda",
            ("formatação de valores", "moeda", "r$"),
            "AlexIA sugeriu formatação de valores como moeda.",
        ),
        (
            "assistant_suggestion.validation",
            "Validação",
            ("validação", "validacao", "validações", "validacoes"),
            "AlexIA sugeriu validações adicionais para os campos.",
        ),
        (
            "assistant_suggestion.reports",
            "Relatórios",
            ("relatório", "relatorios", "relatórios"),
            "AlexIA mencionou relatórios como possível expansão.",
        ),
        (
            "assistant_suggestion.alerts",
            "Alertas",
            ("alerta", "alertas"),
            "AlexIA mencionou alertas de gastos como possível expansão.",
        ),
        (
            "assistant_suggestion.goals",
            "Metas",
            ("metas financeiras", "meta financeira"),
            "AlexIA mencionou metas financeiras como possível expansão.",
        ),
        (
            "assistant_suggestion.card_api",
            "Integrações",
            ("api de cartões", "apis de cartões", "cartões"),
            "AlexIA mencionou integração com APIs de cartões como possível expansão.",
        ),
        (
            "assistant_suggestion.login",
            "Login",
            ("login", "autenticação"),
            "AlexIA mencionou login/autenticação como possível expansão; isso não substitui a restrição confirmada pelo usuário para a primeira versão.",
        ),
    ]

    for raw_line in lines:
        line = raw_line.strip()
        normalized = _normalize(line)
        if not normalized:
            continue

        is_heading = line.startswith("#") or (
            line.startswith("**") and line.endswith("**")
        )
        if is_heading:
            in_suggestion_section = any(
                marker in normalized
                for marker in (
                    "sugest", "proposta", "recomend", "possivel melhoria",
                    "expansao futura", "opcoes futuras",
                )
            )
            if any(
                marker in normalized
                for marker in ("decisoes confirmadas", "objetivo confirmado", "resumo final")
            ):
                in_suggestion_section = False
            continue

        explicit_recommendation = any(
            marker in normalized
            for marker in (
                "recomendo", "recomendamos", "sugiro", "sugerimos",
                "uma possibilidade", "uma opcao seria", "poderia ser",
                "pode ser interessante",
            )
        )
        if not in_suggestion_section and not explicit_recommendation:
            continue

        for memory_key, category, terms, description in topic_rules:
            if any(term in normalized for term in terms):
                captured[memory_key] = MemoryCandidate(
                    memory_key=memory_key,
                    category="assistant_suggestion",
                    content=description,
                    status="pending",
                    origin="assistant",
                )

    return list(captured.values())


def extract_user_suggestion_decisions(
    content: str,
    available_suggestions: dict[str, MemoryCandidate],
) -> list[MemoryCandidate]:
    """Track explicit user approval, rejection, or deferral of known AlexIA suggestions."""
    if not isinstance(content, str) or not content.strip() or not available_suggestions:
        return []

    text = _normalize(content)
    if re.search(
        r"\b(nao quero|nao aprovo|rejeito|descarto|nao vamos|nao incluir|"
        r"nao incluiria|nao aceito)\b",
        text,
    ):
        status = "rejected"
    elif re.search(
        r"\b(deixar|deixo|deixamos|vamos deixar)\b.{0,100}\bpara depois\b"
        r"|\b(adiar|adiamos|nao agora|mais tarde|futuramente|em outro momento)\b",
        text,
    ):
        status = "deferred"
    elif re.search(
        r"\b(aprovo|aceito|confirmo|vamos incluir|vamos usar|quero incluir|"
        r"quero usar|pode incluir|pode adicionar|pode fazer|decidi incluir|"
        r"decidi usar|vamos implementar)\b",
        text,
    ):
        status = "confirmed"
    else:
        return []

    topic_terms = {
        "assistant_suggestion.frontend": ("front-end", "frontend", "html", "css", "javascript"),
        "assistant_suggestion.framework": ("flask", "fastapi", "framework"),
        "assistant_suggestion.initial_features": ("adicionar", "visualizar", "listar"),
        "assistant_suggestion.categories": ("categoria", "categorias"),
        "assistant_suggestion.filters": ("filtrar", "filtro", "filtros"),
        "assistant_suggestion.charts": ("grafico", "graficos", "chart.js"),
        "assistant_suggestion.export": ("csv", "excel", "exportacao", "exportar"),
        "assistant_suggestion.currency": ("formatacao de valores", "moeda", "r$"),
        "assistant_suggestion.validation": ("validacao", "validacoes"),
        "assistant_suggestion.reports": ("relatorio", "relatorios"),
        "assistant_suggestion.alerts": ("alerta", "alertas"),
        "assistant_suggestion.goals": ("metas financeiras", "meta financeira"),
        "assistant_suggestion.card_api": ("api de cartoes", "apis de cartoes"),
        "assistant_suggestion.login": ("login", "autenticacao"),
    }

    decisions = []
    for memory_key, suggestion in available_suggestions.items():
        terms = topic_terms.get(memory_key, ())
        if terms and any(term in text for term in terms):
            decisions.append(
                MemoryCandidate(
                    memory_key=suggestion.memory_key,
                    category=suggestion.category,
                    content=suggestion.content,
                    status=status,
                    origin="assistant",
                )
            )
    return decisions


def _upsert_candidate(
    db: sqlite3.Connection,
    conversation_id: int,
    source_message_id: int | None,
    candidate: MemoryCandidate,
) -> None:
    db.execute(
        """
        INSERT INTO conversation_memory (
            conversation_id, memory_key, category, content, origin, status, source_message_id
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(conversation_id, memory_key) DO UPDATE SET
            category=excluded.category,
            content=excluded.content,
            origin=excluded.origin,
            status=excluded.status,
            source_message_id=COALESCE(excluded.source_message_id, conversation_memory.source_message_id),
            updated_at=datetime('now','localtime')
        """,
        (
            conversation_id,
            candidate.memory_key,
            candidate.category,
            candidate.content,
            candidate.origin,
            candidate.status,
            source_message_id,
        ),
    )

    memory_row = db.execute(
        "SELECT id FROM conversation_memory WHERE conversation_id=? AND memory_key=?",
        (conversation_id, candidate.memory_key),
    ).fetchone()
    if memory_row is not None and source_message_id is not None:
        event_type = f"status_{candidate.status}"
        source_row = db.execute(
            "SELECT role FROM messages WHERE id=?", (source_message_id,)
        ).fetchone()
        source_role = source_row["role"] if source_row is not None else None
        if candidate.origin == "assistant" and source_role == "user":
            evidence_type = "user_decision_rule"
        elif candidate.origin == "assistant":
            evidence_type = "assistant_suggestion_rule"
        else:
            evidence_type = "user_statement_rule"
        db.execute(
            """
            INSERT OR IGNORE INTO conversation_memory_events (
                memory_id, conversation_id, memory_key, origin, status, content,
                event_type, evidence_type, source_message_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                memory_row["id"], conversation_id, candidate.memory_key,
                candidate.origin, candidate.status, candidate.content,
                event_type, evidence_type, source_message_id,
            ),
        )


def _load_available_suggestions(
    db: sqlite3.Connection,
    conversation_id: int,
) -> dict[str, MemoryCandidate]:
    """Load previously presented assistant suggestions without replaying chat history."""
    rows = db.execute(
        """
        SELECT memory_key, category, content, status, origin, source_message_id
        FROM conversation_memory
        WHERE conversation_id=?
          AND memory_key LIKE 'assistant_suggestion.%'
          AND origin='assistant'
        """,
        (conversation_id,),
    ).fetchall()
    return {
        row["memory_key"]: MemoryCandidate(
            memory_key=row["memory_key"],
            category=row["category"],
            content=row["content"],
            status=row["status"],
            origin=row["origin"],
            source_message_id=row["source_message_id"],
        )
        for row in rows
    }


def sync_conversation_memory(
    db: sqlite3.Connection,
    conversation_id: int,
) -> int:
    """Process only messages newer than this conversation's durable memory checkpoint.

    When no checkpoint exists, all persisted messages are processed once. This
    also backfills conversations created before incremental memory was added.
    Call this inside the same SQLite transaction used for related writes.
    """
    progress = db.execute(
        """
        SELECT last_processed_message_id
        FROM conversation_memory_progress
        WHERE conversation_id=?
        """,
        (conversation_id,),
    ).fetchone()
    last_processed_id = (
        int(progress["last_processed_message_id"]) if progress is not None else 0
    )

    messages = db.execute(
        """
        SELECT id, role, content
        FROM messages
        WHERE conversation_id=? AND id>?
        ORDER BY id
        """,
        (conversation_id, last_processed_id),
    ).fetchall()

    available_suggestions = _load_available_suggestions(db, conversation_id)
    for message in messages:
        message_id = int(message["id"])
        role = message["role"]
        content = message["content"] or ""

        if role == "assistant":
            candidates = extract_assistant_suggestions(content)
            for candidate in candidates:
                _upsert_candidate(db, conversation_id, message_id, candidate)
                available_suggestions[candidate.memory_key] = candidate
        elif role == "user":
            candidates = extract_user_memory_candidates(content)
            candidates.extend(
                extract_user_suggestion_decisions(content, available_suggestions)
            )
            for candidate in candidates:
                _upsert_candidate(db, conversation_id, message_id, candidate)

        last_processed_id = message_id

    db.execute(
        """
        INSERT INTO conversation_memory_progress (
            conversation_id, last_processed_message_id
        ) VALUES (?, ?)
        ON CONFLICT(conversation_id) DO UPDATE SET
            last_processed_message_id=MAX(
                conversation_memory_progress.last_processed_message_id,
                excluded.last_processed_message_id
            ),
            updated_at=datetime('now','localtime')
        """,
        (conversation_id, last_processed_id),
    )
    return last_processed_id


def build_memory_context(
    db: sqlite3.Connection,
    conversation_id: int,
    history: list[dict[str, Any]],
    current_user_content: str,
    max_chars: int = 2400,
) -> str:
    """Build compact memory from persisted records and the current user message.

    The history argument remains in the signature for compatibility with existing
    callers, but persisted memory progress is authoritative. The history is never
    replayed here; sync_conversation_memory processes only message IDs after the
    checkpoint.
    """
    sync_conversation_memory(db, conversation_id)
    records: dict[str, MemoryCandidate] = {}

    rows = db.execute(
        """
        SELECT cm.memory_key, cm.category, cm.content, cm.status, cm.origin,
               cm.source_message_id, m.role AS source_role, m.content AS source_content
        FROM conversation_memory AS cm
        LEFT JOIN messages AS m ON m.id = cm.source_message_id
        WHERE cm.conversation_id=?
        """,
        (conversation_id,),
    ).fetchall()
    for row in rows:
        records[row["memory_key"]] = MemoryCandidate(
            memory_key=row["memory_key"],
            category=row["category"],
            content=row["content"],
            status=row["status"],
            origin=row["origin"],
            source_message_id=row["source_message_id"],
            source_role=row["source_role"],
            evidence_excerpt=(row["source_content"] or "")[:160],
        )

    available_suggestions = {
        key: item
        for key, item in records.items()
        if key.startswith("assistant_suggestion.") and item.origin == "assistant"
    }
    current_candidates = extract_user_memory_candidates(current_user_content)
    current_candidates.extend(
        extract_user_suggestion_decisions(current_user_content, available_suggestions)
    )
    for candidate in current_candidates:
        records[candidate.memory_key] = MemoryCandidate(
            memory_key=candidate.memory_key,
            category=candidate.category,
            content=candidate.content,
            status=candidate.status,
            origin=candidate.origin,
            source_role="user",
            evidence_excerpt=current_user_content[:160],
        )

    if not records:
        return ""

    priority = {"confirmed": 0, "pending": 1, "deferred": 2, "rejected": 3}
    query_terms = {
        term
        for term in re.findall(r"[a-z0-9]+", _normalize(current_user_content))
        if len(term) > 2
    }

    def relevance(item: MemoryCandidate) -> int:
        searchable = _normalize(" ".join((item.memory_key, item.content)))
        record_terms = set(re.findall(r"[a-z0-9]+", searchable))
        return len(query_terms.intersection(record_terms))

    def recency(item: MemoryCandidate) -> float:
        # The current user message is not persisted yet, so it has no message ID.
        # Treat it as newer than every persisted record for conflict resolution.
        if item.source_message_id is None and item.source_role == "user":
            return float("inf")
        return float(item.source_message_id or 0)

    ordered = sorted(
        records.values(),
        key=lambda item: (
            -relevance(item),
            -recency(item),
            priority.get(item.status, 9),
            0 if item.origin == "user" else 1,
            item.memory_key,
        ),
    )
    lines = [
        "CONTEXTO ESTRUTURADO DESTA CONVERSA",
        "ORIGEM=USUÁRIO: decisões e restrições explicitamente declaradas pelo usuário.",
        "ORIGEM=ALEXIA: sugestões que a própria AlexIA apresentou; nunca são decisões aprovadas.",
        "Use apenas registros CONFIRMED de origem USUÁRIO como decisões.",
        "Registros PENDING são propostas ainda não aprovadas; DEFERRED significa adiadas.",
        "Não atribua ao usuário sugestões registradas com origem ALEXIA.",
        "Não invente sugestões anteriores. Se não houver registro, diga que não há informação.",
        "Se uma mensagem recente do usuário corrigir uma informação, priorize a correção.",
        "Quando registros explícitos do usuário entrarem em conflito, dê prioridade à evidência da mensagem mais recente.",
        "Registros general.user_* preservam declarações explícitas; não amplie seu significado além do texto citado.",
    ]
    included_evidence: set[tuple[str, int]] = set()
    current_evidence_included = False

    for item in ordered:
        origin_label = "USUÁRIO" if item.origin == "user" else "ALEXIA"
        source_label = (
            f"mensagem #{item.source_message_id}"
            if item.source_message_id is not None
            else "mensagem atual do usuário"
        )
        source_actor = (
            "USUÁRIO" if item.source_role == "user"
            else "ALEXIA" if item.source_role == "assistant"
            else "NÃO IDENTIFICADO"
        )
        excerpt = " ".join(item.evidence_excerpt.split())[:160]
        evidence_label = ""
        evidence_key_to_mark: tuple[str, int] | None = None
        mark_current_evidence = False
        if item.source_message_id is not None:
            evidence_key = ("message", item.source_message_id)
            if evidence_key not in included_evidence:
                evidence_label = (
                    f' | EVIDÊNCIA={source_label} | ATOR={source_actor}: "{excerpt}"'
                    if excerpt
                    else f" | EVIDÊNCIA={source_label} | ATOR={source_actor}"
                )
                evidence_key_to_mark = evidence_key
            else:
                evidence_label = f" | EVIDÊNCIA={source_label} | ATOR={source_actor}"
        elif excerpt and not current_evidence_included:
            evidence_label = (
                f' | EVIDÊNCIA={source_label} | ATOR={source_actor}: "{excerpt}"'
            )
            mark_current_evidence = True
        elif item.source_role == "user":
            evidence_label = f" | EVIDÊNCIA={source_label} | ATOR={source_actor}"

        record_line = (
            f"- [ORIGEM={origin_label} | {item.status.upper()} | {item.category}{evidence_label}] {item.content}"
        )
        current_size = sum(len(line) + 1 for line in lines)
        if current_size + len(record_line) + 1 > max_chars:
            continue
        lines.append(record_line)
        if evidence_key_to_mark is not None:
            included_evidence.add(evidence_key_to_mark)
        if mark_current_evidence:
            current_evidence_included = True

    return "\n".join(lines)


def persist_memory_from_history(
    db: sqlite3.Connection,
    conversation_id: int,
    history: list[dict[str, Any]],
    current_user_message_id: int,
    current_user_content: str,
    current_assistant_message_id: int | None = None,
    current_assistant_content: str = "",
) -> None:
    """Compatibility wrapper that syncs only messages past the durable checkpoint.

    All supplied message IDs must already have been inserted into messages.
    The checkpoint makes this safe to call after every response without replaying
    the conversation's earlier turns.
    """
    sync_conversation_memory(db, conversation_id)
