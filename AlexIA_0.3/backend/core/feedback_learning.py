"""Aprendizado global e auditável a partir de avaliações e correções explícitas.

O módulo não altera pesos do modelo nem transforma votos isolados em fatos.
Ele converte motivos reconhecíveis em orientações comportamentais controladas,
com escopo global ou por assunto, e mantém a evidência local no SQLite.
"""

from __future__ import annotations

import re
import sqlite3
import unicodedata
from typing import Any


MAX_EVIDENCE_PER_LESSON = 100

LESSON_CATALOG: dict[str, dict[str, str]] = {
    "global.fact_verification": {
        "scope": "global",
        "instruction": (
            "Ao apresentar fatos específicos, números, descrições, avaliações ou exemplos, "
            "confirme cada afirmação em evidências adequadas. Não invente dados, títulos, "
            "métricas, links ou fontes. Separe claramente o que foi confirmado, o que é "
            "incerto e o que não foi encontrado."
        ),
    },
    "youtube.channel_identity": {
        "scope": "youtube",
        "instruction": (
            "Em pesquisas de canais do YouTube, não escolha arbitrariamente entre canais "
            "homônimos: apresente candidatos e permita que o usuário identifique o correto. "
            "Trate URL, @handle e channel ID fornecidos pelo usuário como identificadores "
            "fortes. Confirme que cada vídeo pertence ao canal exato antes de atribuí-lo; "
            "não misture resultados de canais diferentes."
        ),
    },
    "global.correction_reconciliation": {
        "scope": "global",
        "instruction": (
            "Quando o usuário corrigir uma resposta, identifique a afirmação anterior que "
            "está em conflito, reavalie sua evidência e substitua ou retire a informação "
            "incorreta. Não apenas acrescente a correção à versão antiga, nem repita uma "
            "afirmação já contestada sem nova verificação."
        ),
    },
    "global.concise_answers": {
        "scope": "global",
        "instruction": (
            "Para perguntas simples, prefira uma resposta natural, direta e breve. Não "
            "transforme uma pergunta conversacional em relatório, nem acrescente estatísticas, "
            "listas ou detalhes que não foram solicitados."
        ),
    },
    "global.answer_relevance": {
        "scope": "global",
        "instruction": (
            "Responda à intenção da pergunta atual. Se não tiver informação suficiente, "
            "declare a limitação ou faça uma pergunta objetiva, em vez de preencher lacunas "
            "com conteúdo genérico ou não relacionado."
        ),
    },
}


def _normalize(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value or "")
    return "".join(
        char for char in decomposed if not unicodedata.combining(char)
    ).casefold()


def detect_feedback_topic(value: str) -> str:
    """Classifica apenas o assunto amplo necessário para aplicar regras pertinentes."""
    text = _normalize(value)
    if (
        "youtube" in text
        or "youtu.be" in text
        or "youtube.com" in text
        or re.search(r"\b(canal|handle|inscritos|video|videos)\b", text)
    ):
        return "youtube"
    if re.search(
        r"\b(python|javascript|typescript|programacao|programar|codigo|bug|api|"
        r"html|css|sql|fastapi|flask)\b",
        text,
    ):
        return "programming"
    if re.search(
        r"\b(computador|hardware|windows|gpu|placa de video|processador|software|"
        r"tecnologia|ssd|memoria ram)\b",
        text,
    ):
        return "technology"
    return "general"


def _is_explicit_correction(value: str) -> bool:
    text = _normalize(value)
    patterns = (
        r"\bna verdade\b",
        r"\bnao e (?:esse|essa|aquele|aquela|o|a)\b",
        r"\bnao era\b",
        r"\besta errad[oa]\b",
        r"\best[a]o incorret[oa]s?\b",
        r"\bcorrigindo\b",
        r"\bcorrecao\b",
        r"\bvoce errou\b",
        r"\bvc errou\b",
        r"\binsiste no erro\b",
        r"\bcontinua(?:ndo)? (?:com )?o erro\b",
        r"\bnao corrigiu\b",
        r"\bnao atualizou\b",
        r"\beu estava procurando\b",
        r"\bo link que te mandei\b",
        r"\bo canal do link\b",
        r"\bja te informei\b",
        r"\bja tinha informado\b",
        r"\bnao foi isso\b",
        r"\beu esperava\b",
        r"\bcompletamente errado\b",
    )
    return any(re.search(pattern, text) for pattern in patterns)


