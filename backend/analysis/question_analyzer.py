"""Lightweight question analysis without an additional model-generation call."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Any

from backend.analysis.conversation_requests import local_intent, python_builtin_case_reply
from backend.analysis.music_requests import music_request
from backend.memory.message_retrieval import history_request
from backend.analysis.known_sites import SUMMARY, company_site, site_target
from backend.analysis.dialogue_style import brief_request, recent_brief_request, method_followup, subject_history
from backend.analysis.dialogue_style import response_line_preference
from backend.analysis.research_intent import geographic_clarification, beach_correction, information_request, current_information_request, request_frame, historical_detail_request, public_place_fact_request, public_profile_request, contextual_place_query, place_summary_request
from backend.analysis.display_artifact import display_reply
from backend.analysis.text_formatting import color_followup_anchor, color_followup_candidate, chat_color_reply
from backend.analysis.text_art import (
    parse_drawing, colored_shape_table, is_text_art_request, drawing_revision_anchor,
    drawing_change_candidate, editable_drawing, has_drawing_revision_context,
)


@dataclass(frozen=True)
class QuestionAnalysis:
    intent: str
    topic: str
    requires_conversation_context: bool
    requires_current_information: bool
    requires_web_search: bool
    explicit_search_requested: bool
    preference_scope: str | None
    reasoning_mode: str
    guidance: tuple[str, ...]
    standalone_explanation: bool = False
    external_search_prohibited: bool = False
    clock_date_offset: int = 0
    clock_date_words: bool = False
    requires_factual_evidence: bool = False
    public_place_query: str | None = None


def _normalize(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value or "")
    return "".join(
        char for char in decomposed if not unicodedata.combining(char)
    ).casefold()


_CONTINUITY_MARKERS = (
    "considerando",
    "com base no que",
    "como mencionei",
    "que mencionei",
    "sobre isso",
    "e por que",
    "nesse caso",
    "aquela resposta",
    "na pergunta anterior",
    "nesse cenario",
    "nessa situacao",
    "pode explicar melhor",
    "explica melhor",
    "como assim",
    "e se",
    "mas e",
    "entao",
    "essa parte",
    "qual deles",
    "qual dessas",
    "e depois",
    "e quanto",
    "por que isso",
    "como isso",
    "como funciona isso",
    "o que significa isso",
)
_CONTINUITY = re.compile(r"\b(?:" + "|".join(map(re.escape, _CONTINUITY_MARKERS)) + r")\b")


# Sinais linguísticos fracos: preservam contexto para o modelo, não autorizam
# uma ação nem determinam o significado do pronome.
_REFERENCE_SIGNAL = re.compile(
    r"\b(?:iss[oa]|isto|aquilo|ess[ae]s?|est[ae]s?|aquele|aquela|"
    r"el[ae]s?|del[ae]s?|nel[ae]s?|anteriores?|mesm[oa]s?)\b"
)
# Uma comparação autocontida pode igualar uma condição de dois objetos
# explicitamente nomeados. Nesse caso "mesmo" não aponta para outro turno.
_SHARED_COMPARISON_CONDITION = re.compile(
    r"\b(?:mais|menos)\s+[^,;?!\n]{1,60}?\s+(?:do )?que\s+"
    r"(?:o|a|os|as|um|uma|uns|umas)\s+(?!(?:outros?|outras?|mesm[oa]s?|"
    r"anteriores?|primeir[oa]s?|segund[oa]s?)\b)[^,;?!\n]{1,80}?\s+"
    r"(?:no|na|nos|nas|com (?:o|a|os|as)|em (?:um|uma))\s+"
    r"(?P<same>mesm[oa]s?)\s+\w+"
)


def _has_reference_signal(text: str) -> bool:
    comparison = (
        _SHARED_COMPARISON_CONDITION.search(text)
        if re.match(r"^(?:por que|porque|por qual motivo) (?:o|a|os|as|um|uma|uns|umas) "
                    r"(?!(?:outros?|outras?|mesm[oa]s?|anteriores?|primeir[oa]s?|segund[oa]s?)\b)\w+", text)
        else None
    )
    shared = comparison.span("same") if comparison else None
    return any(match.span() != shared for match in _REFERENCE_SIGNAL.finditer(text))


_ELLIPTICAL_START = re.compile(r"^\s*(?:e\s+|que tal\b|agora\s*[,;:]?\s+(?:o|a|os|as|um|uma|em)\b)")


# Apenas uma orientação de redação. Não limita a saída nem substitui pedidos
# de formato, tarefas compostas ou consultas que precisam de mais contexto.
_CUSTOM_EXPLANATION = re.compile(
    r"\b(?:detalh\w*|aprofund\w*|exemplos?|analogias?|passo a passo|etapas?|"
    r"complet[oa]|compar\w*|tabela|lista|topicos|frases?|palavras?|linhas?|"
    r"tecnicamente|tecnic[oa]s?|transcreva|literal\w*|repita|reescreva|traduza|"
    r"apenas|somente|so|sem|formato|inclua|cite|explique|descreva|mostre|"
    r"vantagens|desvantagens|excecoes|cuidados|riscos|procedimento|"
    r"e (?:como|o que|por que|qual|quando|onde|quais|se))\b"
)


def _explanation_guidance(text: str) -> str:
    text = text.strip()
    if (len(text) > 200 or any(ch in text for ch in ("\n", "`", "#", ":", ";"))
            or "?" in text.rstrip("?") or _CUSTOM_EXPLANATION.search(text)):
        return ""
    # Uma breve declaração de situação seguida de uma pergunta causal
    # com sujeito explícito ou sobre mecanismo nomeado continua autocontida.
    # Não separe pedidos compostos nem perguntas com sujeito elíptico.
    intro = re.fullmatch(
        r"(?:tenho|comprei|possuo|estou (?:estudando|usando)) [^.!?]{1,95}\.\s+"
        r"((?:por que|por qual motivo) (?:(?:o|a|os|as|um|uma) \w+|\w+s) \w+[^?]*"
        r"|como funciona[m]? (?:o|a|os|as|um|uma) \w+[^?]*)\?",
        text,
    )
    if intro:
        text = intro.group(1)
    if text.startswith(("se ", "o que acontece se ", "o que acontece quando ")) or " se eu " in text:
        focus = ("Comece pela consequência. Se couber, diga sim ou não e explique por quê. "
                 "Evite instruções não pedidas.")
    elif text.startswith(("por que ", "porque ", "por qual motivo ")):
        focus = "Ligue a causa ao efeito em ordem simples, explicando o processo real."
    elif text.startswith(("o que e ", "o que sao ", "o que significa ", "pra que serve ", "para que serve ")):
        focus = "Explique o significado em linguagem comum, sem perder a precisão."
    elif text.startswith(("como funciona ", "como funcionam ")):
        focus = "Explique como funciona pelo mecanismo real e pelas condições relevantes, sem detalhes periféricos."
    else:
        return ""
    return (
        f"{focus} Desenvolva a ideia sem repetir a conclusão. "
        "Cada frase deve esclarecer algo novo. Preserve os detalhes úteis."
    )


def declared_project_name(question: str) -> str | None:
    """Nome declarado pelo usuário, não uma hipótese nem uma consulta pública."""
    first = question.strip().splitlines()[0] if question.strip() else ""
    first = re.split(r"[.;]", first, maxsplit=1)[0].strip()
    if "?" in question:
        return None
    # Uma segunda declaração técnica não é parte do nome próprio.
    first = re.split(
        r"\s+e\s+(?:usa|utiliza|usara|utilizara|foi desenvolvido|sera desenvolvido)\b",
        first, maxsplit=1, flags=re.IGNORECASE,
    )[0].strip()
    name = r"([\w][\w-]*(?: [\w][\w-]*){0,3})"
    match = re.fullmatch(
        r"(?:para este teste fict[ií]cio,\s*)?(?:meu|nosso|o) projeto(?: fict[ií]cio)? se chama " + name,
        first, re.IGNORECASE,
    ) or re.fullmatch(
        r"(?:corrigindo(?: uma informa[cç][aã]o)?:\s*)?o nome do (?:meu |nosso )?projeto(?: fict[ií]cio)? "
        r"agora [eé] " + name + r",\s*n[aã]o " + name, first, re.IGNORECASE,
    )
    if not match:
        return None
    value = match.group(1)
    if len(value) > 80 or re.search(r"\b(?:talvez|poderia|seria|ou|se)\b", _normalize(value)):
        return None
    return value


def is_local_storage_question(question: str) -> bool:
    text = " ".join(_normalize(question).split()).strip(" ?!.")
    return bool(re.fullmatch(
        r"(?:(?:voce|vc) consegue confirmar |(?:voce|vc) sabe )?"
        r"(?:em qual|em que) tipo de (?:dispositivo de )?armazenamento "
        r"(?:(?:a alexia|voce|vc) )?esta instalada(?: atualmente| agora)?", text
    ))


def is_self_identity_question(question: str) -> bool:
    text = " ".join(_normalize(question).split()).strip(" ?!.")
    return bool(re.fullmatch(
        r"(?:quem criou voce|quem te criou|quem criou a alexia)"
        r"(?: e qual (?:e )?a diferenca entre a alexia e o modelo qwen)?", text
    ))


def is_research_audit_question(question: str) -> bool:
    """Consulta retrospectiva de proveniência, não um novo pedido de pesquisa."""
    text = " ".join(_normalize(question).split()).strip(" ?!.")
    return bool(
        re.search(r"\b(?:respostas? anteriores?|perguntas? anteriores?|nesta conversa)\b", text)
        and re.search(r"\b(?:pesquisa externa|pesquisas externas|pesquisa na internet|"
                      r"fontes (?:realmente )?(?:consultadas|utilizadas)|"
                      r"consultou (?:as |essas )?fontes)\b", text)
        and re.search(r"\b(?:quais|qual|realmente|foram obtidas|consultou|vieram)\b", text)
        and not re.search(r"\b(?:pesquise|busque|procure|consulte agora)\b", text)
    )


def is_source_research_correction(question: str) -> bool:
    """Explicit request to supply missing evidence, not merely ask provenance."""
    text = " ".join(_normalize(question).split()).strip(" ?!.")
    return bool(re.fullmatch(
        r"(?:na verdade[, ]+)?(?:(?:voce|vc) (?:e que )?)?"
        r"(?:tem que|precisa|deve) (?:me )?(?:apresentar|mostrar|fornecer|citar) "
        r"(?:as? )?fontes?(?:[, ]+(?:exatamente )?como (?:voce |vc )?fez com .{1,80})?",
        text,
    ))


def is_source_followup_question(question: str) -> bool:
    """Requests for provenance of an answer, not a new topical search."""
    text = " ".join(_normalize(question).split()).strip(" ?!.")
    if re.search(r"\b(?:pesquise|busque|procure|consulte agora)\b", text):
        return False
    text = re.sub(r"^(?:e |mais uma coisa[, :]*)", "", text, count=1)
    if re.fullmatch(
        r"(?:quais? (?:foram|sao|e|foi) (?:a |as )?fontes?|"
        r"(?:me )?(?:mostre|mande|envie|passe|cite) (?:os links d[ae]s? |as? )?fontes?|"
        r"(?:e )?as fontes|cade (?:a |as )?fontes?)"
        r"(?: (?:que (?:voce|vc) (?:consultou|usou|utilizou)|consultadas|utilizadas|"
        r"da (?:ultima )?resposta|da informacao|das informacoes|dos fatos))?(?:,? (?:pf|por favor))?", text
    ):
        return True
    if re.fullmatch(
        r"de onde (?:(?:voce|vc) )?(?:tirou|obteve|retirou) "
        r"(?:essas|estas|as) (?:informacoes|dados|fatos)(?:,? (?:pf|por favor))?", text
    ):
        return True
    if is_source_research_correction(question):
        return True
    return bool(re.match(
        r"^(?:(?:faltou|faltaram|(?:ainda )?(?:nao|n) vi) (?:a |as )?fontes?"
        r"|(?:essas|estas) informacoes precisam d[ae]s? fontes?)"
        r"(?: (?:das informacoes|dos fatos|da resposta|consultadas|utilizadas))"
        r"(?:$|[ ,.:;])", text
    ))


def is_non_youtube_channel_context(text: str) -> bool:
    """Identifica sentidos não relacionados à plataforma; não decide casos ambíguos."""
    return bool(re.search(
        r"\b(?:canal|canais)\s+(?:(?:de|do|da|dos|das)\s+)?"
        r"(?:atendimento|suporte|vendas|comunicacao|tv|televisao|memoria|audio|radio|rede|usb|"
        r"drenagem|irrigacao|navegacao|esgoto|hidraulico|panama|suez|mancha|"
        r"parto|dentario|radicular|auditivo|vertebral|ionico|i2c)\b",
        _normalize(text),
    ))


# Closed grammar for civil time: no location, event, code or compound task
# may be swallowed by these patterns. Courtesy is removed only at the edges.
_CLOCK_DAY_OFFSETS = {"hoje": 0, "amanha": 1, "ontem": -1}
_CLOCK_DAY = re.compile(
    r"(?:e )?(?:(?:que|qe) dia|qua{1,2}l (?:e )?(?:o )?dia) (?:e )?"
    r"(?P<day>hoje|amanha|ontem)"
)
_CLOCK_DATE = re.compile(
    r"(?:e )?(?:qua{1,2}l (?:e )?(?:a )?|me referi a )?data"
    r"(?: de (?P<day>hoje|amanha|ontem)| atual)"
)
_CLOCK_DATE_FOLLOWUP = re.compile(r"(?:e )?(?:qua{1,2}l (?:e )?a |a )data")
_CLOCK_DATE_BARE = re.compile(r"qua{1,2}l (?:e )?a data")


def _clock_text(text: str) -> str:
    text = " ".join(text.split()).strip("?! .")
    text = re.sub(r"^(?:por favor,?|me ajuda:|tenho uma duvida:|pfv?,?)\s+", "", text)
    return re.sub(
        r"(?:[, ]+\s*(?:por favor|pfv?|obrigad[oa])|\s*\(se puder\))$", "", text
    ).rstrip(" ,")


def _explicit_clock_date(text: str) -> tuple[int, bool] | None:
    if re.fullmatch(r"(?:e )?em que dia estamos(?: hoje)?", text):
        return 0, True
    day = _CLOCK_DAY.fullmatch(text)
    if day:
        return _CLOCK_DAY_OFFSETS[day.group("day")], True
    date = _CLOCK_DATE.fullmatch(text)
    if date:
        return _CLOCK_DAY_OFFSETS[date.group("day") or "hoje"], False
    return None


def _clock_date_request(text: str, history: list[dict[str, Any]] | None) -> tuple[int, bool] | None:
    explicit = _explicit_clock_date(text)
    if explicit is not None:
        return explicit
    if not history and _CLOCK_DATE_BARE.fullmatch(text):
        return 0, False
    # A bare follow-up refers only to an adjacent, completed date exchange.
    # Do not recover dates across a topic change or from another conversation.
    if _CLOCK_DATE_FOLLOWUP.fullmatch(text):
        recent = history or []
        for i in range(len(recent) - 1, 0, -2):
            if recent[i].get("role") != "assistant" or recent[i - 1].get("role") != "user":
                break
            prior = _clock_text(_normalize(recent[i - 1].get("content", "")))
            anchor = _explicit_clock_date(prior)
            if anchor is not None:
                return anchor[0], False
            if i == 1 and _CLOCK_DATE_BARE.fullmatch(prior):
                return 0, False
            if not _CLOCK_DATE_FOLLOWUP.fullmatch(prior):
                break
    return None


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
    project_name = declared_project_name(raw_question)
    own_identity = is_self_identity_question(raw_question)
    own_storage = is_local_storage_question(raw_question)
    # O nome do próprio projeto é uma decisão do usuário, não um fato público.
    own_project_name_query = bool(re.fullmatch(
        r"\s*(?:qual|como)\s+(?:e\s+)?(?:o\s+)?(?:nome(?: atualizado)? (?:do|de) (?:meu|nosso) projeto|"
        r"(?:meu|nosso) projeto se chama)(?: ficticio)?(?: agora| atualmente)?\s*[?!.]*",
        text,
    ))

    # Uma saudação isolada é uma interação social independente. Exigir a
    # mensagem inteira evita capturar uma saudação seguida de outra tarefa.
    if re.fullmatch(
        r"\s*(?:oi{1,3}|ola{1,3}|opa{1,3}|bom\s+dia{1,3}|boa\s+tarde{1,3}|boa\s+noite{1,3})"
        r"(?:[,! .]+(?:alexia|bom\s+dia|boa\s+tarde|boa\s+noite))?"
        r"\s*[?!.]*\s*", text
    ):
        return QuestionAnalysis(
            intent="greeting",
            topic="social",
            requires_conversation_context=False,
            requires_current_information=False,
            requires_web_search=False,
            explicit_search_requested=False,
            preference_scope=None,
            reasoning_mode="fast",
            guidance=("Retribua apenas a saudação de modo natural e breve. "
                      "Não retome assuntos anteriores sem solicitação.",),
        )

    if place_summary_request(raw_question):
        denied = bool(re.search(r"\b(?:sem (?:pesquisar|pesquisa|internet)|nao (?:pesquise|busque|consulte))\b", text))
        return QuestionAnalysis(
            intent="place_summary", topic="general",
            requires_conversation_context=True, requires_current_information=False,
            requires_web_search=not denied, explicit_search_requested=False,
            preference_scope=None, reasoning_mode="fast",
            guidance=("Use somente os municípios mencionados pelo usuário e suas evidências. "
                      "Resuma em um parágrafo curto por município, com referências inline."),
            external_search_prohibited=denied, requires_factual_evidence=True,
        )

    if re.fullmatch(
        r"(?:(?:vc|voce) )?(?:tem (?:mesmo )?certeza(?: disso| dessa resposta)?|"
        r"(?:pode |poderia )(?:conferir|verificar|revisar)(?: isso| a resposta)?"
        r"(?: de novo| novamente)?|(?:confira|verifique|revise) (?:de novo|novamente|a resposta))",
        " ".join(text.split()).strip(" ?!."),
    ) or beach_correction(raw_question, history, cited=True):
        return QuestionAnalysis(
            intent="answer_review", topic="research_provenance",
            requires_conversation_context=True, requires_current_information=False,
            requires_web_search=False, explicit_search_requested=False,
            preference_scope=None, reasoning_mode="fast", guidance=(),
        )

    if is_research_audit_question(raw_question):
        return QuestionAnalysis(
            intent="research_audit", topic="research_provenance",
            requires_conversation_context=False, requires_current_information=False,
            requires_web_search=False, explicit_search_requested=False,
            preference_scope=None, reasoning_mode="fast",
            guidance=("Use exclusivamente os metadados de pesquisas registradas nesta conversa.",),
        )

    if is_source_followup_question(raw_question):
        return QuestionAnalysis(
            intent="source_followup", topic="research_provenance",
            requires_conversation_context=False, requires_current_information=False,
            requires_web_search=False, explicit_search_requested=False,
            preference_scope=None, reasoning_mode="fast",
            guidance=("Recupere somente as fontes registradas da resposta pertinente.",),
        )

    # Data/hora civil do próprio computador são informações locais verificáveis.
    # Reconheça apenas pedidos isolados; fusos remotos e perguntas compostas
    # continuam pelo encaminhamento habitual.
    clock_text = " ".join(text.split()).rstrip("?! .")
    # Apenas molduras de cortesia; o fullmatch ainda exige pedido isolado.
    # A pergunta original e eventuais expressões técnicas permanecem intactas.
    clock_text = re.sub(r"^(?:por favor,|me ajuda:|tenho uma duvida:)\s*", "", clock_text)
    clock_text = re.sub(r"(?:,\s*(?:por favor|obrigad[oa])|\s*\(se puder\))$", "", clock_text)
    direct = "history_recall" if history_request(raw_question) else local_intent(clock_text, raw_question)
    if not direct and brief_request(clock_text):
        direct = "brief_request"
    if not direct and geographic_clarification(raw_question, history):
        direct = "geographic_clarification"
    if not direct and beach_correction(raw_question, history):
        direct = "beach_correction"
    if not direct and chat_color_reply(raw_question, history) is not None:
        direct = "chat_color_capability"
    if not direct and python_builtin_case_reply(raw_question, history) is not None:
        direct = "python_builtin_case"
    if site_target(clock_text) is not None:
        direct = "site_request"
    art_edit = drawing_change_candidate(raw_question)
    if not direct and display_reply(raw_question, history) is not None:
        direct = "display_artifact"
    if not direct and art_edit and editable_drawing(history) is not None:
        direct = "text_art_edit"
    if not direct and has_drawing_revision_context(history, raw_question):
        direct = "text_art_revision"
    if not direct and colored_shape_table(raw_question) is not None:
        direct = "colored_shape_table"
    if not direct and parse_drawing(raw_question):
        direct = "text_art"
    if direct:
        return QuestionAnalysis(
            intent=direct, topic="local_reply",
            requires_conversation_context=direct in ("geographic_clarification", "beach_correction", "history_recall", "recall_framework", "recall_database", "recall_project_summary", "recall_speaker_project", "recall_speaker", "site_request", "video_followup", "text_art_revision", "text_art_edit", "display_artifact", "chat_color_capability"),
            requires_current_information=False, requires_web_search=False,
            explicit_search_requested=False, preference_scope=None, reasoning_mode="fast",
            guidance=("Use apenas informações locais confirmadas para este pedido.",),
        )
    clock_text = _clock_text(text)
    date_request = _clock_date_request(clock_text, history)
    if date_request is not None:
        clock_intent = "local_date_request"
    elif re.fullmatch(r"(?:multiplique (?:o )?ano atual pel[ao] (?:hora inteira|hora atual|hora)"
                      r"(?:,? (?:valor em int|em inteiro|como inteiro))?|"
                      r"(?:calcule )?(?:o )?ano atual (?:vezes|x|\*) (?:a )?hora inteira)", clock_text):
        clock_intent = "local_year_times_hour"
    elif re.fullmatch(r"(?:(?:e )?(?:que|qe) horas(?: (?:sao|e))?(?: agora)?|"
                      r"qua{1,2}l (?:e )?o horario atual|qua{1,2}l (?:e )?a hora atual|"
                      r"qua{1,2}l (?:e )?a hora agora|hora atual)", clock_text):
        clock_intent = "local_time_request"
    else:
        clock_intent = None
    if clock_intent:
        return QuestionAnalysis(
            intent=clock_intent, topic="local_clock",
            requires_conversation_context=False, requires_current_information=False,
            requires_web_search=False, explicit_search_requested=False,
            preference_scope=None, reasoning_mode="fast",
            guidance=("Use o relógio local da aplicação, sem pesquisa externa.",),
            clock_date_offset=date_request[0] if date_request else 0,
            clock_date_words=date_request[1] if date_request else False,
        )

    is_preference_setting = bool(
        re.match(r"\s*quero\s+estabelecer\s+(?:uma\s+)?preferencia\s*:", text)
        or response_line_preference(raw_question)
    )
    has_channel_reference = bool(re.search(r"\b(?:canal|canais)\b", text))
    explicit_youtube_reference = "youtube" in text and has_channel_reference
    implicit_youtube_request = has_channel_reference and bool(
        re.search(
            r"\b(?:conhece|conhecer|me\s+fale|fale|me\s+conte|conte|"
            r"explique|pesquise|pesquisar|procure|busque|quem\s+criou|"
            r"criador|o\s+que\s+(?:voce\s+)?sabe|sabe\s+algo)\b",
            text,
        )
    )
    non_youtube_channel_context = is_non_youtube_channel_context(text)
    is_youtube = explicit_youtube_reference or (
        implicit_youtube_request and not non_youtube_channel_context
    )
    # O modelo configurado da própria AlexIA é informação de execução local,
    # não uma consulta factual externa. "Atualmente" não deve sobrescrever
    # essa intenção quando a pergunta identifica a AlexIA e o modelo que ela usa.
    is_alexia_model_question = bool(
        re.search(
            r"\b(?:qua{1,2}l|que)\s+(?:e\s+)?(?:o\s+)?modelo\b.{0,100}\balexia\b",
            text,
        )
        and re.search(
            r"\b(?:usa|utiliza|esta\s+usando|e\s+usado|e\s+utilizado|"
            r"foi\s+configurado)\b",
            text,
        )
    )
    # Pergunta sobre o próprio modelo sem exigir a palavra AlexIA.
    is_alexia_model_question = is_alexia_model_question or bool(
        re.fullmatch(r"(?:qua{1,2}l|que) (?:e )?(?:o )?modelo(?: de ia| de inteligencia artificial)? "
                     r"(?:voce|vc) (?:usa|utiliza|esta usando|esta utilizando)(?: atualmente| agora)?", clock_text)
    )
    is_currency = information_request(clock_text) and (bool(re.fullmatch(
        r"(?:qual (?:e )?(?:o )?)?(?:valor|preco) (?:atual )?do dolar(?: (?:hoje|agora|em reais))?",
        clock_text,
    )) or any(
        term in text
        for term in (
            "cotacao do dolar",
            "cotacao atual do dolar",
            "dolar em relacao ao real",
            "real em relacao ao dolar",
            "quanto esta o dolar",
            "taxa de cambio",
            "cotacao cambial",
        )
    ))
    is_model_file_location_question = (
        "alexia" in text
        and bool(
            re.search(
                r"\b(?:arquivo|ficheiro)\s+(?:do|de)\s+modelo\b",
                text,
            )
        )
        and any(
            marker in text
            for marker in (
                "onde",
                "armazenado",
                "localizado",
                "localizacao",
                "caminho",
            )
        )
    )
    hardware_environment_reference = any(
        marker in " ".join(text.split())
        for marker in (
            "meu computador",
            "meu pc",
            "meu notebook",
            "meu hardware",
            "minha maquina",
            "este notebook",
            "notebook atual",
            "meu equipamento",
            "este computador",
            "este pc",
            "computador atual",
            "hardware atual",
            "ambiente local",
            "hardware da alexia",
            "hardware utilizado pela alexia",
            "computador onde a alexia",
            "maquina onde a alexia",
        )
    )
    hardware_detail = bool(
        re.search(
            r"\b(?:hardware|processador|cpu|ram|gpu|vram|placa\s+de\s+video|"
            r"sistema\s+operacional|nucleos|especificacoes|memoria\s+ram)\b",
            text,
        )
    )
    # Distingue inventário do equipamento de ajuda para instalar, escolher,
    # reparar ou melhorar um componente. Não desvia conselhos para telemetria.
    hardware_advice = bool(re.search(
        r"\b(?:como|posso|devo|vale a pena)\s+(?:(?:eu|voce|me|fazer para)\s+)?"
        r"(?:instalar|trocar|escolher|comprar|aumentar|melhorar|atualizar|configurar|"
        r"consertar|reduzir|liberar|testar|verificar|descobrir)\b", text
    ))
    is_hardware_environment_question = (
        (hardware_environment_reference and hardware_detail and not hardware_advice)
        or is_local_memory_availability(raw_question)
    )
    learning_terms = bool(
        re.search(
            r"\b(?:aprend\w*|aprendiz\w*|trein\w*|evolu\w*|fine[\s-]?tun\w*)\b",
            text,
        )
    )
    learning_self_reference = bool(
        re.search(
            r"\b(?:voce|alexia|assistente|sistema|sua\s+ia|sua\s+inteligencia\s+artificial|"
            r"seu\s+modelo|seu\s+mecanismo|qwen)\b",
            text,
        )
    )
    changes_model_weights = bool(
        re.search(
            r"\b(?:altera|atualiza|muda|modifica)\b.{0,30}\bpesos?\b",
            text,
        )
    )
    # Mencionar aprendizado e "você" não identifica por si só o mecanismo
    # interno. Exija uma relação com a própria assistente ou seu feedback.
    own_learning_subject = bool(re.search(
        r"\b(?:voce|alexia|assistente|sistema|qwen|seu modelo|sua ia)\s+"
        r"(?:(?:ja|tambem|realmente|ainda|consegue|pode|continua|esta|e|foi|"
        r"nao|vai|sera|sendo)\s+){0,4}(?:aprend\w*|treinad\w*|retreinad\w*|"
        r"evolu\w*)\b", text
    ))
    feedback_reference = bool(re.search(
        r"\b(?:feedback|avaliacoes?|correcoes?|conversas?|pesos do modelo|"
        r"pesos do qwen|aprendizado da alexia|mecanismo de aprendizado)\b", text
    ))
    asks_for_teaching = bool(re.search(
        r"\b(?:me ensine|me ensinar|me ajude a|me ajudar a|como (?:eu |posso )?"
        r"(?:aprender|treinar|ensinar))\b", text
    ))
    is_learning_capability_question = (
        learning_self_reference and not asks_for_teaching
        and (changes_model_weights or own_learning_subject or (learning_terms and feedback_reference))
    )

    # Positive evidence of an informational task precedes any inference
    # of currentness. Temporal words alone never authorize an external call.
    text_art = is_text_art_request(raw_question)
    is_current = not (is_hardware_environment_question or is_alexia_model_question
                      or own_identity or own_storage or project_name or own_project_name_query) and (
        is_currency or current_information_request(clock_text)
    )
    search_text = request_frame(text)
    search_command = re.match(
        r"^(?:(?:por favor|pf)\s*[,;:]?\s*)?"
        r"(?:(?:quero|preciso)\s+(?:que\s+(?:voce\s+)?)?)?"
        r"(?:(?:voce\s+)?(?:pode|poderia)\s+)?"
        r"(?:pesquise|pesquisar|pesquisasse|procure|busque|encontre|localize)\b",
        search_text,
    )
    search_request = re.match(
        r"^(?:(?:por favor|pf)\s*[,;:]?\s*)?"
        r"(?:faca|realize|execute)\s+(?:uma\s+)?pesquisa\b",
        search_text,
    )
    # Uma proibição explícita tem precedência sobre busca automática e comandos mistos.
    # Padrões conservadores em português; não é uma interpretação semântica universal.
    external_search_prohibited = bool(re.search(
        r"\b(?:nao\s+(?:pesquise|pesquisar|procure|busque|consulte|acesse|use\s+a\s+internet)|"
        r"nao\s+(?:faca|realize|execute)\s+(?:uma\s+)?pesquisas?\s+(?:externas?|online|na\s+internet)|"
        r"nao\s+use\s+fontes\s+externas|"
        r"sem\s+(?:pesquisar|pesquisas?\s+(?:externas?|online|na\s+internet)|"
        r"consultas?\s+externas?|consultar\s+a\s+internet|internet)|"
        r"(?:apenas|somente)\s+(?:conhecimento\s+(?:local|interno)|fontes\s+locais))\b", text
    ))
    is_explicit_search = (
        text.startswith("autorizo pesquisa externa")
        or bool(search_command or search_request)
        or text.startswith("fontes atualizadas")
    )
    music_lookup = music_request(raw_question)
    # The requested object matters. A channel named "Curso em Vídeo" and
    # instructions for editing a video are not requests for a video search.
    is_video_search = (is_explicit_search
                       and not re.search(r"\b(?:vimeo|tiktok|instagram|facebook|dailymotion)\b", clock_text)
                       and bool(re.search(
        r"\b(?:pesquise|procure|busque|encontre|localize)(?: (?:pra|para) mim)?"
        r"(?: no youtube)?(?: (?:um|o|uns|os))? videos?\b", clock_text
    )))
    is_portability = any(
        term in text
        for term in (
            "letra da unidade", "letra do disco", "letra diferente",
            "caminho relativo", "caminho absoluto", "ssd em outro computador",
            "outro computador", "portabilidade", "aplicacao portatil",
            "unidade externa", "drive letter",
        )
    )
    # Pedir passos ou mencionar objetos não basta para classificar um problema
    # como lógica. O modo de raciocínio é escolhido separadamente abaixo.
    is_logic = bool(re.search(
        r"\b(?:todas as etiquetas estao erradas|raciocinio logico|"
        r"deduza|problema de logica|moeda falsa|balanca de dois pratos|"
        r"todos os casos possiveis)\b", text
    )) or (
        bool(re.search(r"\b(?:problema|enigma|desafio)\b", text))
        and bool(re.search(r"\btres caixas\b", text))
    )
    is_sql_query = bool(
        re.search(r"\b(?:sqlite3?|fts5)\b", text)
        and re.search(r"\b(?:select|count|order by|bm25|consulta)\b", text)
    )
    is_programming = is_sql_query or any(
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
            "hardware",
            "processador",
            "cpu",
            "gpu",
            "vram",
            "placa de video",
            "memoria ram",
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
    is_alexia_architecture_question = (
        "alexia" in text
        and any(
            marker in text
            for marker in (
                "alibaba cloud",
                "hospedada",
                "hospedagem",
                "executada localmente",
                "execucao local",
                "inferencia",
                "pesquisa pela internet",
                "pesquisa na internet",
                "como funciona a pesquisa",
                "modo hibrido",
                "modo local",
                "servidor local",
                "onde funciona a aplicacao",
                "onde ocorre a inferencia",
            )
        )
    )
    is_identity = own_identity or is_alexia_model_question or is_alexia_architecture_question or any(
        phrase in text
        for phrase in (
            "quem e voce",
            "qual e o seu objetivo",
            "qual modelo de inteligencia artificial",
            "quem desenvolveu a alexia",
            "quem criou a alexia",
            "criador da alexia",
            "quem te criou",
        )
    )

    # Referências inequívocas à explicação anterior não devem ser respondidas
    # com um assunto inventado quando a conversa está vazia.
    missing_referent = not history_available and bool(re.fullmatch(
        r"\s*(?:pode explicar melhor|explica melhor|como assim|"
        r"o que significa isso|por que isso|qual deles|qual dessas|"
        r"e nesse caso|e depois|sobre isso)\s*[?!.]*\s*", text
    ))
    color_anchor = None
    if history_available and color_followup_candidate(raw_question):
        color_anchor = color_followup_anchor(
            [item["content"] for item in (history or [])
             if item.get("role") == "user" and isinstance(item.get("content"), str)],
            raw_question,
        )
    is_continuity = history_available and bool(
        art_edit or color_anchor is not None or own_project_name_query or _CONTINUITY.search(text)
        or _refers_to_latest_explanation(raw_question)
        or _has_reference_signal(text) or _ELLIPTICAL_START.match(text)
    )

    if project_name and not is_explicit_search:
        intent = "project_name_declaration"
        topic = "general"
    elif own_identity and not is_explicit_search:
        intent = "identity_question"
        topic = "identity"
    elif own_storage and not is_explicit_search:
        intent = "runtime_information_request"
        topic = "runtime_environment"
    elif is_preference_setting:
        intent = "preference_setting"
        topic = "user_preferences"
    elif is_learning_capability_question:
        intent = "capability_question"
        topic = "learning_capabilities"
    elif music_lookup:
        intent = "music_lookup"
        topic = "music_lookup"
    elif is_video_search:
        intent = "video_search"
        topic = "youtube_video"
    elif is_youtube:
        intent = "knowledge_question"
        topic = "youtube_channel"
    elif is_model_file_location_question or is_hardware_environment_question:
        intent = "runtime_information_request"
        topic = "runtime_environment"
    elif is_currency:
        intent = "current_information_request"
        topic = "currency"
    elif is_current:
        intent = "current_information_request"
        topic = "current_information"
    elif is_portability:
        intent = "continuity_follow_up" if is_continuity else "technical_advice"
        topic = "portability"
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

    # Pesquisas factuais objetivas são acionadas no modo Híbrido mesmo sem
    # o verbo "pesquise". O escopo geral evita buscas em dúvidas técnicas,
    # programação, identidade da AlexIA e problemas de lógica.
    objective_fact_patterns = (
        r"\bquando\b.{0,100}\b(?:foi|foram|era|eram|ocorreu|aconteceu|fundado|fundada|criado|criada|lancado|lancada)\b",
        r"\bem\s+que\s+ano\b",
        r"\bqual\s+(?:(?:foi|e)\s+)?(?:a\s+)?(?:data|ano)\b",
        r"\bdata\s+de\s+(?:fundacao|criacao|lancamento)\b",
        r"\bquem\s+(?:foi|criou|inventou|desenvolveu)\b",
        r"\b(?:historia|origem|primeiro\s+voo|recorde)\b",
        r"^\s*(?:compare|comparar)\b",
    )
    place_query = contextual_place_query(raw_question, history)
    requires_factual_evidence = (
        topic == "general" and not is_identity and not is_preference_setting
        and not is_logic and not project_name and not own_project_name_query
        and (historical_detail_request(text) or public_place_fact_request(text)
             or public_profile_request(text) or place_query is not None)
    )
    is_objective_fact_lookup = (
        topic == "general"
        and not is_identity
        and not is_preference_setting
        and not is_logic
        and not project_name
        and not own_project_name_query
        and (requires_factual_evidence or company_site(clock_text) is not None or (information_request(clock_text)
             and any(re.search(pattern, text) for pattern in objective_fact_patterns)))
    )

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
    multi_action_markers = (
        "analise", "identifique", "corrija", "implemente", "desenvolva",
        "apresente testes",
        "apresente os testes", "verifique", "avalie", "calcule", "teste",
    )
    action_count = sum(1 for marker in multi_action_markers if marker in text)
    numeric_values = re.findall(r"(?<!\w)\d+(?:[.,]\d+)?", text)
    is_percentage_problem = (
        ("%" in text or "por cento" in text)
        and len(numeric_values) >= 2
        and any(term in text for term in ("desconto", "aumento", "juros", "preco"))
    )
    code_fence = chr(96) * 3
    is_code_task = code_fence in raw_question and any(
        term in text for term in ("corrija", "depure", "teste")
    )
    is_explicit_multi_step = (
        action_count >= 2
        or is_percentage_problem
        or is_code_task
        or any(term in text for term in ("em seguida", "ao final", "por fim", "e depois"))
    )
    reasoning_mode = (
        "thinking"
        if is_logic
        or is_complex_programming
        or is_explicit_multi_step
        or any(marker in text for marker in reasoning_markers)
        else "fast"
    )
    requires_web_search = (
        not is_learning_capability_question
        and not external_search_prohibited
        and (music_lookup is not None or is_youtube or is_current or is_explicit_search or is_objective_fact_lookup)
    )

    guidance: list[str] = [
        "Responda ao pedido efetivo, diferencie fatos confirmados de inferências e não invente detalhes."
    ]
    if project_name and not is_explicit_search:
        guidance.append("Reconheça a declaração mais recente de nome do projeto; preserve as outras decisões. Não pesquise uma informação fornecida pelo próprio usuário.")
    if own_storage:
        guidance.append("Informe somente o que o contexto local confirma. Se o tipo físico não foi identificado, declare isso; a letra da unidade não é prova.")
    if missing_referent:
        guidance.append(
            "Não há contexto anterior disponível para identificar a referência. "
            "Peça apenas o assunto ou trecho necessário, sem inventar uma explicação anterior."
        )
    if external_search_prohibited:
        guidance.append(
            "O usuário proibiu pesquisa externa. Responda somente com informações locais; "
            "se não for possível confirmar um dado atualizado, declare a limitação. Não invente fontes."
        )
    if topic == "learning_capabilities":
        guidance.append(
            "Descreva somente o mecanismo realmente implementado: avaliações negativas "
            "com categoria/explicação reconhecida e correções explícitas identificadas podem "
            "gerar orientações padronizadas, armazenadas localmente e aplicadas a respostas "
            "futuras do provedor local quando pertinentes. Um voto negativo isolado sem "
            "explicação/categoria não cria automaticamente uma regra. Não afirme que a AlexIA "
            "aprende com toda conversa, adquire automaticamente fatos ou habilidades, altera "
            "pesos, treina ou retreina o modelo GGUF."
        )
    if non_youtube_channel_context:
        guidance.append(
            "Quando a pergunta tratar de canais não relacionados ao YouTube, "
            "explique somente a categoria solicitada. Não associe a pergunta a canais, empresas ou serviços "
            "específicos que o usuário não mencionou. Não use um canal do YouTube como exemplo de canal de TV."
        )
    if topic == "youtube_channel":
        guidance.append(
            "Para perguntas sobre canais do YouTube, aplique as preferências recuperadas para esse assunto e use "
            "os resultados de pesquisa externa quando fornecidos. Diferencie canais homônimos; não escolha apenas "
            "o primeiro resultado se houver ambiguidade. Informe o tema a partir da descrição disponível. "
            "Identifique o criador apenas quando houver base confiável; se não tiver certeza, não suponha. "
            "Use somente o link oficial retornado pela pesquisa. Não invente endereços, criadores ou estatísticas."
        )
    elif topic == "runtime_environment":
        if is_hardware_environment_question:
            guidance.append(
                "Para perguntas sobre o hardware do computador onde a AlexIA está executando, use "
                "somente o bloco HARDWARE DETECTADO do CONTEXTO VERIFICADO DE EXECUÇÃO. Diferencie "
                "modelo identificado de dado indisponível; RAM total de RAM disponível; VRAM total, "
                "usada e livre. Esses valores são uma leitura recente e podem variar. Se o monitoramento "
                "NVIDIA não estiver disponível, não conclua que não existe GPU nem invente modelo ou capacidade. "
                "Não substitua dados detectados por suposições, requisitos do modelo ou informações antigas."
            )
        elif is_model_file_location_question:
            guidance.append(
                "Para perguntas sobre a localização do arquivo do modelo desta instalação, use o "
                "CONTEXTO VERIFICADO DE EXECUÇÃO. Informe o caminho do arquivo de modelo configurado "
                "exatamente como aparece nesse contexto e diga se o arquivo foi encontrado no caminho. "
                "Apresente o caminho absoluto sozinho em um bloco de código Markdown (```text), sem "
                "negrito ou itálico. Preserve literalmente todos os caracteres do caminho, especialmente "
                "sublinhados (_); não os substitua por asteriscos nem altere a grafia. "
                "Diferencie o arquivo GGUF armazenado no disco do modelo carregado na memória durante "
                "a execução. Nunca afirme que o modelo não existe como arquivo físico, não invente "
                "outro caminho e não confunda o caminho configurado com uma confirmação de que o arquivo "
                "foi encontrado."
            )
    elif topic == "portability":
        guidance.append(
            "Para portabilidade entre unidades e computadores, derive os caminhos da raiz real da aplicação "
            "(por exemplo, ROOT_DIR ou Path(__file__).resolve()). Não fixe C:, D: ou outra letra de unidade e "
            "não dependa do diretório de trabalho atual. Diferencie caminhos configurados da identificação "
            "física da unidade, que não deve ser presumida."
        )
    elif topic in ("currency", "current_information"):
        if not external_search_prohibited:
            guidance.append(
                "A pergunta depende de informação atual. Consulte uma fonte atualizada somente se uma ferramenta de pesquisa estiver realmente disponível; informe fonte e horário quando consultados. Sem consulta, declare a limitação e não invente números, datas ou fontes."
            )
        else:
            guidance.append("Sem pesquisa autorizada, não afirme conhecer números ou fatos atuais não confirmados.")
    elif topic == "logic":
        guidance.append(
            "Resolva a questão a partir das premissas efetivamente dadas. Verifique cada dedução contra todas as condições; "
            "não acrescente restrições de problemas parecidos. Se faltarem dados essenciais, indique quais; "
            "se houver mais de uma solução compatível, não invente uma solução única."
        )
    elif topic == "technical_advice":
        if re.search(r"\b(?:usb|conector|conectores|thunderbolt|interface de conexao)\b", text):
            guidance.append(
                "Separe conector físico, padrão de comunicação, protocolo e desempenho do dispositivo. "
                "Em comparações, cubra os conceitos solicitados em poucos blocos curtos."
            )
        else:
            guidance.append("Mencione dependências de modelo ou configuração só quando mudarem a resposta.")
    elif topic == "programming":
        guidance.append(
            "Explique o código e as decisões técnicas com precisão. Não invente APIs, bibliotecas ou resultados de execução; diferencie código testado de código apenas proposto."
        )
        if re.search(r"\bpython\b", text) and re.search(
            r"\b(?:poo|heranca|encapsulamento|orientad[ao] a objetos|name mangling|atributos? privados?)\b", text
        ):
            guidance.append(
                "Em Python, _nome é uma convenção e __nome sofre name mangling por classe, "
                "não são modificadores public/private/protected. Na subclasse, acesse o estado privado "
                "da base por métodos/propriedades apropriados, não por self.__nome."
            )
    elif topic == "identity":
        guidance.append(
            "Diferencie a aplicação AlexIA, seu criador e o modelo-base; não atribua ao fornecedor do modelo a autoria da aplicação. "
            "Em perguntas objetivas sobre o modelo local, responda de forma resumida: informe o nome do modelo, seu desenvolvedor "
            "e esclareça que isso não significa que a mesma empresa criou a AlexIA. Não detalhe arquitetura, arquivos ou configuração "
            "sem solicitação."
        )
        if is_alexia_architecture_question:
            guidance.append(
                "Ao explicar a arquitetura da AlexIA, separe três componentes: a aplicação executa localmente no computador "
                "onde está instalada; o provedor local usa llama.cpp e o arquivo GGUF configurado, portanto a inferência ocorre "
                "nesse mesmo computador, não na Alibaba Cloud; a pesquisa pela internet é uma etapa externa e separada. "
                "O modo Local não realiza pesquisas externas. No modo Híbrido, com o provedor local, a pesquisa só é executada "
                "quando a análise identifica um pedido explícito de pesquisa, informação atual, consulta sobre canal do YouTube "
                "ou pergunta factual objetiva. Pesquisas gerais usam Tavily e consultas de canais usam a YouTube Data API. "
                "Mesmo quando há pesquisa externa, a geração da resposta continua sendo feita pelo modelo local. "
                "Explicar essa arquitetura não é, por si só, um pedido para pesquisar na internet."
            )
    elif topic == "user_preferences":
        guidance.append(
            "Reconheça apenas a preferência explicitamente declarada. Não a transforme em uma regra mais ampla do que o usuário escreveu."
        )

    explanation = ""
    if (intent in {"general_question", "technical_advice"} and reasoning_mode == "fast"
            and not requires_web_search and not is_continuity):
        explanation = _explanation_guidance(text)
        if explanation:
            guidance.append(explanation)

    if (not requires_web_search and re.search(r"\b(?:vc|voce|sua|seu)\b", text)
            and re.search(r"\b(?:internet|pesquisas? externas?|busca na web)\b", text)):
        guidance.append(
            "Separe o modelo local da aplicação: em modo Híbrido a AlexIA pode pesquisar externamente; "
            "em modo Local não. Não negue um relato do usuário sobre pesquisas anteriores nem invente data de corte."
        )
    if topic == "general" and not requires_web_search and not text_art:
        guidance.append(
            "Em relatos pessoais, acolha sem fingir sentimentos. Em confirmações, não repita a resposta nem ofereça ajuda automaticamente."
        )
    if text_art:
        guidance.append(
            "Para arte em texto, produza um desenho monoespaçado em bloco delimitado por três crases "
            "com linguagem text. Preserve espaços e quebras, confira a silhueta solicitada e não use "
            "emojis como substituto. Em uma correção, mude a tentativa ou peça uma referência específica."
        )
    if is_continuity:
        guidance.append(
            "Resolva referências pelo último assunto pertinente antes de pedir esclarecimento. Se o usuário pedir opinião sobre o que acabou de dizer, responda diretamente."
        )
        guidance.append(
            "Use o contexto anterior pertinente para interpretar a continuação. Preserve requisitos e decisões "
            "já declarados; não trate uma pergunta de acompanhamento como independente quando depender da "
            "mensagem anterior. Não repita automaticamente uma explicação anterior: confirme a coerência do mecanismo e das ressalvas."
        )
    if recent_brief_request(history):
        guidance.append("Seja breve, salvo pedido atual de detalhes. Não acrescente listas ou sugestões não pedidas.")
    if requires_factual_evidence:
        guidance.append(
            "Para este pedido factual específico, use apenas fatos sustentados pelas evidências "
            "efetivamente recebidas. Vincule cada fato à fonte correspondente com seu identificador; "
            "não acrescente datas, nomes ou curiosidades de memória. Se a evidência não responder, declare a limitação."
        )
    if requires_web_search:
        guidance.append(
            "Em pesquisas, responda primeiro e diretamente ao que foi perguntado. Para um fato simples, use uma ou duas frases; "
            "não acrescente biografia, trajetória, curiosidades ou contexto não solicitado. Se o pedido exigir comparação ou "
            "vários dados, cubra cada requisito em poucos tópicos ou tabela curta, sem ampliar o assunto. "
            "Use somente as informações sustentadas pela fonte e declare o que ela não informa. "
            "Nunca afirme que pesquisou se a pesquisa não foi executada."
        )

    preference_scope = (
        topic
        if topic not in (
            "general", "user_preferences", "current_information",
            "runtime_environment", "learning_capabilities",
        )
        else None
    )
    return QuestionAnalysis(
        intent=intent,
        topic=topic,
        requires_conversation_context=is_continuity,
        requires_current_information=is_current and not is_learning_capability_question,
        requires_web_search=requires_web_search,
        explicit_search_requested=is_explicit_search and not is_learning_capability_question and not external_search_prohibited,
        preference_scope=preference_scope,
        reasoning_mode=reasoning_mode,
        guidance=tuple(guidance),
        standalone_explanation=bool(explanation) and intent == "general_question",
        external_search_prohibited=external_search_prohibited,
        requires_factual_evidence=requires_factual_evidence,
        public_place_query=place_query if requires_factual_evidence else None,
    )


def is_local_memory_availability(question: str) -> bool:
    """Reconhece apenas pedidos isolados de memória disponível nesta máquina."""
    text = " ".join(_normalize(question).split()).strip(" ?!.")
    return bool(re.fullmatch(
        r"quant[ao]s? (?:memoria )?(?:ram|vram)(?: e (?:memoria )?(?:ram|vram))? "
        r"(?:esta|estao|ha) disponive(?:l|is)(?: neste momento| agora| atualmente)?", text
    ))


def _different_subjects(previous: str, current: str) -> bool:
    """Só descarta perguntas independentes com indícios de mudança de assunto."""
    text = _normalize(current)
    if re.search(r"\b(?:isso|isto|aquilo|ess[ae]s?|est[ea]s?|el[ea]s?|del[ea]s?|anterior|tambem)\b", text):
        return False
    common = {
        "como", "funciona", "funcionam", "quando", "qual", "porque", "para",
        "acontece", "significa", "serve", "pode", "sera", "voce", "sobre",
    }
    current_terms = set(re.findall(r"\b\w{4,}\b", text)) - common
    prior_terms = set(re.findall(r"\b\w{4,}\b", _normalize(previous))) - common
    return bool(current_terms and prior_terms and current_terms.isdisjoint(prior_terms))


def _implicit_previous_choice(text: str) -> bool:
    # "Posso instalar qualquer um deles?" retoma opções já apresentadas.
    # A construção exige uma referência pronominal, não apenas "instalar".
    return bool(re.search(
        r"\b(?:qualquer\s+um|algum|nenhum|um|uma|qual|quais)\s+"
        r"(?:deles|delas)\b", text
    ))


def _refers_to_latest_explanation(question: str) -> bool:
    text = " ".join(_normalize(question).split())
    if method_followup(question) or SUMMARY.fullmatch(text.rstrip(" ?!.")) or _implicit_previous_choice(text):
        return True
    if re.fullmatch(
        r"(?:pode explicar melhor|explica melhor|como assim|qual deles|qual dessas|"
        r"por que isso|sobre isso|essa parte|e depois|e nesse caso)\s*[?!.]*", text
    ):
        return True
    if re.fullmatch(r"(?:por que|porque) (?:o |a )?[^?]{1,80} (?:nao )?aparece no resultado[?!.]*", text):
        return True
    if re.match(r"^(?:e (?:o|a) .{1,100} (?:da mesma maneira|do mesmo jeito)|"
                r"(?:ele|ela) funciona da mesma maneira)\b", text):
        return True
    return (
        text.startswith(("e se ", "por que isso ", "como isso ", "nesse caso", "o que significa isso"))
        and not re.search(r"\b(?:amb[ao]s|dois|duas|compar\w*|primeir[oa]|anteriores|entre el[ae]s)\b", text)
    )


def select_relevant_history(
    history: list[dict[str, Any]] | None,
    analysis: QuestionAnalysis,
    max_turns: int = 5,
    *, current_question: str = "",
) -> list[dict[str, str]]:
    """Preserve actual recent turns for interpretation, within a bounded window.

    Category equality is not evidence of shared subject. The language model
    interprets the latest request with adjacent conversational evidence.
    """
    if not history or analysis.intent in {"greeting", "local_date_request", "local_time_request"}:
        return []

    if analysis.requires_conversation_context and _refers_to_latest_explanation(current_question):
        history = subject_history(history)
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

    if turns and analysis.requires_conversation_context and current_question and (
            drawing_change_candidate(current_question) and editable_drawing(history) is not None):
        return turns[-1]

    # A correction of visual formatting needs the actual previous reply.
    # Keep the anchor and the latest turn, within the existing prompt limit.
    if turns and analysis.requires_conversation_context:
        color_anchor = color_followup_anchor(
            [turn[0]["content"] for turn in turns], current_question,
        )
        if color_anchor is not None:
            selected = [turns[color_anchor]]
            if color_anchor != len(turns) - 1 and max_turns > 1:
                selected.append(turns[-1])
            return [message for turn in selected for message in turn]

    if turns and analysis.requires_conversation_context:
        art_anchor = drawing_revision_anchor(
            [turn[0]["content"] for turn in turns], current_question,
        )
        if art_anchor is not None:
            return [message for turn in turns[art_anchor:][-max(1, max_turns):] for message in turn]

    if turns and analysis.requires_conversation_context and drawing_change_candidate(current_question):
        return turns[-1]

    # A referência inequívoca à última explicação não precisa de assuntos
    # anteriores quando a última pergunta já é autocontida.
    if turns and analysis.requires_conversation_context and _refers_to_latest_explanation(current_question):
        selected = [turns[-1]]
        for prior in reversed(turns[:-1]):
            if len(selected) >= max(1, max_turns):
                break
            if not _refers_to_latest_explanation(selected[-1][0]["content"]):
                break
            selected.append(prior)
        return [message for turn in reversed(selected) for message in turn]

    # Compatibilidade com consumidores da função que não fornecem a pergunta.
    # A rota pública sempre fornece a mensagem atual e não usa este atalho.
    if not current_question:
        matching = [turn for turn in turns
                    if analyze_question(turn[0]["content"]).topic == analysis.topic]
        if analysis.requires_conversation_context:
            return [message for turn in (matching or turns[-1:])[-max(1, max_turns):]
                    for message in turn]
        return matching[-1][:1] if matching else []

    # Only a clearly independent explanatory question may omit unrelated
    # dialogue. In every uncertain case, give Qwen the complete adjacent
    # turns: a topic classifier cannot safely decide what a pronoun refers to.
    if turns and not analysis.requires_conversation_context and analysis.standalone_explanation:
        return [] if _different_subjects(turns[-1][0]["content"], current_question) else turns[-1][:1]
    return [message for turn in turns[-max(1, max_turns):] for message in turn]


def build_question_analysis_context(analysis: QuestionAnalysis) -> str:
    """Render a compact, explicit analysis plan for the language model."""
    lines = [
        "ANÁLISE DA PERGUNTA E PLANO DE RESPOSTA",
        f"INTENÇÃO={analysis.intent}",
        f"CATEGORIA ESTIMADA={analysis.topic}",
        "MODO DE GERAÇÃO="
        + ("RACIOCÍNIO" if analysis.reasoning_mode == "thinking" else "RÁPIDO"),
        "CONTEXTO ANTERIOR="
        + ("REFERÊNCIA POSSÍVEL" if analysis.requires_conversation_context else "AVALIE PELO DIÁLOGO RECENTE"),
        "INFORMAÇÃO ATUALIZADA="
        + ("NECESSÁRIA" if analysis.requires_current_information else "NÃO EXIGIDA PELO CLASSIFICADOR"),
        "PESQUISA EXTERNA="
        + ("PROIBIDA PELO USUÁRIO" if analysis.external_search_prohibited else
           "NECESSÁRIA QUANDO O MODO HÍBRIDO ESTIVER ATIVO" if analysis.requires_web_search else "NÃO NECESSÁRIA"),
        "DIRETRIZES:",
    ]
    lines.extend(f"- {item}" for item in analysis.guidance)
    lines.append(
        "A classificação é uma hipótese, não uma prova. Interprete frases incompletas e erros de escrita pelo diálogo recente; reconheça mudança de assunto ou de objetivo. Se a ambiguidade impedir a resposta, pergunte só o necessário."
    )
    return "\n".join(lines)

