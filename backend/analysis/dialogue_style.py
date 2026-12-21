"""Shared boundaries for topic continuity and answer style."""
import re
import unicodedata


_BRIEF = re.compile(
    r"(?:(?:pfv?|por favor),? )?(?:sempre )?responda (?:minhas perguntas )?"
    r"(?:sempre )?(?:de forma (?:resumida|breve|curta)|resumidamente)"
    r"(?:,? a ?menos que eu peca mais (?:informacoes|detalhes))?[?!.]*"
)

_FORMAT_ONLY = re.compile(
    r"(?:(?:pfv?|por favor),? )?(?:responda|responde|seja)"
    r" (?:sempre )?(?:mais breve|breve|mais direto|em poucas palavras|em topicos|"
    r"em (?:[1-9]|duas|tres) linhas)[?!.]*"
)
_METHOD_FOLLOWUP = re.compile(r"(?:e )?como (?:eu )?(?:faco|fazer) (?:isso|isto)(?: nele| nela)?[?!.]*")


def _plain(value):
    if not isinstance(value, str) or len(value) > 200:
        return ""
    text = unicodedata.normalize("NFKD", value.casefold())
    return " ".join("".join(c for c in text if not unicodedata.combining(c)).split())



def response_line_preference(value):
    """Explicit recurring line limit, not a one-off formatting request."""
    text = _plain(value).replace("daproxima ", "da proxima ").replace("amenos ", "a menos ").replace("amenas ", "a menos ")
    text = re.sub(r"^(?:bacana|otimo|legal|perfeito|beleza)[,!. ]+", "", text)
    number_words = {"um": "1", "uma": "1", "dois": "2", "duas": "2", "tres": "3",
                    "quatro": "4", "cinco": "5", "seis": "6", "sete": "7",
                    "oito": "8", "nove": "9", "dez": "10"}
    text = re.sub(r"\b(" + "|".join(number_words) + r")(?= linhas?\b)",
                  lambda m: number_words[m[1]], text)
    text = re.sub(r"^responda sempre ", "sempre responda ", text)
    text = text.replace("em ate ", "em no maximo ").replace(", salvo quando eu pedir ", ", a menos que eu peca ")
    match = re.fullmatch(
        r"(?:da proxima vez|nas proximas respostas|sempre|mantenha uma regra(?: clara)? de me) "
        r"(?:responda|resuma|responder) (?:em |com )?"
        r"(?:no maximo (?P<a>[1-9]|1[0-9]|20) linhas?|(?P<b>[1-9]|1[0-9]|20) linhas? no maximo)"
        r"(?:,? a menos que (?:eu peca (?:mais |novas )?(?:informacoes?|detalhes)|"
        r"seja (?:explicitamente )?necessario(?: ou que eu peca (?:mais |novas )?(?:informacoes?|detalhes))?))?[.!?]*",
        text,
    )
    return int(match["a"] or match["b"]) if match else None

def style_only(value):
    text = _plain(value)
    return bool(_BRIEF.fullmatch(text) or _FORMAT_ONLY.fullmatch(text) or response_line_preference(value))


def brief_request(text):
    return "sempre" in text and style_only(text)


def recent_brief_request(history):
    for item in reversed((history or [])[-10:]):
        value = item.get("content")
        if item.get("role") == "user" and isinstance(value, str) and len(value) <= 200:
            if brief_request(value.casefold()):
                return True
    return False


def method_followup(question):
    return bool(_METHOD_FOLLOWUP.fullmatch(_plain(question)))


def subject_history(history):
    """Remove whole style-only turns from a bounded copy, never assistant facts alone."""
    selected = []
    skip = False
    for item in (history or [])[-10:]:
        if item.get("role") == "user":
            skip = style_only(item.get("content"))
        if not skip:
            selected.append(item)
    return selected