def _classify_lessons(
    question: str,
    evidence: str,
    *,
    correction: bool = False,
) -> list[str]:
    question_text = _normalize(question)
    evidence_text = _normalize(evidence)
    combined = f"{question_text} {evidence_text}"
    topic = detect_feedback_topic(combined)
    lessons: list[str] = []

    if topic == "youtube" and (
        correction
        or any(
            term in combined
            for term in (
                "canal errado",
                "outro canal",
                "canal diferente",
                "homonimo",
                "handle",
                "channel id",
                "video de outro",
                "videos de outro",
                "videos sao de outro canal",
                "link do canal",
                "canal esta errado",
                "canal esta errada",
                "canal incorreto",
                "canal incorreta",
                "canal correto",
                "canal certo",
                "canal do link",
            )
        )
    ):
        lessons.append("youtube.channel_identity")

    if correction or _is_explicit_correction(evidence):
        lessons.append("global.correction_reconciliation")

    if any(
        term in combined
        for term in (
            "informacao errada",
            "informacoes erradas",
            "dado errado",
            "dados errados",
            "inventou",
            "inventado",
            "inventada",
            "inventadas",
            "inventados",
            "informacao falsa",
            "informacoes falsas",
            "alucinacao",
            "sem fonte",
            "sem evidencia",
            "sem comprovacao",
            "fonte inexistente",
            "nao tem fonte",
            "nao verificou",
            "nao confirmou",
            "nao pesquisou",
            "sem verificar",
            "numero incorreto",
            "estatistica falsa",
            "afirmacao falsa",
        )
    ):
        lessons.append("global.fact_verification")

    if any(
        term in combined
        for term in (
            "muito longa",
            "muito longo",
            "resposta extensa",
            "resposta longa demais",
            "muito detalhada",
            "muito detalhado",
            "resposta curta",
            "seja mais direto",
            "seja mais objetiva",
            "seja mais objetivo",
            "sem enrolacao",
            "detalhes desnecessarios",
        )
    ):
        lessons.append("global.concise_answers")

    if any(
        term in combined
        for term in (
            "nao respondeu",
            "fora do assunto",
            "assunto diferente",
            "nao tem relacao",
            "nao foi o que perguntei",
            "fugiu da pergunta",
        )
    ):
        lessons.append("global.answer_relevance")

    # Uma correção explícita genérica continua sendo um sinal útil, mesmo quando
    # não há palavras suficientes para identificar um tipo de erro mais específico.
    if correction and not lessons:
        lessons.append("global.correction_reconciliation")

    return list(dict.fromkeys(lessons))


def _ensure_learning_column(
    db: sqlite3.Connection,
    table: str,
    column: str,
    declaration: str,
) -> bool:
    columns = {
        row["name"] if isinstance(row, sqlite3.Row) else row[1]
        for row in db.execute(f"PRAGMA table_info('{table}')")
    }
    if column in columns:
        return False
    db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {declaration}")
    return True


def _scope_topic(scope: str) -> str:
    if scope in {"youtube", "programming", "technology"}:
        return scope
    return "general"


def _upsert_learning_signal(
    db: sqlite3.Connection,
    source_key: str,
    signal_type: str,
    topic: str,
    rating: int | None,
    category: str,
) -> None:
    """Guarda somente um sinal estruturado; nunca copia comentário ou texto da conversa."""
    db.execute(
        """
        INSERT INTO assistant_feedback_learning_signals(
            source_key, signal_type, topic, rating, category
        ) VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(source_key) DO UPDATE SET
            signal_type=excluded.signal_type,
            topic=excluded.topic,
            rating=excluded.rating,
            category=excluded.category,
            updated_at=datetime('now','localtime')
        """,
        (source_key, signal_type, topic, rating, category),
    )


