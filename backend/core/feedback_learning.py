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

from backend.analysis.question_analyzer import analyze_question, is_non_youtube_channel_context


MAX_EVIDENCE_PER_LESSON = 100

CATEGORY_LESSONS = {
    "factual_accuracy": ("global.fact_verification",),
    "unverified_source": ("global.fact_verification",),
    "wrong_youtube_channel": ("youtube.channel_identity",),
    "off_topic": ("global.answer_relevance",),
    "too_long": ("global.concise_answers",),
    "repetitive": ("global.avoid_repetition",),
}

LESSON_CATALOG: dict[str, dict[str, str]] = {
    "style.concise": {"scope": "global", "instruction":
        "Prefira uma explicação mais concisa, preservando a precisão, os detalhes pedidos e as ressalvas necessárias."},
    "style.developed": {"scope": "global", "instruction":
        "Prefira uma explicação um pouco mais desenvolvida, com detalhes úteis, sem repetir ideias nem inventar informações."},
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
            "Em perguntas simples, responda de forma natural e direta, sem repetir a ideia "
            "ou acrescentar instruções não solicitadas. Preserve os detalhes pedidos e as "
            "ressalvas importantes."
        ),
    },
    "global.avoid_repetition": {
        "scope": "global",
        "instruction": (
            "Desenvolva a explicação sem repetir a mesma ideia em outras palavras. "
            "Preserve exemplos, razões e ressalvas que ajudem a entender."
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
    """Classifica o assunto sem confundir canais de atendimento/TV com YouTube."""
    text = _normalize(value)
    has_explicit_youtube = any(
        marker in text for marker in ("youtube", "youtu.be", "youtube.com")
    )
    is_non_youtube_channel = is_non_youtube_channel_context(text)
    # "Placa de vídeo" e vídeo em geral não identificam uma plataforma.
    # Exija o nome explícito ou sinais de uma consulta de canal.
    if has_explicit_youtube or (
        not is_non_youtube_channel
        and re.search(r"\b(?:canal|canais|handle|inscritos)\b", text)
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


def _reports_repetition(comment: str) -> bool:
    """Uma crítica à repetição não determina o tamanho desejado."""
    if re.search(
        r"\b(?:nao (?:ficou |foi |esta |e |era |achei |houve |teve )?"
        r"(?:muito |tao )?(?:repetitiv[ao]|repetiu|repeticoes|repeticao)|"
        r"sem repeticoes)\b", comment,
    ):
        return False
    return bool(re.search(
        r"\b(?:muito repetitiv[ao]|resposta (?:ficou |foi |esta )?repetitiva|"
        r"repetiu (?:a mesma (?:ideia|coisa|informacao)|o mesmo (?:ponto|assunto))|"
        r"repeticoes desnecessarias|evite (?:repetir|repeticoes)|nao repita)\b",
        comment,
    ))


def _asks_for_concision(comment: str) -> bool:
    """Reconhece pedidos de brevidade sem deduzi-los de um voto ou de uma repetição."""
    if re.search(
        r"\b(?:curt[ao] demais|muito curt[ao]|falt(?:a|ou) detalhes?|"
        r"nao (?:ficou |foi |esta |e |era |achei |quero |quero uma resposta )?"
        r"(?:muito |tao )?(?:long[ao]|extens[ao]|detalhad[ao]|curt[ao]))\b",
        comment,
    ):
        return False
    return bool(re.search(
        r"\b(?:muito (?:long[ao]|detalhad[ao])|resposta (?:extensa|longa demais)|"
        r"seja mais (?:diret[oa]|objetiv[ao])|sem enrolacao|detalhes desnecessarios|"
        r"(?:prefiro|quero|pedi) (?:uma )?resposta (?:mais )?curta)\b",
        comment,
    ))


def _has_criticism(text: str, terms: tuple[str, ...]) -> bool:
    """Reconhece críticas explícitas, não elogios que negam o erro.

    A negação é conservadora e limitada a construções comuns. Não tenta
    interpretar ironia, citações ou toda a gramática do português.
    """
    for term in terms:
        for match in re.finditer(r"\b" + re.escape(term) + r"\b", text):
            prefix = text[:match.start()]
            if re.search(
                r"\b(?:nao|nunca|jamais|sem)\s+"
                r"(?:(?:foi|ficou|esta|estava|e|era|houve|teve|tem|"
                r"apresentou|trouxe|continha|contem|cometeu|disse|indicou|"
                r"mostrou|escolheu|usou|informou|associou|repetiu|deu|"
                r"nenhum|nenhuma|qualquer|uma|um|o|a|os|as)\s+){0,4}$",
                prefix,
            ):
                continue
            return True
    return False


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

    # A pergunta define o assunto, mas não comprova o motivo da crítica.
    if topic == "youtube" and _has_criticism(evidence_text, (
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
    )):
        lessons.append("youtube.channel_identity")

    if correction or _is_explicit_correction(evidence):
        lessons.append("global.correction_reconciliation")

    if _has_criticism(evidence_text, (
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
    )):
        lessons.append("global.fact_verification")

    # A pergunta original não expressa o motivo do voto. Reclamar de uma
    # resposta curta demais também não é um pedido para encurtar as próximas.
    if _reports_repetition(evidence_text):
        lessons.append("global.avoid_repetition")
    if _asks_for_concision(evidence_text):
        lessons.append("global.concise_answers")

    if _has_criticism(evidence_text, (
            "nao respondeu",
            "fora do assunto",
            "assunto diferente",
            "nao tem relacao",
            "nao foi o que perguntei",
            "fugiu da pergunta",
    )):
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
    *,
    has_explanation: bool = False,
    preserve_existing: bool = False,
) -> None:
    """Guarda somente um sinal estruturado; nunca copia comentário ou texto da conversa."""
    db.execute(
        """
        INSERT INTO assistant_feedback_learning_signals(
            source_key, signal_type, topic, rating, category, has_explanation
        ) VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(source_key) DO UPDATE SET
            signal_type=excluded.signal_type,
            topic=excluded.topic,
            rating=excluded.rating,
            category=excluded.category,
            has_explanation=excluded.has_explanation,
            updated_at=datetime('now','localtime')
        WHERE ?=0
        """,
        (source_key, signal_type, topic, rating, category, int(has_explanation),
         int(preserve_existing)),
    )


def ensure_feedback_learning_schema(db: sqlite3.Connection) -> None:
    """Cria memória durável separada das conversas e migra os registros antigos."""
    had_durable_learning = db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' "
        "AND name='assistant_feedback_learning_signal_lessons'"
    ).fetchone() is not None
    db.executescript(
        """
        BEGIN IMMEDIATE;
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
            has_explanation INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
            updated_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
        );
        CREATE INDEX IF NOT EXISTS idx_feedback_learning_signals_topic
            ON assistant_feedback_learning_signals(signal_type, topic, rating);

        -- Apenas características de apresentação, sem texto de perguntas/respostas.
        CREATE TABLE IF NOT EXISTS assistant_feedback_style_samples (
            source_key TEXT PRIMARY KEY REFERENCES assistant_feedback_learning_signals(source_key) ON DELETE CASCADE,
            scope TEXT NOT NULL,
            band TEXT NOT NULL CHECK(band IN ('concise','developed'))
        );
        CREATE INDEX IF NOT EXISTS idx_feedback_style_scope
            ON assistant_feedback_style_samples(scope, band);

        CREATE TABLE IF NOT EXISTS assistant_feedback_learning_signal_lessons (
            source_key TEXT NOT NULL,
            lesson_key TEXT NOT NULL,
            explanation_support INTEGER NOT NULL DEFAULT 0,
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

    # Compatibilidade com bancos que possam ter sido abertos entre migrações.
    _ensure_learning_column(
        db, "assistant_feedback_learning_signals", "has_explanation",
        "INTEGER NOT NULL DEFAULT 0",
    )
    _ensure_learning_column(
        db, "assistant_feedback_learning_signal_lessons", "explanation_support",
        "INTEGER NOT NULL DEFAULT 0",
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
        SELECT id,conversation_id,assistant_message_id,rating,category,comment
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
            has_explanation=bool(str(feedback["comment"] or "").strip()),
            preserve_existing=True,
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
                "SELECT assistant_message_id,rating,category,comment FROM assistant_feedback WHERE id=?",
                (evidence["feedback_id"],),
            ).fetchone()
            _upsert_learning_signal(
                db,
                signal_key,
                "feedback",
                _scope_topic(str(evidence["scope"])),
                int(feedback["rating"]) if feedback else -1,
                str(feedback["category"] or "other") if feedback else "other",
                has_explanation=bool(str(feedback["comment"] or "").strip()) if feedback else False,
                preserve_existing=True,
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
                preserve_existing=True,
            )
        else:
            continue
        explanation_support = evidence["correction_message_id"] is not None
        if evidence["feedback_id"] is not None:
            if feedback is None:
                continue
            question_row = db.execute(
                """
                SELECT content FROM messages
                WHERE conversation_id=? AND role='user' AND id<?
                ORDER BY id DESC LIMIT 1
                """,
                (evidence["conversation_id"], feedback["assistant_message_id"]),
            ).fetchone()
            explanation = str(feedback["comment"] or "").strip()
            explanation_support = evidence["lesson_key"] in _classify_lessons(
                str(question_row["content"] if question_row else ""),
                explanation,
            )
            category_support = (
                not explanation
                and evidence["lesson_key"] in CATEGORY_LESSONS.get(feedback["category"], ())
            )
            if feedback["rating"] != -1 or not (explanation_support or category_support):
                # Evidência antiga incompatível não conta nem como apoio fraco.
                # Preservar o voto original e os contadores de aplicações.
                db.execute(
                    "DELETE FROM assistant_feedback_learning_signal_lessons "
                    "WHERE source_key=? AND lesson_key=?",
                    (signal_key, evidence["lesson_key"]),
                )
                continue
        db.execute(
            """
            INSERT INTO assistant_feedback_learning_signal_lessons(
                source_key, lesson_key, explanation_support
            ) VALUES (?, ?, ?)
            ON CONFLICT(source_key, lesson_key) DO UPDATE SET
                explanation_support=excluded.explanation_support
            """,
            (signal_key, evidence["lesson_key"], int(explanation_support)),
        )


    # Somente na primeira migração do esquema antigo é possível recuperar
    # orientações sem origem reconstruível. No esquema durável, uma regra
    # sem sinais pode ter sido revogada; seus contadores não a reativam.
    orphaned_lessons = [] if had_durable_learning else db.execute(
        """
        SELECT lesson.lesson_key,lesson.scope
        FROM assistant_feedback_lessons AS lesson
        WHERE NOT EXISTS (
            SELECT 1 FROM assistant_feedback_learning_signal_lessons AS link
            WHERE link.lesson_key=lesson.lesson_key
        )
        AND NOT EXISTS (
            SELECT 1 FROM assistant_feedback_learning_evidence AS evidence
            WHERE evidence.lesson_key=lesson.lesson_key
        )
        """
    ).fetchall()
    for lesson in orphaned_lessons:
        signal_key = f"legacy:{lesson['lesson_key']}"
        _upsert_learning_signal(
            db,
            signal_key,
            "explicit_correction",
            _scope_topic(str(lesson["scope"])),
            None,
            "migrated_legacy_lesson",
            has_explanation=True,
        )
        db.execute(
            """
            INSERT OR IGNORE INTO assistant_feedback_learning_signal_lessons(
                source_key,lesson_key,explanation_support
            ) VALUES (?,?,1)
            """,
            (signal_key, lesson["lesson_key"]),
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
    source_key: str,
    feedback_id: int | None = None,
    correction_message_id: int | None = None,
    explanation_support: bool = False,
) -> None:
    """Mantém prova temporária no chat e a orientação normalizada fora dele."""
    lesson = LESSON_CATALOG[lesson_key]
    db.execute(
        """
        INSERT INTO assistant_feedback_lessons(lesson_key, scope, instruction)
        VALUES (?, ?, ?)
        ON CONFLICT(lesson_key) DO UPDATE SET
            instruction=excluded.instruction,
            updated_at=datetime('now','localtime')
        """,
        (lesson_key, lesson["scope"], lesson["instruction"]),
    )

    existing_conversation_evidence = db.execute(
        """
        SELECT 1 FROM assistant_feedback_learning_evidence
        WHERE lesson_key=? AND conversation_id=? LIMIT 1
        """,
        (lesson_key, conversation_id),
    ).fetchone()
    already_linked = db.execute(
        "SELECT 1 FROM assistant_feedback_learning_signal_lessons "
        "WHERE source_key=? AND lesson_key=?", (source_key, lesson_key),
    ).fetchone()
    cursor = db.execute(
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
    if feedback_id is not None and not cursor.rowcount:
        db.execute(
            "UPDATE assistant_feedback_learning_evidence SET evidence_excerpt=? "
            "WHERE feedback_id=? AND lesson_key=?",
            ((evidence or "").strip()[:1000], feedback_id, lesson_key),
        )
    if cursor.rowcount and not existing_conversation_evidence and not already_linked:
        db.execute(
            """
            UPDATE assistant_feedback_lessons
            SET conversation_count=conversation_count+1,
                updated_at=datetime('now','localtime')
            WHERE lesson_key=?
            """,
            (lesson_key,),
        )

    db.execute(
        """
        INSERT INTO assistant_feedback_learning_signal_lessons(
            source_key, lesson_key, explanation_support
        ) VALUES (?, ?, ?)
        ON CONFLICT(source_key, lesson_key) DO UPDATE SET
            explanation_support=excluded.explanation_support
        """,
        (source_key, lesson_key, int(explanation_support)),
    )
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
                  SELECT 1 FROM assistant_feedback_learning_signal_lessons
                  WHERE lesson_key=?
              )
              AND application_count=0
            """,
            (lesson_key, lesson_key),
        )


def remove_feedback_learning_evidence(
    db: sqlite3.Connection,
    feedback_id: int,
    *,
    keep_keys: set[str] | None = None,
) -> None:
    """Retira somente orientações que a avaliação substituída não sustenta mais."""
    previous_keys = {
        row["lesson_key"]
        for row in db.execute(
            "SELECT lesson_key FROM assistant_feedback_learning_evidence "
            "WHERE feedback_id=?",
            (feedback_id,),
        ).fetchall()
    }
    previous_keys.update(
        row["lesson_key"]
        for row in db.execute(
            """
            SELECT lesson_key FROM assistant_feedback_learning_signal_lessons
            WHERE source_key=?
            """,
            (f"feedback:{feedback_id}",),
        ).fetchall()
    )
    removed_keys = previous_keys - (keep_keys or set())
    for lesson_key in removed_keys:
        db.execute(
            "DELETE FROM assistant_feedback_learning_evidence WHERE feedback_id=? AND lesson_key=?",
            (feedback_id, lesson_key),
        )
        db.execute(
            "DELETE FROM assistant_feedback_learning_signal_lessons WHERE source_key=? AND lesson_key=?",
            (f"feedback:{feedback_id}", lesson_key),
        )
    _remove_unused_lessons(db, removed_keys)


def _lesson_is_active(db: sqlite3.Connection, lesson_key: str) -> bool:
    result = db.execute(
        """
        SELECT COUNT(*) AS support_count,
               MAX(link.explanation_support) AS explanation_support,
               MAX(CASE WHEN signal.signal_type IN (
                   'explicit_correction'
               ) THEN 1 ELSE 0 END) AS trusted_behavior_signal
        FROM assistant_feedback_learning_signal_lessons AS link
        JOIN assistant_feedback_learning_signals AS signal
          ON signal.source_key=link.source_key
        WHERE link.lesson_key=?
        """,
        (lesson_key,),
    ).fetchone()
    return bool(
        result
        and (
            result["trusted_behavior_signal"]
            or result["explanation_support"]
            or (result["support_count"] or 0) >= 2
        )
    )


def record_feedback_learning(
    db: sqlite3.Connection,
    feedback_id: int,
    assistant_message_id: int,
    rating: int,
    comment: str = "",
    category: str = "other",
    *,
    learning_enabled: bool = True,
) -> list[str]:
    """
    Registra sinais positivos/negativos independentemente do chat.
    Só transforma sinais negativos fundamentados em orientações comportamentais.
    """
    assistant = db.execute(
        "SELECT conversation_id FROM messages WHERE id=? AND role='assistant'",
        (assistant_message_id,),
    ).fetchone()
    if assistant is None:
        return []

    question_row = db.execute(
        """
        SELECT content FROM messages
        WHERE conversation_id=? AND role='user' AND id<?
        ORDER BY id DESC LIMIT 1
        """,
        (assistant["conversation_id"], assistant_message_id),
    ).fetchone()
    question = str(question_row["content"] if question_row else "")
    topic = detect_feedback_topic(question)
    explanation = (comment or "").strip()[:1000]

    _upsert_learning_signal(
        db,
        f"feedback:{feedback_id}",
        "feedback",
        topic,
        rating,
        category,
        has_explanation=bool(explanation),
    )

    # Um voto positivo é preservado como sinal de satisfação. Sem motivo
    # explícito, não inferimos qual característica específica agradou.
    if not learning_enabled or rating != -1:
        remove_feedback_learning_evidence(db, feedback_id)
        return []

    selected_lessons = list(CATEGORY_LESSONS.get(category, ()))
    if not explanation and not selected_lessons:
        remove_feedback_learning_evidence(db, feedback_id)
        return []

    explained_lessons = _classify_lessons(question, explanation)
    explained_lesson_keys = set(explained_lessons)
    lesson_keys = [key for key in dict.fromkeys(selected_lessons + explained_lessons)
                   if not explanation or key in explained_lesson_keys]
    remove_feedback_learning_evidence(db, feedback_id, keep_keys=set(lesson_keys))
    source_key = f"feedback:{feedback_id}"
    stored_lesson_keys = []
    for lesson_key in lesson_keys:
        _store_evidence(
            db,
            lesson_key,
            assistant["conversation_id"],
            "negative_feedback",
            explanation,
            source_key=source_key,
            feedback_id=feedback_id,
            explanation_support=lesson_key in explained_lesson_keys,
        )
        stored_lesson_keys.append(lesson_key)

    # Categoria isolada pode ser um clique equivocado: só é aplicada após
    # repetição independente. Uma explicação explícita fornece contexto.
    return [
        lesson_key for lesson_key in stored_lesson_keys
        if _lesson_is_active(db, lesson_key)
    ]


def record_explicit_correction(
    db: sqlite3.Connection,
    conversation_id: int,
    correction_message_id: int,
    correction_text: str,
    history: list[dict[str, Any]],
) -> list[str]:
    """Registra correções como sinal para reavaliar, nunca como fato automático."""
    if not _is_explicit_correction(correction_text):
        return []
    if not history or history[-1].get("role") != "assistant":
        return []

    question = ""
    for item in reversed(history[:-1]):
        if item.get("role") == "user":
            question = str(item.get("content") or "")
            break

    lesson_keys = _classify_lessons(question, correction_text, correction=True)
    source_key = f"correction:{correction_message_id}"
    _upsert_learning_signal(
        db,
        source_key,
        "explicit_correction",
        detect_feedback_topic(question),
        None,
        "explicit_correction",
        has_explanation=True,
    )
    for lesson_key in lesson_keys:
        _store_evidence(
            db,
            lesson_key,
            conversation_id,
            "explicit_correction",
            correction_text,
            source_key=source_key,
            correction_message_id=correction_message_id,
            explanation_support=True,
        )
    return lesson_keys


def get_applicable_feedback_lessons(
    db: sqlite3.Connection,
    current_question: str,
    *, standalone_explanation: bool = False,
) -> list[dict[str, Any]]:
    """Retorna memória comportamental durável e métricas agregadas."""
    topic = detect_feedback_topic(current_question)
    rows = db.execute(
        """
        SELECT lesson.lesson_key, lesson.instruction, lesson.scope,
               COUNT(DISTINCT signal.source_key) AS evidence_count,
               lesson.conversation_count AS conversation_count,
               lesson.application_count AS application_count,
               lesson.positive_outcomes AS positive_outcomes,
               lesson.negative_outcomes AS negative_outcomes,
               MAX(signal.created_at) AS last_evidence_at,
               MAX(link.explanation_support) AS explanation_support,
               MAX(CASE WHEN signal.signal_type IN (
                   'explicit_correction'
               ) THEN 1 ELSE 0 END) AS trusted_behavior_signal
        FROM assistant_feedback_lessons AS lesson
        JOIN assistant_feedback_learning_signal_lessons AS link
          ON link.lesson_key=lesson.lesson_key
        JOIN assistant_feedback_learning_signals AS signal
          ON signal.source_key=link.source_key
        WHERE lesson.scope IN ('global', ?)
        GROUP BY lesson.lesson_key, lesson.instruction, lesson.scope,
                 lesson.conversation_count, lesson.application_count,
                 lesson.positive_outcomes, lesson.negative_outcomes
        HAVING MAX(link.explanation_support)=1
            OR MAX(CASE WHEN signal.signal_type IN (
                'explicit_correction'
            ) THEN 1 ELSE 0 END)=1
            OR COUNT(DISTINCT signal.source_key)>=2
        ORDER BY evidence_count DESC, last_evidence_at DESC
        LIMIT 8
        """,
        (topic,),
    ).fetchall()
    # A existência de histórico ou de uma referência à resposta anterior não
    # transforma uma nova pergunta em correção. Exija sinal na mensagem atual.
    if not _is_explicit_correction(current_question):
        rows = [row for row in rows if row["lesson_key"] != "global.correction_reconciliation"]
    return [dict(row) for row in rows]


def _style_scope(question: str, analysis=None) -> str | None:
    analysis = analysis or analyze_question(question)
    if (not analysis.standalone_explanation or analysis.requires_conversation_context
            or analysis.requires_web_search or analysis.requires_current_information):
        return None
    plain = _normalize(question).strip()
    if plain.startswith(("por que ", "porque ", "por qual motivo ")):
        kind = "cause"
    elif plain.startswith(("como funciona ", "como funcionam ")):
        kind = "mechanism"
    elif plain.startswith(("o que e ", "o que sao ", "o que significa ", "pra que serve ", "para que serve ")):
        kind = "definition"
    else:
        kind = "consequence"
    return f"{analysis.topic}:{kind}"


def record_style_vote(db: sqlite3.Connection, feedback_id: int, assistant_message_id: int,
                      *, enabled: bool, binary: bool) -> None:
    """Extrai somente um atributo observável. O voto continua sendo satisfação global."""
    key = f"feedback:{feedback_id}"
    db.execute("DELETE FROM assistant_feedback_style_samples WHERE source_key=?", (key,))
    if not enabled or not binary:
        return
    row = db.execute(
        "SELECT a.content, a.research_metadata, "
        "(SELECT q.content FROM messages q WHERE q.conversation_id=a.conversation_id "
        "AND q.role='user' AND q.id<a.id ORDER BY q.id DESC LIMIT 1) AS question "
        "FROM messages a WHERE a.id=? AND a.role='assistant'", (assistant_message_id,),
    ).fetchone()
    if not row or not row["question"] or row["research_metadata"]:
        return
    scope = _style_scope(row["question"])
    answer = row["content"]
    if not scope or len(answer) > 16000 or any(
        marker in answer for marker in ("```", "~~~", "SINAPSE ·", "Validação estática")
    ):
        return
    words = len(re.findall(r"\b\w+\b", answer))
    band = "concise" if 12 <= words <= 80 else "developed" if words >= 130 else None
    if band:
        db.execute(
            "INSERT INTO assistant_feedback_style_samples(source_key,scope,band) VALUES(?,?,?)",
            (key, scope, band),
        )


def _style_counts(db: sqlite3.Connection, scope: str) -> dict:
    # Janela recente por escopo; reavaliar permite mudar de preferência.
    rows = db.execute(
        """SELECT band, COUNT(*) AS total, SUM(rating=1) AS positive FROM (
               SELECT p.band, s.rating FROM assistant_feedback_style_samples p
               JOIN assistant_feedback_learning_signals s ON s.source_key=p.source_key
               WHERE p.scope=? AND s.rating IN (-1,1)
               ORDER BY s.updated_at DESC, p.source_key DESC LIMIT 100
           ) GROUP BY band""", (scope,),
    ).fetchall()
    return {row["band"]: (row["total"], row["positive"]) for row in rows}


def _preferred_band(counts: dict) -> str | None:
    # Limiares conservadores iniciais, não inferência causal nem teste estatístico.
    for preferred, other in (("concise", "developed"), ("developed", "concise")):
        n, positive = counts.get(preferred, (0, 0))
        m, other_positive = counts.get(other, (0, 0))
        if n >= 5 and m >= 5 and positive * 5 >= n * 4 and other_positive * 5 <= m * 2:
            return preferred
    return None


def get_style_preference(db: sqlite3.Connection, question: str, analysis=None) -> dict | None:
    scope = _style_scope(question, analysis)
    if not scope:
        return None
    band = _preferred_band(_style_counts(db, scope))
    if not band:
        return None
    key = f"style.{band}"
    return {"lesson_key": key, "instruction": LESSON_CATALOG[key]["instruction"]}


def get_style_summary(db: sqlite3.Connection) -> dict:
    scopes = [row[0] for row in db.execute("SELECT DISTINCT scope FROM assistant_feedback_style_samples ORDER BY scope")]
    patterns = []
    for scope in scopes:
        counts = _style_counts(db, scope)
        band = _preferred_band(counts)
        if band:
            patterns.append({"scope": scope, "band": band,
                             "samples": sum(n for n, _ in counts.values())})
    samples = db.execute("SELECT COUNT(*) FROM assistant_feedback_style_samples").fetchone()[0]
    applications = db.execute(
        "SELECT COALESCE(SUM(application_count),0) FROM assistant_feedback_lessons "
        "WHERE lesson_key IN ('style.concise','style.developed')"
    ).fetchone()[0]
    return {"samples": samples, "patterns": patterns, "applications": applications}


def record_feedback_learning_application(
    db: sqlite3.Connection,
    assistant_message_id: int,
    lesson_keys: list[str],
) -> None:
    """Registra aplicações e preserva seus totais fora das mensagens."""
    for lesson_key in dict.fromkeys(lesson_keys):
        if lesson_key not in LESSON_CATALOG:
            continue
        if lesson_key in {"style.concise", "style.developed"}:
            lesson = LESSON_CATALOG[lesson_key]
            db.execute(
                "INSERT OR IGNORE INTO assistant_feedback_lessons(lesson_key,scope,instruction) VALUES(?,?,?)",
                (lesson_key, lesson["scope"], lesson["instruction"]),
            )
        cursor = db.execute(
            """
            INSERT OR IGNORE INTO assistant_feedback_learning_applications(
                assistant_message_id, lesson_key
            ) VALUES (?, ?)
            """,
            (assistant_message_id, lesson_key),
        )
        if cursor.rowcount:
            db.execute(
                """
                UPDATE assistant_feedback_lessons
                SET application_count=application_count+1
                WHERE lesson_key=?
                """,
                (lesson_key,),
            )


def record_feedback_learning_outcome(
    db: sqlite3.Connection,
    feedback_id: int,
    assistant_message_id: int,
    rating: int,
    category: str = "other",
) -> int:
    """Atualiza o resultado sem contar novamente uma avaliação repetida."""
    applications = db.execute(
        """
        SELECT lesson_key,outcome_rating
        FROM assistant_feedback_learning_applications
        WHERE assistant_message_id=?
        """,
        (assistant_message_id,),
    ).fetchall()
    if not applications:
        return 0

    db.execute(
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

    for application in applications:
        previous_rating = application["outcome_rating"]
        if previous_rating == rating:
            continue
        if previous_rating == 1:
            db.execute(
                """
                UPDATE assistant_feedback_lessons
                SET positive_outcomes=MAX(0, positive_outcomes-1)
                WHERE lesson_key=?
                """,
                (application["lesson_key"],),
            )
        elif previous_rating == -1:
            db.execute(
                """
                UPDATE assistant_feedback_lessons
                SET negative_outcomes=MAX(0, negative_outcomes-1)
                WHERE lesson_key=?
                """,
                (application["lesson_key"],),
            )
        if rating == 1:
            db.execute(
                """
                UPDATE assistant_feedback_lessons
                SET positive_outcomes=positive_outcomes+1
                WHERE lesson_key=?
                """,
                (application["lesson_key"],),
            )
        elif rating == -1:
            db.execute(
                """
                UPDATE assistant_feedback_lessons
                SET negative_outcomes=negative_outcomes+1
                WHERE lesson_key=?
                """,
                (application["lesson_key"],),
            )
    return len(applications)


def build_feedback_context(
    db: sqlite3.Connection,
    current_question: str,
    applicable_lessons: list[dict[str, Any]] | None = None,
    *, standalone_explanation: bool = False,
) -> str:
    """Monta orientações e sinais subjetivos sem confundi-los com fatos verificados."""
    topic = detect_feedback_topic(current_question)
    rows = (
        applicable_lessons
        if applicable_lessons is not None
        else get_applicable_feedback_lessons(
            db, current_question, standalone_explanation=standalone_explanation
        )
    )

    sections: list[str] = []
    if standalone_explanation and rows:
        # A contagem de votos continua no painel. Só o texto normalizado
        # da orientação ensina ao modelo uma ação específica.
        sections.append("Orientações de resposta aprendidas:\n" + "\n".join(
            f"- {row['instruction']}" for row in rows
        ))
    elif rows:
        lines = [
            "ORIENTAÇÕES APRENDIDAS COM AVALIAÇÕES E CORREÇÕES ANTERIORES:",
            "Aplique somente as orientações pertinentes. Elas são sinais comportamentais, "
            "não fatos sobre o assunto nem substitutos para verificar fontes.",
        ]
        for row in rows:
            lines.append(
                f"- {row['instruction']} "
                f"(evidências: {row['evidence_count']}; conversas de origem: "
                f"{row['conversation_count']}; aplicações: {row['application_count']}; "
                f"avaliações posteriores: {row['positive_outcomes']} úteis / "
                f"{row['negative_outcomes']} não úteis)."
            )
        sections.append("\n".join(lines))

    rating_rows = db.execute(
        """
        SELECT rating,COUNT(*) AS total
        FROM assistant_feedback_learning_signals
        WHERE signal_type='feedback' AND topic=? AND rating IN (-1,1)
        GROUP BY rating
        """,
        (topic,),
    ).fetchall()
    positive = sum(row["total"] for row in rating_rows if row["rating"] == 1)
    negative = sum(row["total"] for row in rating_rows if row["rating"] == -1)

    if positive and not standalone_explanation:
        sections.append(
            "SINAL DE SATISFAÇÃO: o usuário marcou "
            f"{positive} resposta(s) deste assunto como útil. Isso indica satisfação "
            "subjetiva, mas não comprova correção factual nem revela, por si só, "
            "qual característica específica agradou."
        )
    if negative >= 2 and negative >= positive:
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
    """Apaga orientações, aplicações e correções; preserva avaliações agregadas."""
    db.execute("DELETE FROM assistant_feedback_style_samples")
    db.execute("DELETE FROM assistant_feedback_learning_applications")
    db.execute("DELETE FROM assistant_feedback_learning_evidence")
    db.execute("DELETE FROM assistant_feedback_learning_signal_lessons")
    db.execute(
        """
        DELETE FROM assistant_feedback_learning_signals
        WHERE signal_type!='feedback'
        """
    )
    db.execute("DELETE FROM assistant_feedback_lessons")


def get_feedback_learning_summary(db: sqlite3.Connection) -> dict[str, Any]:
    """Retorna métricas duráveis sem expor comentários ou trechos privados."""
    totals = db.execute(
        """
        SELECT COUNT(*) AS total,
               SUM(CASE WHEN rating=1 THEN 1 ELSE 0 END) AS positive,
               SUM(CASE WHEN rating=-1 THEN 1 ELSE 0 END) AS negative
        FROM assistant_feedback_learning_signals
        WHERE signal_type='feedback'
        """
    ).fetchone()
    lessons = db.execute(
        """
        SELECT lesson.lesson_key, lesson.scope, lesson.instruction,
               COUNT(DISTINCT signal.source_key) AS evidence_count,
               lesson.conversation_count AS conversation_count,
               lesson.application_count AS application_count,
               lesson.positive_outcomes AS positive_outcomes,
               lesson.negative_outcomes AS negative_outcomes,
               MAX(signal.created_at) AS last_evidence_at
        FROM assistant_feedback_lessons AS lesson
        JOIN assistant_feedback_learning_signal_lessons AS link
          ON link.lesson_key=lesson.lesson_key
        JOIN assistant_feedback_learning_signals AS signal
          ON signal.source_key=link.source_key
        GROUP BY lesson.lesson_key, lesson.scope, lesson.instruction,
                 lesson.conversation_count, lesson.application_count,
                 lesson.positive_outcomes, lesson.negative_outcomes
        HAVING MAX(link.explanation_support)=1
            OR MAX(CASE WHEN signal.signal_type IN (
                'explicit_correction'
            ) THEN 1 ELSE 0 END)=1
            OR COUNT(DISTINCT signal.source_key)>=2
        ORDER BY last_evidence_at DESC
        """
    ).fetchall()
    application_totals = db.execute(
        """
        SELECT COALESCE(SUM(application_count),0) AS total,
               COALESCE(SUM(positive_outcomes),0) AS positive,
               COALESCE(SUM(negative_outcomes),0) AS negative
        FROM assistant_feedback_lessons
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
            "rated": (application_totals["positive"] or 0)
                + (application_totals["negative"] or 0),
            "positive": application_totals["positive"] or 0,
            "negative": application_totals["negative"] or 0,
        },
        "lessons": [dict(row) for row in lessons],
    }
