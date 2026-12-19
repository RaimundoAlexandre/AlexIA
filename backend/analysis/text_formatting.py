"""Bounded detection of colored-text requests and adjacent follow-ups.

These signals select context and formatting instructions, not answer content.
They do not authorize research or alter the stored conversation.
"""
from __future__ import annotations

import re
import unicodedata

COLOR_LOOKBACK_TURNS = 5

_COLOR_WORD = re.compile(
    r"\b(?:cor|cores|colou?rs?|vermelh[oa]s?|azul|azuis|verdes?|amarel[oa]s?|"
    r"laranjas?|rox[oa]s?|rosas?|ciano|turquesa|lima|branc[oa]s?|cinzas?|"
    r"red|blue|green|yellow|orange|purple|pink|cyan|teal|lime|white|gr[ae]y)\b"
)
_COLOR_ACTION = re.compile(
    r"\b(?:color(?:ir|id[oa]s?|indo|e|a|em|am|iz\w*|acao)|colou?r(?:ful|ed|ing))\b"
)
_TEXT_TARGET = re.compile(
    r"\b(?:textos?|letras?|palavras?|nomes?|frases?|tabelas?|celulas?|colunas?|"
    r"linhas?|titulos?|fontes?|respostas?|markdown|text|letters?|words?|names?|"
    r"sentences?|tables?|cells?|headings?)\b"
)
_FORMAT_ACTION = re.compile(
    r"\b(?:escrev\w*|format\w*|renderiz\w*|destac\w*|pint\w*|"
    r"use|utiliz\w*|deix\w*|write|make|highlight|display)\b"
)
_NON_TEXT_TARGET = re.compile(r"\b(?:fotos?|images?|imagem|imagens|pictures?|photos?|fotografias?)\b")
_GENERIC_COLOR = re.compile(r"\b(?:cor|cores|colou?rs?)\b")
_REVISION = re.compile(
    r"\b(?:queria|gostaria|preferia|refac\w*|reformat\w*|corrij\w*|troqu\w*|"
    r"mud\w*|anterior|mesm[oa]s?|consegue|conseguiria|em vez|instead|again)\b"
)
# Only incomplete/elliptical replies, not questions with a new concrete subject.
# Bound length and adjacency; no preference is persisted.
_ELLIPTICAL = re.compile(
    r"^(?:(?:mas|e|entao|enfim|bom|bem|pois|agora)\s+)*(?:"
    r"(?:que pena|uma pena|lamentavel|entendi|entendo|certo|ok)(?:\s+(?:ne|mesmo|entao))?|"
    r"(?:eu\s+)?(?:gostaria|queria|preferia|desejava)(?:\s+(?:muito|tanto|mesmo|disso|assim))*|"
    r"(?:(?:me\s+)?(?:explique|explica|diga|diz|mostre)(?:\s+(?:exatamente|melhor|direito))?\s+)?"
    r"(?:por\s*que|como)(?:\s+(?:vc|voce|isso|isto|ele|ela))?\s+"
    r"(?:nao|n)\s+(?:consegue|conseguiu|pode|funciona|funcionou|da)(?:\s+(?:mesmo|entao|ne))?|"
    r"(?:fac[ao]|faz|faca|repita|repete|tente|tenta|mostre)\s+(?:o mesmo|a mesma coisa|isso|assim)"
    r"(?:\s+.{1,80})?|"
    r"(?:do mesmo jeito|da mesma forma|de novo|outra vez|mais uma vez)"
    r")$"
)


def _normalize(text: str) -> str:
    value = unicodedata.normalize("NFKD", text or "")
    value = "".join(ch for ch in value if not unicodedata.combining(ch)).casefold()
    value = re.sub(r"\s*/(?:no_think|think)\s*$", "", value)
    return " ".join(value.split()).strip(" ?!.,;:")


def requests_colored_text(question: str) -> bool:
    text = _normalize(question)
    target = bool(_TEXT_TARGET.search(text))
    if _COLOR_ACTION.search(text):
        return target or not _NON_TEXT_TARGET.search(text)
    if not _COLOR_WORD.search(text):
        return False
    return target or (
        bool(_FORMAT_ACTION.search(text)) and not _NON_TEXT_TARGET.search(text)
    ) or bool(_GENERIC_COLOR.search(text) and re.search(r"\b(?:cada|diferentes|distintas|different)\b", text))