def ensure_feedback_learning_schema(db: sqlite3.Connection) -> None:
    """Cria memória durável separada das conversas e migra os registros antigos."""
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS assistant_feedback_lessons (
            lesson_key TEXT PRIMARY KEY,
            scope TEXT NOT NULL,
            instruction TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
            updated_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
            conversation_count INTEGER NOT NULL DEFAULT 0,
            application_count INTEGER NOT NULL DEFAULT 0,
            positive_outcomes INTEGER NOT NULL DEFAULT 0,
            negative_outcomes INTEGER NOT NULL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS assistant_feedback_learning_evidence (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            lesson_key TEXT NOT NULL,
            feedback_id INTEGER,
            correction_message_id INTEGER,
            conversation_id INTEGER NOT NULL,
            signal TEXT NOT NULL CHECK(
                signal IN ('negative_feedback', 'explicit_correction')
            ),
            evidence_excerpt TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
            FOREIGN KEY(lesson_key)
                REFERENCES assistant_feedback_lessons(lesson_key) ON DELETE CASCADE,
            FOREIGN KEY(feedback_id)
                REFERENCES assistant_feedback(id) ON DELETE CASCADE,
            FOREIGN KEY(correction_message_id)
                REFERENCES messages(id) ON DELETE CASCADE,
            FOREIGN KEY(conversation_id)
                REFERENCES conversations(id) ON DELETE CASCADE,
            CHECK(feedback_id IS NOT NULL OR correction_message_id IS NOT NULL)
        );

        CREATE UNIQUE INDEX IF NOT EXISTS idx_feedback_learning_feedback_lesson
            ON assistant_feedback_learning_evidence(feedback_id, lesson_key);
        CREATE UNIQUE INDEX IF NOT EXISTS idx_feedback_learning_correction_lesson
            ON assistant_feedback_learning_evidence(correction_message_id, lesson_key);
        CREATE INDEX IF NOT EXISTS idx_feedback_learning_lesson
            ON assistant_feedback_learning_evidence(lesson_key, created_at);

        CREATE TABLE IF NOT EXISTS assistant_feedback_learning_applications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            assistant_message_id INTEGER NOT NULL,
            lesson_key TEXT NOT NULL,
            applied_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
            outcome_feedback_id INTEGER,
            outcome_rating INTEGER CHECK(outcome_rating IN (-1, 1)),
            outcome_category TEXT NOT NULL DEFAULT 'other',
            outcome_at TEXT,
            UNIQUE(assistant_message_id, lesson_key),
            FOREIGN KEY(assistant_message_id)
                REFERENCES messages(id) ON DELETE CASCADE,
            FOREIGN KEY(outcome_feedback_id)
                REFERENCES assistant_feedback(id) ON DELETE SET NULL
        );
        CREATE INDEX IF NOT EXISTS idx_feedback_learning_applications_lesson
            ON assistant_feedback_learning_applications(lesson_key, applied_at);

        -- These two tables deliberately have no foreign key to conversations,
        -- messages, or raw feedback. They contain only normalized signals and
        -- behavior-rule references, so deleting a chat cannot erase learning.
        CREATE TABLE IF NOT EXISTS assistant_feedback_learning_signals (
            source_key TEXT PRIMARY KEY,
            signal_type TEXT NOT NULL CHECK(
                signal_type IN ('feedback', 'explicit_correction')
            ),
            topic TEXT NOT NULL,
            rating INTEGER CHECK(rating IN (-1, 1) OR rating IS NULL),
            category TEXT NOT NULL DEFAULT 'other',
            created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
            updated_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
        );
        CREATE INDEX IF NOT EXISTS idx_feedback_learning_signals_topic
            ON assistant_feedback_learning_signals(signal_type, topic, rating);

        CREATE TABLE IF NOT EXISTS assistant_feedback_learning_signal_lessons (
            source_key TEXT NOT NULL,
            lesson_key TEXT NOT NULL,
            PRIMARY KEY(source_key, lesson_key),
            FOREIGN KEY(source_key)
                REFERENCES assistant_feedback_learning_signals(source_key) ON DELETE CASCADE,
            FOREIGN KEY(lesson_key)
                REFERENCES assistant_feedback_lessons(lesson_key) ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS idx_feedback_learning_signal_lessons_lesson
            ON assistant_feedback_learning_signal_lessons(lesson_key, source_key);
        """
    )

    # Aditivo e idempotente: não recria nem apaga dados existentes.
    added_conversation_count = _ensure_learning_column(
        db, "assistant_feedback_lessons", "conversation_count",
        "INTEGER NOT NULL DEFAULT 0",
    )
    added_application_count = _ensure_learning_column(
        db, "assistant_feedback_lessons", "application_count",
        "INTEGER NOT NULL DEFAULT 0",
    )
    added_positive_outcomes = _ensure_learning_column(
        db, "assistant_feedback_lessons", "positive_outcomes",
        "INTEGER NOT NULL DEFAULT 0",
    )
    added_negative_outcomes = _ensure_learning_column(
        db, "assistant_feedback_lessons", "negative_outcomes",
        "INTEGER NOT NULL DEFAULT 0",
    )

    # Backfill de contadores antes de qualquer exclusão futura de conversas.
    if added_conversation_count:
        db.execute(
            """
            UPDATE assistant_feedback_lessons
            SET conversation_count=(
                SELECT COUNT(DISTINCT evidence.conversation_id)
                FROM assistant_feedback_learning_evidence AS evidence
                WHERE evidence.lesson_key=assistant_feedback_lessons.lesson_key
            )
            """
        )
    if added_application_count:
        db.execute(
            """
            UPDATE assistant_feedback_lessons
            SET application_count=(
                SELECT COUNT(*)
                FROM assistant_feedback_learning_applications AS application
                WHERE application.lesson_key=assistant_feedback_lessons.lesson_key
            )
            """
        )
    if added_positive_outcomes:
        db.execute(
            """
            UPDATE assistant_feedback_lessons
            SET positive_outcomes=(
                SELECT COUNT(*)
                FROM assistant_feedback_learning_applications AS application
                WHERE application.lesson_key=assistant_feedback_lessons.lesson_key
                  AND application.outcome_rating=1
            )
            """
        )
    if added_negative_outcomes:
        db.execute(
            """
            UPDATE assistant_feedback_lessons
            SET negative_outcomes=(
                SELECT COUNT(*)
                FROM assistant_feedback_learning_applications AS application
                WHERE application.lesson_key=assistant_feedback_lessons.lesson_key
                  AND application.outcome_rating=-1
            )
            """
        )

    # Migra todas as avaliações antigas, inclusive avaliações cujas conversas
    # já tenham sido apagadas. Quando a pergunta original não existe, usa "general".
    feedback_rows = db.execute(
        """
        SELECT id,conversation_id,assistant_message_id,rating,category
        FROM assistant_feedback
        """
    ).fetchall()
    for feedback in feedback_rows:
        question = db.execute(
            """
            SELECT content FROM messages
            WHERE conversation_id=? AND role='user' AND id<?
            ORDER BY id DESC LIMIT 1
            """,
            (feedback["conversation_id"], feedback["assistant_message_id"]),
        ).fetchone()
        topic = detect_feedback_topic(question["content"] if question else "")
        _upsert_learning_signal(
            db,
            f"feedback:{feedback['id']}",
            "feedback",
            topic,
            int(feedback["rating"]),
            str(feedback["category"] or "other"),
        )

    # Migra orientações já existentes para a estrutura independente. Apenas
    # chaves, categorias e contagens são preservadas; nenhum texto privado é copiado.
    legacy_rows = db.execute(
        """
        SELECT evidence.feedback_id,evidence.correction_message_id,
               evidence.conversation_id,evidence.signal,lesson.scope,lesson.lesson_key
        FROM assistant_feedback_learning_evidence AS evidence
        JOIN assistant_feedback_lessons AS lesson
          ON lesson.lesson_key=evidence.lesson_key
        """
    ).fetchall()
    for evidence in legacy_rows:
        if evidence["feedback_id"] is not None:
            signal_key = f"feedback:{evidence['feedback_id']}"
            feedback = db.execute(
                "SELECT rating,category FROM assistant_feedback WHERE id=?",
                (evidence["feedback_id"],),
            ).fetchone()
            _upsert_learning_signal(
                db,
                signal_key,
                "feedback",
                _scope_topic(str(evidence["scope"])),
                int(feedback["rating"]) if feedback else -1,
                str(feedback["category"] or "other") if feedback else "other",
            )
        elif evidence["correction_message_id"] is not None:
            signal_key = f"correction:{evidence['correction_message_id']}"
            _upsert_learning_signal(
                db,
                signal_key,
                "explicit_correction",
                _scope_topic(str(evidence["scope"])),
                None,
                "explicit_correction",
            )
        else:
            continue
        db.execute(
            """
            INSERT OR IGNORE INTO assistant_feedback_learning_signal_lessons(
                source_key, lesson_key
            ) VALUES (?, ?)
            """,
            (signal_key, evidence["lesson_key"]),
        )

    # Limpa avaliações órfãs anteriores à migração. O sinal anonimizado já foi
    # copiado para a memória durável; comentários e eventos brutos não ficam órfãos.
    db.execute(
        """
        DELETE FROM assistant_feedback
        WHERE conversation_id NOT IN (SELECT id FROM conversations)
        """
    )


def _store_evidence(
    db: sqlite3.Connection,
    lesson_key: str,
    conversation_id: int,
    signal: str,
    evidence: str,
    *,
    feedback_id: int | None = None,
    correction_message_id: int | None = None,
) -> None:
    lesson = LESSON_CATALOG[lesson_key]
    db.execute(
        """
        INSERT INTO assistant_feedback_lessons(lesson_key, scope, instruction)
        VALUES (?, ?, ?)
        ON CONFLICT(lesson_key) DO UPDATE SET
            updated_at=datetime('now','localtime')
        """,
        (lesson_key, lesson["scope"], lesson["instruction"]),
    )
    db.execute(
        """
        INSERT OR IGNORE INTO assistant_feedback_learning_evidence(
            lesson_key, feedback_id, correction_message_id, conversation_id,
            signal, evidence_excerpt
        ) VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            lesson_key,
            feedback_id,
            correction_message_id,
            conversation_id,
            signal,
            (evidence or "").strip()[:1000],
        ),
    )
    # O conjunto de evidências permanece pequeno e previsível no SSD/pendrive.
    db.execute(
        """
        DELETE FROM assistant_feedback_learning_evidence
        WHERE lesson_key=?
          AND id NOT IN (
              SELECT id FROM assistant_feedback_learning_evidence
              WHERE lesson_key=?
              ORDER BY created_at DESC, id DESC
              LIMIT ?
          )
        """,
        (lesson_key, lesson_key, MAX_EVIDENCE_PER_LESSON),
    )


