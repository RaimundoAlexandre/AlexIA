"""Bounded public context from user turns, never from generated assertions."""
import re
from backend.analysis.research_intent import normalize_place_text as norm, request_frame

_SHORT_LOOKUP = re.compile(
    r"^(?:(?:voce|vc) )?(?:conhece|sabe quem e|quem e|quem foi|me fale sobre|fale sobre) "
    r"(?:a |o )?[\w'-]+(?: [\w'-]+){0,3}[?!.]*$")
_DEPENDENT = re.compile(
    r"^(?:tambem conhecid[oa] como|e um[ao]? |fica |e da |e do |e de |qual (?:seu|sua)|"
    r"(?:eu )?te perguntei sobre|(?:eu )?falei sobre|(?:eu )?me referi a|"
    r"e (?:ele|ela)|eai(?:,)?|e ai(?:,)?|conseguiu verificar)\b")
_PUBLIC_ANCHOR = re.compile(
    r"\b(?:anime|manga|filme|serie|jogo|livro|obra|personagem|cidade|municipio|praia|"
    r"linguagem|software|empresa|banda|artista|universidade|pais)\b")


def context_for(text, history, *, eligible):
    """Offer context only to dependent questions or short ambiguous names."""
    if not eligible(text):
        return None
    query = request_frame(norm(text))
    dependent = bool(_DEPENDENT.match(query))
    if not dependent and not _SHORT_LOOKUP.fullmatch(query):
        return None
    turns = []
    for message in reversed((history or [])[-8:]):
        if message.get("role") != "user":
            continue
        value = message.get("content") or ""
        if not eligible(value):
            break
        turns.append(value)
        if _PUBLIC_ANCHOR.search(norm(value)):
            return " ".join(reversed(turns))[:400]
        if len(turns) >= 2:
            break
    return None