def color_followup_candidate(question: str) -> bool:
    text = _normalize(question)
    return bool(
        (len(text) <= 160 and _ELLIPTICAL.fullmatch(text))
        or (requests_colored_text(text) and _REVISION.search(text))
    )


def color_followup_anchor(previous_questions: list[str], question: str) -> int | None:
    """Return the adjacent color-topic anchor, stopping at a new subject."""
    if not color_followup_candidate(question):
        return None
    lower = max(0, len(previous_questions) - COLOR_LOOKBACK_TURNS)
    for index in range(len(previous_questions) - 1, lower - 1, -1):
        previous = previous_questions[index]
        if requests_colored_text(previous):
            return index
        if not color_followup_candidate(previous):
            break
    return None


# Questions about the application's actual chat renderer are closed local
# capability questions, not requests to generate arbitrary content.
_CHAT_COLOR_CAPABILITY = re.compile(
    r"(?:(?:a alexia|vc|voce) )?(?:(?:nao|n) )?(?:consegue|pode|sabe) "
    r"(?:mesmo )?(?:colorir|pintar|dar cor (?:a|ao|as)) "
    r"(?:(?:um|o|os|as|uma|a) )?(?:textos?|letras?|palavras?|frases?)"
    r"(?: (?:no chat|na conversa|nas respostas))?"
)
_COLOR_REGRET = re.compile(r"(?:que pena|uma pena)(?: (?:ne|mesmo))?")
_COLOR_WISH = re.compile(
    r"(?:mas )?(?:eu )?(?:gostaria|queria|preferia)(?: (?:muito|tanto|mesmo|disso|assim))*"
)
_COLOR_WHY = re.compile(
    r"(?:(?:mas|enfim|entao|e) )*(?:(?:me )?(?:explique|explica|diga)"
    r"(?: (?:exatamente|melhor|direito))? )?por *que "
    r"(?:(?:vc|voce|a alexia|isso) )?(?:nao|n) "
    r"(?:consegue|conseguiu|pode|funciona|funcionou)(?: mesmo)?"
)
_COLOR_DEMO = "[color=red]vermelho[/color], [color=blue]azul[/color] e [color=green]verde[/color]."


def chat_color_reply(question: str, history=None) -> str | None:
    """Answer specific chat-renderer questions; never inherit across a topic change."""
    text = _normalize(question)
    explicit_why = re.fullmatch(r"por *que (?:(?:vc|voce|a alexia) )?(?:consegue ou nao consegue|"
                                r"consegue|nao consegue|pode ou nao pode) colorir "
                                r"(?:(?:um|o|as|a) )?(?:textos?|letras?|palavras?|frases?)"
                                r"(?: (?:no chat|na conversa|nas respostas))?", text)
    if explicit_why:
        return ("O modelo produz marcadores de cor e a interface do chat aplica a cor às letras. "
                "Veja: " + _COLOR_DEMO + " O console Python exibe texto simples.")
    if _CHAT_COLOR_CAPABILITY.fullmatch(text):
        return "Sim! Consigo colorir as letras nas mensagens do chat. Por exemplo: " + _COLOR_DEMO
    if not any(pattern.fullmatch(text) for pattern in (_COLOR_REGRET, _COLOR_WISH, _COLOR_WHY)):
        return None
    previous = [item["content"] for item in (history or [])
                if item.get("role") == "user" and isinstance(item.get("content"), str)]
    # A real capability question must occur in this adjacent chain, not merely
    # an unrelated reference to a color, image, program or emotional subject.
    for question in reversed(previous[-COLOR_LOOKBACK_TURNS:]):
        prior = _normalize(question)
        if _CHAT_COLOR_CAPABILITY.fullmatch(prior):
            break
        if not any(pattern.fullmatch(prior) for pattern in (_COLOR_REGRET, _COLOR_WISH, _COLOR_WHY)):
            return None
    else:
        return None
    if _COLOR_REGRET.fullmatch(text):
        return "Na verdade, o recurso já está disponível no chat."
    if _COLOR_WISH.fullmatch(text):
        return "Dá para fazer, sim! " + _COLOR_DEMO
    return ("O modelo produz o texto com marcadores de cor; a interface do chat interpreta "
            "esses marcadores e aplica a cor às letras. Esse recurso funciona aqui: "
            + _COLOR_DEMO + " O console Python, por outro lado, exibe texto simples.")
