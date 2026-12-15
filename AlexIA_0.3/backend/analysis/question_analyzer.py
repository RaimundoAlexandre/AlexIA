"""Lightweight question analysis without an additional model-generation call."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class QuestionAnalysis:
    intent: str
    topic: str
    requires_conversation_context: bool
    requires_current_information: bool
    preference_scope: str | None
    reasoning_mode: str
    guidance: tuple[str, ...]


def _normalize(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value or "")
    return "".join(
        char for char in decomposed if not unicodedata.combining(char)
    ).casefold()


def analyze_question(
    question: str,
    history: list[dict[str, Any]] | None = None,
) -> QuestionAnalysis:
    """Classify common request patterns and prepare bounded response guidance.

    This deterministic planner does not claim that the final answer has been
    independently checked. Unknown or ambiguous questions remain general.
    """
    raw_question = question if isinstance(question, str) else ""
    text = _normalize(raw_question)
    history_available = bool(history)

    is_preference_setting = bool(
        re.search(r"\bquero\s+estabelecer\s+(?:uma\s+)?preferencia\s*:", text)
    )
    is_youtube = (
        ("youtube" in text and any(term in text for term in ("canal", "canais", "video")))
        or (
            any(term in text for term in ("canal", "canais"))
            and any(term in text for term in ("conhece", "video", "youtube"))
        )
    )
    is_currency = any(
        term in text
        for term in (
            "cotacao do dolar",
            "dolar em relacao ao real",
            "real em relacao ao dolar",
            "quanto esta o dolar",
            "taxa de cambio",
            "cotacao cambial",
        )
    )
    is_current = is_currency or any(
        term in text
        for term in (
            "neste momento",
            "em tempo real",
            "agora",
            "hoje",
            "atualmente",
            "mais recente",
            "ultima cotacao",
            "preco atual",
        )
    )
    is_logic = any(
        term in text
        for term in (
            "todas as etiquetas estao erradas",
            "tres caixas",
            "raciocinio logico",
            "resolva passo a passo",
            "deduza",
            "problema de logica",
        )
    )
    is_programming = any(
        term in text
        for term in (
            "python",
            "javascript",
            "programacao",
            "programar",
            "codigo",
            "desenvolvimento de software",
        )
    )
    is_technical = any(
        term in text
        for term in (
            "ssd",
            "pendrive",
            "usb",
            "nvme",
            "ntfs",
            "exfat",
            "fat32",
            "hardware",
            "windows",
        )
    )
    is_identity = any(
        phrase in text
        for phrase in (
            "quem e voce",
            "qual e o seu objetivo",
            "qual modelo de inteligencia artificial",
            "quem desenvolveu a alexia",
        )
    )

    continuity_markers = (
        "considerando",
        "com base no que",
        "como mencionei",
        "que mencionei",
        "sobre isso",
        "e por que",
        "nesse caso",
        "aquela resposta",
        "na pergunta anterior",
    )
    is_continuity = history_available and any(
        marker in text for marker in continuity_markers
    )

    if is_preference_setting:
        intent = "preference_setting"
        topic = "user_preferences"
    elif is_youtube:
        intent = "knowledge_question"
        topic = "youtube_channel"
    elif is_currency:
        intent = "current_information_request"
        topic = "currency"
    elif is_current:
        intent = "current_information_request"
        topic = "current_information"
    elif is_logic:
        intent = "reasoning_problem"
        topic = "logic"
    elif is_programming:
        intent = "programming_help"
        topic = "programming"
    elif is_technical:
        intent = "continuity_follow_up" if is_continuity else "technical_advice"
        topic = "technical_advice"
    elif is_identity:
        intent = "identity_question"
        topic = "identity"
    elif is_continuity:
        intent = "continuity_follow_up"
        topic = "general"
    else:
        intent = "general_question"
        topic = "general"

    reasoning_markers = (
        "passo a passo",
        "raciocine",
        "raciocinio",
        "deduza",
        "calcule",
        "resolva o problema",
        "analise em etapas",
        "analise a causa",
        "investigue a falha",
        "depure",
        "depurar",
        "debug",
        "corrija o bug",
        "encontre o erro",
        "refatore",
        "otimize o codigo",
        "arquitetura do sistema",
        "planeje a implementacao",
        "verifique a consistencia",
        "varias etapas",
    )
    complex_programming_markers = (
        "erro",
        "bug",
        "depur",
        "debug",
        "refator",
        "otimiz",
        "arquitetura",
        "integrar",
        "concorrencia",
        "desempenho",
    )
    is_complex_programming = is_programming and any(
        marker in text for marker in complex_programming_markers
    )
    reasoning_mode = (
        "thinking"
        if is_logic
        or is_complex_programming
        or any(marker in text for marker in reasoning_markers)
        else "fast"
    )

    guidance: list[str] = [
        "Responda ao pedido efetivo, diferencie fatos confirmados de inferências e não invente detalhes."
    ]
    if topic == "youtube_channel":
        guidance.append(
            "Para perguntas sobre canais do YouTube, aplique as preferências recuperadas para esse assunto. Seja breve, explique o tema principal e apresente o link oficial somente quando puder identificá-lo com segurança. Identifique o criador apenas quando houver base confiável; se não tiver certeza, não suponha nem associe o canal a uma pessoa por semelhança de nome. Não invente endereços, criadores ou estatísticas e não acrescente detalhes não solicitados."
        )
    elif topic in ("currency", "current_information"):
        guidance.append(
            "A pergunta depende de informação atual. Consulte uma fonte atualizada somente se uma ferramenta de pesquisa estiver realmente disponível; informe fonte e horário quando consultados. Sem consulta, declare a limitação e não invente números, datas ou fontes."
        )
    elif topic == "logic":
        guidance.append(
            "Resolva a questão a partir das premissas. Verifique cada dedução contra todas as condições e confira se a conclusão atribui um conteúdo distinto a cada caixa antes de responder."
        )
    elif topic == "technical_advice":
        guidance.append(
            "Separe conector físico, padrão de comunicação, protocolo e desempenho do dispositivo. Evite generalizações e limites numéricos sem base; destaque dependências de modelo e compatibilidade. Em comparações técnicas diretas, responda de forma objetiva, em poucos blocos curtos, cobrindo somente os conceitos solicitados e sem acrescentar recomendações não pedidas."
        )
    elif topic == "programming":
        guidance.append(
            "Explique o código e as decisões técnicas com precisão. Não invente APIs, bibliotecas ou resultados de execução; diferencie código testado de código apenas proposto."
        )
    elif topic == "identity":
        guidance.append(
            "Diferencie a aplicação AlexIA, seu criador e o modelo-base; não atribua ao fornecedor do modelo a autoria da aplicação."
        )
    elif topic == "user_preferences":
        guidance.append(
            "Reconheça apenas a preferência explicitamente declarada. Não a transforme em uma regra mais ampla do que o usuário escreveu."
        )

    if is_continuity:
        guidance.append(
            "Use somente o contexto anterior pertinente para interpretar referências como 'considerando' ou 'como mencionei'; não repita perguntas já respondidas."
        )

    preference_scope = (
        topic
        if topic not in ("general", "user_preferences", "current_information")
        else None
    )
    return QuestionAnalysis(
        intent=intent,
        topic=topic,
        requires_conversation_context=is_continuity,
        requires_current_information=is_current,
        preference_scope=preference_scope,
        reasoning_mode=reasoning_mode,
        guidance=tuple(guidance),
    )


def select_relevant_history(
    history: list[dict[str, Any]] | None,
    analysis: QuestionAnalysis,
    max_turns: int = 2,
) -> list[dict[str, str]]:
    """Keep only same-topic history; preserve full turns for explicit follow-ups.

    A standalone question keeps at most the latest matching user statement,
    omitting the older assistant answer. Explicit follow-ups keep up to
    max_turns matching user/assistant turns. This reduces prompt prefill work
    without changing the persisted conversation history.
    """
    if not history:
        return []

    turns: list[list[dict[str, str]]] = []
    current_turn: list[dict[str, str]] = []

    for item in history:
        role = item.get("role")
        content = item.get("content", "")
        if role not in {"user", "assistant"} or not isinstance(content, str):
            continue
        if role == "user":
            if current_turn:
                turns.append(current_turn)
            current_turn = [{"role": "user", "content": content}]
        elif current_turn:
            current_turn.append({"role": "assistant", "content": content})

    if current_turn:
        turns.append(current_turn)

    matching_turns = [
        turn
        for turn in turns
        if analyze_question(turn[0]["content"]).topic == analysis.topic
    ]

    if analysis.requires_conversation_context:
        selected = matching_turns[-max(1, max_turns):]
        if not selected and turns:
            selected = turns[-1:]
        return [message for turn in selected for message in turn]

    if not matching_turns:
        return []

    # For an independent question, a prior user statement can supply relevant
    # constraints without forcing the model to reread a long earlier answer.
    return [dict(matching_turns[-1][0])]


def build_question_analysis_context(analysis: QuestionAnalysis) -> str:
    """Render a compact, explicit analysis plan for the language model."""
    lines = [
        "ANÁLISE DA PERGUNTA E PLANO DE RESPOSTA",
        f"INTENÇÃO={analysis.intent}",
        f"ASSUNTO={analysis.topic}",
        "MODO DE GERAÇÃO="
        + ("RACIOCÍNIO" if analysis.reasoning_mode == "thinking" else "RÁPIDO"),
        "CONTEXTO ANTERIOR="
        + ("NECESSÁRIO" if analysis.requires_conversation_context else "NÃO IDENTIFICADO COMO NECESSÁRIO"),
        "INFORMAÇÃO ATUALIZADA="
        + ("NECESSÁRIA" if analysis.requires_current_information else "NÃO EXIGIDA PELO CLASSIFICADOR"),
        "DIRETRIZES:",
    ]
    lines.extend(f"- {item}" for item in analysis.guidance)
    lines.append(
        "Esta análise é uma orientação de planejamento, não uma prova de que a resposta final esteja correta."
    )
    return "\n".join(lines)