def _remove_unused_lessons(db: sqlite3.Connection, lesson_keys: set[str]) -> None:
    for lesson_key in lesson_keys:
        db.execute(
            """
            DELETE FROM assistant_feedback_lessons
            WHERE lesson_key=?
              AND NOT EXISTS (
                  SELECT 1 FROM assistant_feedback_learning_evidence
                  WHERE lesson_key=?
              )
            """,
            (lesson_key, lesson_key),
        )


def remove_feedback_learning_evidence(
    db: sqlite3.Connection,
    feedback_id: int,
) -> None:
    """Remove lições ligadas a uma avaliação que deixou de sustentá-las."""
    previous_keys = {
        row["lesson_key"]
        for row in db.execute(
            "SELECT lesson_key FROM assistant_feedback_learning_evidence "
            "WHERE feedback_id=?",
            (feedback_id,),
        ).fetchall()
    }
    db.execute(
        "DELETE FROM assistant_feedback_learning_evidence WHERE feedback_id=?",
        (feedback_id,),
    )
    _remove_unused_lessons(db, previous_keys)


def record_feedback_learning(
    db: sqlite3.Connection,
    feedback_id: int,
    assistant_message_id: int,
    rating: int,
    comment: str = "",
    category: str = "other",
) -> list[str]:
    """Atualiza as lições derivadas do voto atual, sem contar votos repetidos."""
    remove_feedback_learning_evidence(db, feedback_id)

    explanation = (comment or "").strip()
    if rating != -1:
        return []

    category_lessons = {
        "factual_accuracy": ["global.fact_verification"],
        "unverified_source": ["global.fact_verification"],
        "wrong_youtube_channel": ["youtube.channel_identity"],
        "off_topic": ["global.answer_relevance"],
        "too_long": ["global.concise_answers"],
    }
    selected_lessons = category_lessons.get(category, [])
    if not explanation and not selected_lessons:
        return []

    assistant = db.execute(
        "SELECT conversation_id FROM messages WHERE id=? AND role='assistant'",
        (assistant_message_id,),
    ).fetchone()
    if assistant is None:
        return []

    question_row = db.execute(
        "SELECT content FROM messages "
        "WHERE conversation_id=? AND role='user' AND id<? "
        "ORDER BY id DESC LIMIT 1",
        (assistant["conversation_id"], assistant_message_id),
    ).fetchone()
    question = question_row["content"] if question_row else ""
    lesson_keys = list(dict.fromkeys(
        selected_lessons + _classify_lessons(question, explanation)
    ))

    for lesson_key in lesson_keys:
        _store_evidence(
            db,
            lesson_key,
            assistant["conversation_id"],
            "negative_feedback",
            explanation,
            feedback_id=feedback_id,
        )
    return lesson_keys


