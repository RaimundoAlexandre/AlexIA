"""Conversation-scoped memory with deterministic extraction and provenance.

Rules are intentionally conservative and do not require a second LLM call.
Memory records are an index into the conversation history, not an infallible source
of truth; source messages and state-change events remain available for verification.
"""

from __future__ import annotations

import re
import sqlite3
import unicodedata
from dataclasses import dataclass
from typing import Any

from backend.memory.memory_policy import accepts_memory_update
from backend.memory.turn_index import ensure_turn_schema
from backend.analysis.question_analyzer import declared_project_name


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
    ensure_turn_schema(db)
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
        """
    )


def _normalize(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value)
    return "".join(char for char in decomposed if not unicodedata.combining(char)).lower()


def _decision_clauses(text: str) -> list[str]:
    # Split coordinated decisions only at a new decision verb, never at a
    # conjunction joining alternatives, e.g. "Flask e FastAPI".
    return re.split(
        r"[.;\n]+|(?:,?\s+(?:e|mas)\s+|,\s*)"
        r"(?=(?:nao\s+)?(?:quero|escolhi|escolho|decidi|confirmo|aprovo|"
        r"rejeito|descarto|vamos|vou|aceito)\b)", text,
    )


def _login_choice(clause: str, *, suggestion: bool = False) -> bool | None:
    """Recognize explicit login decisions, not nearby mentions or future plans."""
    statement = re.sub(r"^\s*(?:mudei de ideia|corrigindo):\s*", "", clause.strip())
    target = r"(?:um |o )?(?:sistema de )?login"
    if suggestion:
        target = r"(?:um |o |a )?(?:sistema de )?(?:login|autenticacao)"
    first_version = r"(?: (?:na|nesta|nessa|para a) primeira versao)?"
    action = r"(?: (?:usar|ter|incluir|implementar|utilizar))?"
    application = r"quero (?:um |uma )?(?:aplicacao|aplicativo|app)(?: web)?"
    if re.fullmatch(
        rf"(?:sem|nao (?:quero|queremos|tera|teremos|havera|vou|vamos){action}) {target}{first_version}",
        statement,
    ) or re.fullmatch(rf"{application} sem {target}{first_version}", statement):
        return False
    if re.fullmatch(
        rf"(?:quero|queremos|decidi|vou|vamos|teremos|tera){action} {target}{first_version}",
        statement,
    ) or re.fullmatch(rf"{application} com {target}{first_version}", statement):
        return True
    if suggestion:
        if re.fullmatch(rf"(?:aprovo|aceito|confirmo|pode incluir|pode adicionar) {target}{first_version}", statement):
            return True
        if re.fullmatch(rf"(?:nao aprovo|rejeito|descarto|nao aceito|nao incluir) {target}{first_version}", statement):
            return False
    return None


def _login_suggestion_status(clause: str) -> str | None:
    choice = _login_choice(clause, suggestion=True)
    if choice is not None:
        return "confirmed" if choice else "rejected"
    target = r"(?:o |a )?(?:sistema de )?(?:login|autenticacao)"
    if re.fullmatch(
        rf"(?:vamos deixar|deixo|deixamos|deixar|adiar|adiamos) {target}(?: para depois| para mais tarde)?",
        clause.strip(),
    ) or re.fullmatch(
        rf"(?:quero|vamos|vou) (?:incluir|implementar|usar) {target} (?:futuramente|mais tarde|em outro momento)",
        clause.strip(),
    ):
        return "deferred"
    return None


def extract_user_memory_candidates(content: str) -> list[MemoryCandidate]:
    """Extract a small set of explicit, supported project facts from user text.

    This is intentionally conservative. Unknown statements are left in the chat
    history instead of being guessed and promoted to memory.
    """
    if not isinstance(content, str) or not content.strip():
        return []

    text = _normalize(content)
    # Perguntas e pedidos de explicação não são decisões de projeto.
    # Em mensagens mistas ou ambíguas, conservar o original no histórico
    # é mais seguro do que promover uma hipótese a fato confirmado.
    if "?" in content or re.match(r"^\s*(?:e se|se|caso|talvez)\b", text) or re.match(
            r"^\s*(?:por que|porque|como|qual|quais|o que|oque|explique|compare|"
            r"pesquise|me explique|me diga|seria|posso|devo)\b", text):
        return []
    clauses = _decision_clauses(text)
    affirmative = [
        clause for clause in clauses
        if not re.search(r"\b(?:nao|talvez|hipotese|sugestao|poderia|avaliar)\b|^\s*se\b|\be se\b", clause)
        and not re.search(r"\bquero\s+(?:saber|entender|aprender|estudar|comparar|pesquisar)\b", clause)
        and (re.search(r"\b(?:quero|planejando|decidi|escolho|escolhi|escolhemos|vou usar|vamos usar|"
                       r"confirmo|aprovo|meu projeto|nosso projeto)\b", clause)
             or re.search(r"\b(?:back.?end|servidor|aplicacao|projeto)\b.{0,100}"
                          r"\b(?:sera desenvolvid[oa]|usara|utilizara)\b", clause))
    ]
    candidates: dict[str, MemoryCandidate] = {}

    def add(key: str, category: str, value: str, status: str = "confirmed") -> None:
        candidates[key] = MemoryCandidate(key, category, value, status)

    project_name = declared_project_name(content)
    if project_name:
        add("project.name", "project", f"Nome do projeto: {project_name}.")

    if any(re.search(r"\b(aplicativo|aplicacao|app)\s+web\b", clause) for clause in affirmative):
        add("project.platform", "project", "Plataforma: aplicativo web.")

    if any(re.search(r"controle de gastos(?: pessoais)?", clause) for clause in affirmative):
        add(
            "project.goal",
            "project",
            "Objetivo: desenvolver um aplicativo web de controle de gastos pessoais.",
        )

    if any("python" in clause and re.search(r"\b(back.?end|servidor)\b", clause)
           for clause in affirmative):
        add("technology.backend", "technology", "Back-end: Python.")

    database_choices = set()
    for clause in affirmative:
        if re.search(r"\b(?:ou|versus|vs|comparar|comparacao)\b", clause):
            continue
        migration = re.search(r"\b(?:decidi|decidimos|vou|vamos) (?:trocar|substituir|migrar) "
                              r"(?:de )?(sqlite|postgresql|mysql) (?:por|para) (sqlite|postgresql|mysql)\b", clause)
        if migration:
            database_choices.add(migration[2])
            continue
        if len(set(re.findall(r"\b(?:sqlite|postgresql|mysql)\b", clause))) != 1:
            continue
        match = re.search(
            r"\b(?:banco de dados\s*(?:e|:|sera)\s*|"
            r"(?:escolhi|escolhemos|decidi usar|vou usar|vamos usar|quero usar|confirmo|"
            r"aprovo|usa|usara|utiliza|utilizara|utilizamos|utilizo)\s+(?:o\s+)?"
            r"|(?:aplicacao|aplicativo|app)\s+web.{0,150}\b)"
            r"(sqlite|postgresql|mysql)\b", clause,
        ) or re.search(r"\b(sqlite|postgresql|mysql)\s+como\s+banco de dados\b", clause)
        if match:
            database_choices.add(match[1])
    if len(database_choices) == 1:
        selected_db = {"sqlite": "SQLite", "postgresql": "PostgreSQL", "mysql": "MySQL"}[
            next(iter(database_choices))]
        add("technology.database", "technology", f"Banco de dados: {selected_db}.")

    login_choices = {_login_choice(clause) for clause in clauses}
    login_choices.discard(None)
    login_is_excluded = login_choices == {False}
    login_is_included = login_choices == {True}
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
            chosen = [label for token, label in (("html", "HTML"), ("css", "CSS"), ("javascript", "JavaScript"))
                      if any(re.search(rf"\b{token}\b", clause)
                             and not re.search(r"\b(?:ou|versus|vs|comparar|comparacao)\b", clause)
                             for clause in affirmative)]
            if chosen:
                add("technology.frontend", "technology",
                    "Tecnologias de front-end confirmadas pelo usuário: " + ", ".join(chosen) + ".")

    flask_mentioned = "flask" in text
    fastapi_mentioned = "fastapi" in text
    framework_choices = set()
    for clause in affirmative:
        # Uma alternativa, comparação ou hipótese não é uma decisão.
        if re.search(r"\b(?:ou|versus|vs|compar\w*|amb[oa]s|entre)\b", clause):
            continue
        if "flask" in clause and "fastapi" in clause:
            continue
        match = re.search(
            r"\b(?:escolho|escolhi|escolhemos|decidi usar|decidimos usar|"
            r"vou usar|vamos usar|quero usar|confirmo|aprovo)\s+(?:o )?(flask|fastapi)\b",
            clause,
        )
        if match:
            framework_choices.add(match.group(1))
    if len(framework_choices) == 1:
        selected = "FastAPI" if "fastapi" in framework_choices else "Flask"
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

    active_fence_character = None
    active_fence_length = 0
    fence_pattern = re.compile(
        "^(" + re.escape(chr(96)) + "{3,}|~{3,})"
    )
    for raw_line in lines:
        line = raw_line.strip()
        fence_match = fence_pattern.match(line)
        if fence_match:
            marker = fence_match.group(1)
            if active_fence_character is None:
                active_fence_character = marker[0]
                active_fence_length = len(marker)
            elif (
                marker[0] == active_fence_character
                and len(marker) >= active_fence_length
            ):
                active_fence_character = None
                active_fence_length = 0
            continue
        if active_fence_character is not None:
            continue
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
    if "?" in content or re.match(r"^\s*(?:e se|se|caso|talvez)\b", text):
        return []
    clauses = _decision_clauses(text)
    def clause_status(clause):
        if re.search(r"\b(?:nao quero|nao aprovo|rejeito|descarto|nao vamos|nao incluir|"
                     r"nao incluiria|nao aceito)\b", clause):
            return "rejected"
        if re.search(r"\b(?:deixar|deixo|deixamos|vamos deixar)\b.{0,100}\bpara depois\b"
                     r"|\b(?:adiar|adiamos|nao agora|mais tarde|futuramente|em outro momento)\b", clause):
            return "deferred"
        if re.search(r"\b(?:aprovo|aceito|confirmo|vamos incluir|vamos usar|quero incluir|"
                     r"quero usar|pode incluir|pode adicionar|pode fazer|decidi incluir|"
                     r"decidi usar|vamos implementar)\b", clause):
            return "confirmed"
        return None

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
        status_for = _login_suggestion_status if memory_key == "assistant_suggestion.login" else clause_status
        statuses = {status_for(clause) for clause in clauses
                    if any(re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", clause)
                           for term in terms)}
        statuses.discard(None)
        if len(statuses) == 1:
            status = statuses.pop()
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
    source_role = None
    if source_message_id is not None:
        source_row = db.execute(
            "SELECT role FROM messages WHERE id=? AND conversation_id=?",
            (source_message_id, conversation_id),
        ).fetchone()
        if source_row is None:
            return
        source_role = source_row["role"]

    previous = db.execute(
        """
        SELECT cm.id, cm.source_message_id, m.role AS source_role
        FROM conversation_memory AS cm
        LEFT JOIN messages AS m ON m.id=cm.source_message_id
            AND m.conversation_id=cm.conversation_id
        WHERE cm.conversation_id=? AND cm.memory_key=?
        """,
        (conversation_id, candidate.memory_key),
    ).fetchone()
    apply_update = previous is None or accepts_memory_update(
        previous_id=previous["source_message_id"] if previous["source_role"] else None,
        previous_role=previous["source_role"], incoming_id=source_message_id,
        incoming_role=source_role, incoming_origin=candidate.origin,
        incoming_status=candidate.status,
    )
    if apply_update:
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
                source_message_id=excluded.source_message_id,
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

    memory_row = previous if previous is not None else db.execute(
        "SELECT id FROM conversation_memory WHERE conversation_id=? AND memory_key=?",
        (conversation_id, candidate.memory_key),
    ).fetchone()
    if memory_row is not None and source_message_id is not None:
        event_type = f"status_{candidate.status}" if apply_update else "observed_not_applied"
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


def _previous_suggestions(db, conversation_id):
    return {
        row["memory_key"]: MemoryCandidate(**dict(row))
        for row in db.execute(
            "SELECT memory_key, category, content, status, origin FROM conversation_memory "
            "WHERE conversation_id=? AND origin='assistant'", (conversation_id,)
        )
    }


def build_memory_context(
    db: sqlite3.Connection,
    conversation_id: int,
    history: list[dict[str, Any]],
    current_user_content: str,
    max_chars: int = 2400,
    *, incremental: bool = False,
    relevant_only: bool = False,
) -> str:
    """Build compact memory with clear provenance and approval state."""
    records: dict[str, MemoryCandidate] = {}

    rows = db.execute(
        """
        SELECT cm.memory_key, cm.category, cm.content, cm.status, cm.origin,
               cm.source_message_id, m.role AS source_role, m.content AS source_content
        FROM conversation_memory AS cm
        LEFT JOIN messages AS m ON m.id = cm.source_message_id
            AND m.conversation_id = cm.conversation_id
        WHERE cm.conversation_id=?
        """,
        (conversation_id,),
    ).fetchall()
    # Registros antigos são derivados. Revalide a evidência original, sem
    # excluir dados persistidos nem confiar em menções antes classificadas como fatos.
    checked_sources = {}
    for row in rows:
        # Uma referência ausente ou de outra conversa não sustenta a memória.
        if row["source_message_id"] is not None and row["source_role"] is None:
            continue
        if (row["origin"] == "user" and row["status"] == "confirmed"
                and row["source_role"] == "user" and row["source_content"] is not None):
            source_id = row["source_message_id"]
            if source_id not in checked_sources:
                checked_sources[source_id] = {
                    item.memory_key: item
                    for item in extract_user_memory_candidates(row["source_content"])
                }
            candidate = checked_sources[source_id].get(row["memory_key"])
            if candidate is None or candidate.status != "confirmed":
                continue
            # Use a afirmação atualmente sustentada, não a versão antiga mais ampla.
            row = dict(row)
            row["content"] = candidate.content
        if (row["memory_key"] == "assistant_suggestion.login"
                and row["origin"] == "assistant" and row["source_role"] == "user"):
            # Older suggestion decisions used a broad keyword heuristic.
            # Do not deliver a status unsupported by the original user text.
            suggestion = MemoryCandidate(row["memory_key"], row["category"],
                                         row["content"], origin="assistant")
            decisions = extract_user_suggestion_decisions(
                row["source_content"], {suggestion.memory_key: suggestion})
            if not decisions or decisions[0].status != row["status"]:
                continue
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

    # Replay the conversation in order so user decisions update only suggestions
    # that AlexIA had already presented in that conversation.
    available_suggestions = _previous_suggestions(db, conversation_id) if incremental else {}
    for message in history:
        role = message.get("role")
        message_content = message.get("content", "")
        if role == "assistant":
            candidates = extract_assistant_suggestions(message_content)
            for candidate in candidates:
                available_suggestions[candidate.memory_key] = candidate
        elif role == "user":
            candidates = extract_user_memory_candidates(message_content)
            candidates.extend(
                extract_user_suggestion_decisions(message_content, available_suggestions)
            )
        else:
            continue
        for candidate in candidates:
            previous = records.get(candidate.memory_key)
            if previous is not None and not accepts_memory_update(
                previous_id=previous.source_message_id, previous_role=previous.source_role,
                incoming_id=message.get("id"), incoming_role=role,
                incoming_origin=candidate.origin, incoming_status=candidate.status,
            ):
                continue
            records[candidate.memory_key] = MemoryCandidate(
                memory_key=candidate.memory_key,
                category=candidate.category,
                content=candidate.content,
                status=candidate.status,
                origin=candidate.origin,
                source_message_id=message.get("id"),
                source_role=role,
                evidence_excerpt=str(message_content)[:160],
            )

    current_candidates = extract_user_memory_candidates(current_user_content)
    current_candidates.extend(
        extract_user_suggestion_decisions(current_user_content, available_suggestions)
    )
    for candidate in current_candidates:
        previous = records.get(candidate.memory_key)
        if previous is not None and not accepts_memory_update(
            previous_id=previous.source_message_id, previous_role=previous.source_role,
            incoming_id=None, incoming_role="user", incoming_origin=candidate.origin,
            incoming_status=candidate.status, current_message=True,
        ):
            continue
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

    # The selected framework supersedes the alternatives, not their audit events.
    framework = records.get("technology.backend_framework")
    if framework and framework.status == "confirmed":
        records.pop("assistant_suggestion.framework", None)

    priority = {"confirmed": 0, "pending": 1, "deferred": 2, "rejected": 3}
    query_terms = {
        term
        for term in re.findall(r"[a-z0-9]+", _normalize(current_user_content))
        if len(term) > 2 and term not in {
            "que", "qual", "quais", "como", "para", "uma", "uns", "das", "dos",
            "por", "porque", "com", "sem", "isso", "esta", "este", "essa",
            "esse", "ser", "sao", "foi", "tem", "mais", "sobre", "entre", "uso",
        }
    }

    def relevance(item: MemoryCandidate) -> int:
        # The evidence excerpt can contain several suggestions from one assistant
        # message. Do not let unrelated neighboring suggestions inflate relevance.
        searchable = _normalize(" ".join((item.memory_key, item.content)))
        record_terms = set(re.findall(r"[a-z0-9]+", searchable))
        return len(query_terms.intersection(record_terms))

    # Perguntas independentes não devem receber todas as decisões de um projeto
    # só porque ocorreram na mesma conversa. Pedidos de retomada preservam o conjunto.
    recall_requested = bool(re.search(
        r"\b(?:meu projeto|nosso projeto|do projeto|decis(?:ao|oes)|escolh\w*|"
        r"sugestoes?|restricoes?|requisitos?|anterior(?:es)?|nesta conversa)\b",
        _normalize(current_user_content),
    ))
    if relevant_only and not current_candidates and not recall_requested:
        records = {key: item for key, item in records.items() if relevance(item) > 0}
        if not records:
            return ""

    ordered = sorted(
        records.values(),
        key=lambda item: (
            -relevance(item),
            priority.get(item.status, 9),
            0 if item.origin == "user" else 1,
            item.memory_key,
        ),
    )
    lines = [
        "CONTEXTO ESTRUTURADO DESTA CONVERSA",
        "ORIGEM=USUÁRIO: decisões e restrições explicitamente declaradas pelo usuário.",
        "ORIGEM=ALEXIA: sugestões apresentadas pela AlexIA; só são aprovadas por decisão explícita do usuário.",
        "Use como decisões registros CONFIRMED de origem USUÁRIO ou sugestões CONFIRMED com ATOR=USUÁRIO.",
        "Registros PENDING são propostas ainda não aprovadas; DEFERRED significa adiadas.",
        "Não atribua ao usuário sugestões registradas com origem ALEXIA.",
        "Não invente sugestões anteriores. Se não houver registro, diga que não há informação.",
        "Se uma mensagem recente do usuário corrigir uma informação, priorize a correção.",
    ]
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
        evidence_label = (
            f' | EVIDÊNCIA={source_label} | ATOR={source_actor}: "{excerpt}"'
            if excerpt else ""
        )
        record_line = (
            f"- [ORIGEM={origin_label} | {item.status.upper()} | {item.category}{evidence_label}] {item.content}"
        )
        current_size = sum(len(line) + 1 for line in lines)
        if current_size + len(record_line) + 1 > max_chars:
            continue
        lines.append(record_line)

    return "\n".join(lines)


def persist_memory_from_history(
    db: sqlite3.Connection,
    conversation_id: int,
    history: list[dict[str, Any]],
    current_user_message_id: int,
    current_user_content: str,
    current_assistant_message_id: int | None = None,
    current_assistant_content: str = "",
    *, incremental: bool = False,
) -> None:
    """Persist facts, suggestions, and explicit user decisions about known suggestions."""
    available_suggestions = _previous_suggestions(db, conversation_id) if incremental else {}
    for message in history:
        message_id = message.get("id")
        role = message.get("role")
        message_content = message.get("content", "")
        if role == "assistant":
            candidates = extract_assistant_suggestions(message_content)
            for candidate in candidates:
                available_suggestions[candidate.memory_key] = candidate
        elif role == "user":
            candidates = extract_user_memory_candidates(message_content)
            candidates.extend(
                extract_user_suggestion_decisions(message_content, available_suggestions)
            )
        else:
            continue
        for candidate in candidates:
            _upsert_candidate(db, conversation_id, message_id, candidate)

    current_candidates = extract_user_memory_candidates(current_user_content)
    current_candidates.extend(
        extract_user_suggestion_decisions(current_user_content, available_suggestions)
    )
    for candidate in current_candidates:
        _upsert_candidate(db, conversation_id, current_user_message_id, candidate)

    if current_assistant_message_id is not None and current_assistant_content:
        for candidate in extract_assistant_suggestions(current_assistant_content):
            _upsert_candidate(
                db,
                conversation_id,
                current_assistant_message_id,
                candidate,
            )


def verified_user_decisions(db, conversation_id, before):
    """Return only stored, conversation-scoped decisions backed by user text."""
    rows = db.execute(
        """SELECT cm.memory_key, m.content FROM conversation_memory cm
        JOIN messages m ON m.id=cm.source_message_id AND m.conversation_id=cm.conversation_id
        WHERE cm.conversation_id=? AND cm.origin='user' AND cm.status='confirmed'
          AND m.role='user' AND m.generation_status='completed' AND m.id<?""",
        (conversation_id, before),
    )
    return {
        row["memory_key"]: candidate.content
        for row in rows
        for candidate in extract_user_memory_candidates(row["content"])
        if candidate.memory_key == row["memory_key"] and candidate.status == "confirmed"
    }


def recorded_database_change(db, conversation_id, before, current):
    """Check distinct earlier confirmed database decisions with original evidence."""
    rows = db.execute(
        """SELECT DISTINCT m.content FROM conversation_memory_events e
        JOIN messages m ON m.id=e.source_message_id AND m.conversation_id=e.conversation_id
        WHERE e.conversation_id=? AND e.memory_key='technology.database'
          AND e.origin='user' AND e.status='confirmed' AND e.event_type='status_confirmed'
          AND m.role='user' AND m.generation_status='completed' AND m.id<?""",
        (conversation_id, before),
    )
    return any(candidate.memory_key == "technology.database"
               and candidate.status == "confirmed" and candidate.content != current
               for row in rows for candidate in extract_user_memory_candidates(row["content"]))
