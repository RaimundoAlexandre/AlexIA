"""Persistent, explicit user preferences shared across conversations."""

from __future__ import annotations

import re
import sqlite3
import unicodedata
from typing import Any

from backend.analysis.question_analyzer import QuestionAnalysis
from backend.analysis.dialogue_style import response_line_preference


MAX_PREFERENCE_LENGTH = 1200
_PREFERENCE_DECLARATION = re.compile(
    r"\bquero\s+estabelecer\s+(?:uma\s+)?prefer[eê]ncia\s*:\s*(?P<instruction>.+)$",
    re.IGNORECASE | re.DOTALL,
)


def ensure_user_preferences_schema(db: sqlite3.Connection) -> None:
    """Create the global preference table without changing existing records."""
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS user_preferences (
            preference_key TEXT PRIMARY KEY,
            scope TEXT NOT NULL,
            instruction TEXT NOT NULL,
            source_message_id INTEGER,
            status TEXT NOT NULL DEFAULT 'active'
                CHECK(status IN ('active', 'inactive')),
            created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
            updated_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
            FOREIGN KEY(source_message_id)
                REFERENCES messages(id) ON DELETE SET NULL
        );
        CREATE INDEX IF NOT EXISTS idx_user_preferences_scope_status
            ON user_preferences(scope, status);
        """
    )


def _normalize(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value or "")
    return "".join(
        char for char in decomposed if not unicodedata.combining(char)
    ).casefold()


def _preference_identity(instruction: str) -> tuple[str, str] | None:
    normalized = _normalize(instruction)
    if "youtube" in normalized and any(term in normalized for term in ("canal", "canais")):
        return "youtube.channel_response", "youtube_channel"
    if any(
        term in normalized
        for term in ("todas as respostas", "em qualquer assunto", "sempre responda")
    ):
        return "global.response_style", "global"
    if any(term in normalized for term in ("python", "javascript", "programacao")):
        return "programming.response", "programming"
    if any(term in normalized for term in ("ssd", "pendrive", "hardware", "windows")):
        return "technical_advice.response", "technical_advice"
    return None


def persist_explicit_user_preference(
    db: sqlite3.Connection,
    source_message_id: int,
    content: str,
) -> bool:
    """Store only preferences introduced with an explicit declaration marker."""
    if not isinstance(content, str):
        return False
    line_limit = response_line_preference(content)
    if line_limit:
        preference_key, scope = "global.response_length", "global"
        instruction = (f"Responda por padrão em no máximo {line_limit} linhas, com concisão, "
                       "salvo solicitação de mais detalhes ou necessidade de esclarecimento.")
    else:
        match = _PREFERENCE_DECLARATION.match(content.strip())
        if match is None:
            return False
        instruction = " ".join(match.group("instruction").split()).strip()
        if not instruction or len(instruction) > MAX_PREFERENCE_LENGTH:
            return False
        identity = _preference_identity(instruction)
        if identity is None:
            return False
        preference_key, scope = identity
    db.execute(
        """
        INSERT INTO user_preferences(
            preference_key, scope, instruction, source_message_id, status
        ) VALUES (?, ?, ?, ?, 'active')
        ON CONFLICT(preference_key) DO UPDATE SET
            scope=excluded.scope,
            instruction=excluded.instruction,
            source_message_id=excluded.source_message_id,
            status='active',
            updated_at=datetime('now','localtime')
        """,
        (preference_key, scope, instruction, source_message_id),
    )
    return True


def build_user_preferences_context(
    db: sqlite3.Connection,
    analysis: QuestionAnalysis,
    max_chars: int = 1800,
) -> str:
    """Retrieve only global or topic-matching preferences for this question."""
    scopes = ["global"]
    if analysis.preference_scope and analysis.preference_scope not in scopes:
        scopes.append(analysis.preference_scope)
    placeholders = ",".join("?" for _ in scopes)
    rows = db.execute(
        f"""
        SELECT preference_key, scope, instruction, source_message_id
        FROM user_preferences
        WHERE status='active' AND scope IN ({placeholders})
        ORDER BY (scope='global'), updated_at DESC, preference_key
        LIMIT 8
        """,
        scopes,
    ).fetchall()

    lines = [
        "PREFERÊNCIAS EXPLICITAMENTE DEFINIDAS PELO USUÁRIO",
        "Estas são instruções de preferência, não fatos sobre o assunto.",
        "Na elaboração da resposta, aplique as preferências pertinentes como instruções do usuário para formato e comportamento; não as cite sem necessidade.",
        "Não amplie o escopo: uma preferência não transforma uma afirmação em fato nem autoriza inventar informação.",
    ]
    preference_lines: list[str] = []
    current_size = len("\n".join(lines))
    for row in rows:
        source = (
            f"mensagem de origem #{row['source_message_id']}"
            if row["source_message_id"] is not None
            else "origem não disponível"
        )
        line = f"- [ESCOPO={row['scope']} | {source}] {row['instruction']}"
        if current_size + len(line) + 1 > max_chars:
            continue
        preference_lines.append(line)
        current_size += len(line) + 1

    return "\n".join(lines + preference_lines) if preference_lines else ""


def get_active_user_preferences(
    db: sqlite3.Connection,
) -> list[dict[str, Any]]:
    """Return active preference metadata for tests and local audit interfaces."""
    rows = db.execute(
        """
        SELECT preference_key, scope, instruction, source_message_id,
               created_at, updated_at
        FROM user_preferences
        WHERE status='active'
        ORDER BY updated_at DESC, preference_key
        """
    ).fetchall()
    return [dict(row) for row in rows]

def active_response_line_limit(db: sqlite3.Connection) -> int | None:
    row = db.execute(
        "SELECT instruction FROM user_preferences WHERE preference_key='global.response_length' AND status='active'"
    ).fetchone()
    match = re.search(r"no máximo (\d{1,2}) linhas", row[0]) if row else None
    return int(match[1]) if match and 1 <= int(match[1]) <= 20 else None