def record_explicit_correction(
    db: sqlite3.Connection,
    conversation_id: int,
    correction_message_id: int,
    correction_text: str,
    history: list[dict[str, Any]],
) -> list[str]:
    """Registra correções claras do usuário mesmo sem clique em Não útil."""
    if not _is_explicit_correction(correction_text):
        return []

    # A correção deve responder diretamente à última resposta. Não associe
    # um texto novo a uma resposta antiga se houve outra mensagem após ela.
    if not history or history[-1].get("role") != "assistant":
        return []
    assistant_index = len(history) - 1

    question = ""
    for item in reversed(history[:assistant_index]):
        if item.get("role") == "user":
            question = str(item.get("content") or "")
            break

    lesson_keys = _classify_lessons(
        question, correction_text, correction=True
    )
    for lesson_key in lesson_keys:
        _store_evidence(
            db,
            lesson_key,
            conversation_id,
            "explicit_correction",
            correction_text,
            correction_message_id=correction_message_id,
        )
    return lesson_keys


def get_applicable_feedback_lessons(
    db: sqlite3.Connection,
    current_question: str,
) -> list[dict[str, Any]]:
    """Retorna orientações pertinentes e métricas de uso/resultados anteriores."""
    topic = detect_feedback_topic(current_question)
    rows = db.execute(
        """
        SELECT lesson.lesson_key, lesson.instruction, lesson.scope,
               COUNT(evidence.id) AS evidence_count,
               COUNT(DISTINCT evidence.conversation_id) AS conversation_count,
               (
                   SELECT COUNT(*)
                   FROM assistant_feedback_learning_applications AS application
                   WHERE application.lesson_key=lesson.lesson_key
               ) AS application_count,
               (
                   SELECT COUNT(*)
                   FROM assistant_feedback_learning_applications AS application
                   WHERE application.lesson_key=lesson.lesson_key
                     AND application.outcome_rating=1
               ) AS positive_outcomes,
               (
                   SELECT COUNT(*)
                   FROM assistant_feedback_learning_applications AS application
                   WHERE application.lesson_key=lesson.lesson_key
                     AND application.outcome_rating=-1
               ) AS negative_outcomes
        FROM assistant_feedback_lessons AS lesson
        JOIN assistant_feedback_learning_evidence AS evidence
          ON evidence.lesson_key=lesson.lesson_key
        WHERE lesson.scope IN ('global', ?)
        GROUP BY lesson.lesson_key, lesson.instruction, lesson.scope
        ORDER BY evidence_count DESC, lesson.updated_at DESC
        LIMIT 8
        """,
        (topic,),
    ).fetchall()
    return [dict(row) for row in rows]


def record_feedback_learning_application(
    db: sqlite3.Connection,
    assistant_message_id: int,
    lesson_keys: list[str],
) -> None:
    """Registra quais orientações foram realmente incluídas na geração local."""
    for lesson_key in dict.fromkeys(lesson_keys):
        if lesson_key not in LESSON_CATALOG:
            continue
        db.execute(
            """
            INSERT OR IGNORE INTO assistant_feedback_learning_applications(
                assistant_message_id, lesson_key
            ) VALUES (?, ?)
            """,
            (assistant_message_id, lesson_key),
        )


def record_feedback_learning_outcome(
    db: sqlite3.Connection,
    feedback_id: int,
    assistant_message_id: int,
    rating: int,
    category: str = "other",
) -> int:
    """Liga a avaliação da resposta às orientações aplicadas naquela geração."""
    cursor = db.execute(
        """
        UPDATE assistant_feedback_learning_applications
        SET outcome_feedback_id=?,
            outcome_rating=?,
            outcome_category=?,
            outcome_at=datetime('now','localtime')
        WHERE assistant_message_id=?
        """,
        (feedback_id, rating, category, assistant_message_id),
    )
    return cursor.rowcount


def build_feedback_context(
    db: sqlite3.Connection,
    current_question: str,
    applicable_lessons: list[dict[str, Any]] | None = None,
) -> str:
    """Monta orientações globais/temáticas e sinais agregados para a próxima resposta."""
    topic = detect_feedback_topic(current_question)
    rows = (
        applicable_lessons
        if applicable_lessons is not None
        else get_applicable_feedback_lessons(db, current_question)
    )

    sections: list[str] = []
    if rows:
        lines = [
            "ORIENTAÇÕES APRENDIDAS COM AVALIAÇÕES E CORREÇÕES ANTERIORES:",
            "Aplique somente as orientações pertinentes. Elas são preferências de qualidade, "
            "não fatos sobre o assunto nem substitutos para verificar fontes.",
        ]
        for row in rows:
            lines.append(
                f"- {row['instruction']} "
                f"(evidências: {row['evidence_count']}; conversas: {row['conversation_count']}; "
                f"aplicações: {row['application_count']}; "
                f"avaliações posteriores: {row['positive_outcomes']} úteis / "
                f"{row['negative_outcomes']} não úteis)."
            )
        sections.append("\n".join(lines))

    rating_rows = db.execute(
        """
        SELECT feedback.rating,
               COALESCE((
                   SELECT message.content
                   FROM messages AS message
                   WHERE message.conversation_id=feedback.conversation_id
                     AND message.role='user'
                     AND message.id<feedback.assistant_message_id
                   ORDER BY message.id DESC LIMIT 1
               ), '') AS question
        FROM assistant_feedback AS feedback
        JOIN messages AS answer
          ON answer.id=feedback.assistant_message_id
         AND answer.role='assistant'
        """
    ).fetchall()
    positive = 0
    negative = 0
    for row in rating_rows:
        if detect_feedback_topic(row["question"]) != topic:
            continue
        if row["rating"] == -1:
            negative += 1
        elif row["rating"] == 1:
            positive += 1

    total = positive + negative
    if negative >= 2 and (negative >= positive or total >= 3):
        sections.append(
            "SINAL DE QUALIDADE DESTE ASSUNTO: avaliações anteriores incluem "
            f"{negative} resposta(s) marcada(s) como não útil e {positive} como útil. "
            "Isso é um alerta para redobrar a verificação e evitar repetir padrões "
            "questionados; não é prova de que a resposta atual esteja errada."
        )

    if not sections:
        return ""
    return (
        "APRENDIZADO LOCAL DA ALEXIA (compartilhado entre conversas):\n"
        + "\n\n".join(sections)
    )


def clear_feedback_learning(db: sqlite3.Connection) -> None:
    """Remove apenas as orientações derivadas; preserva votos e eventos originais."""
    db.execute("DELETE FROM assistant_feedback_learning_evidence")
    db.execute("DELETE FROM assistant_feedback_lessons")


def get_feedback_learning_summary(db: sqlite3.Connection) -> dict[str, Any]:
    """Retorna um resumo auditável, sem expor comentários ou trechos privados."""
    totals = db.execute(
        """
        SELECT COUNT(*) AS total,
               SUM(CASE WHEN feedback.rating=1 THEN 1 ELSE 0 END) AS positive,
               SUM(CASE WHEN feedback.rating=-1 THEN 1 ELSE 0 END) AS negative
        FROM assistant_feedback AS feedback
        JOIN messages AS answer
          ON answer.id=feedback.assistant_message_id
         AND answer.role='assistant'
        """
    ).fetchone()
    lessons = db.execute(
        """
        SELECT lesson.lesson_key, lesson.scope, lesson.instruction,
               COUNT(evidence.id) AS evidence_count,
               COUNT(DISTINCT evidence.conversation_id) AS conversation_count,
               (
                   SELECT COUNT(*)
                   FROM assistant_feedback_learning_applications AS application
                   WHERE application.lesson_key=lesson.lesson_key
               ) AS application_count,
               (
                   SELECT COUNT(*)
                   FROM assistant_feedback_learning_applications AS application
                   WHERE application.lesson_key=lesson.lesson_key
                     AND application.outcome_rating=1
               ) AS positive_outcomes,
               (
                   SELECT COUNT(*)
                   FROM assistant_feedback_learning_applications AS application
                   WHERE application.lesson_key=lesson.lesson_key
                     AND application.outcome_rating=-1
               ) AS negative_outcomes,
               MAX(evidence.created_at) AS last_evidence_at
        FROM assistant_feedback_lessons AS lesson
        JOIN assistant_feedback_learning_evidence AS evidence
          ON evidence.lesson_key=lesson.lesson_key
        GROUP BY lesson.lesson_key, lesson.scope, lesson.instruction
        ORDER BY last_evidence_at DESC
        """
    ).fetchall()
    application_totals = db.execute(
        """
        SELECT COUNT(*) AS total,
               SUM(CASE WHEN outcome_rating=1 THEN 1 ELSE 0 END) AS positive,
               SUM(CASE WHEN outcome_rating=-1 THEN 1 ELSE 0 END) AS negative
        FROM assistant_feedback_learning_applications
        """
    ).fetchone()
    return {
        "feedback": {
            "total": totals["total"] or 0,
            "positive": totals["positive"] or 0,
            "negative": totals["negative"] or 0,
        },
        "applications": {
            "total": application_totals["total"] or 0,
            "rated": (application_totals["positive"] or 0) + (application_totals["negative"] or 0),
            "positive": application_totals["positive"] or 0,
            "negative": application_totals["negative"] or 0,
        },
        "lessons": [dict(row) for row in lessons],
    }
