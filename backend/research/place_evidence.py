"""Local checks on municipal evidence; no extra search or inference."""
import re

from backend.analysis.research_intent import BRAZILIAN_STATES, normalize_place_text


_DISTANCE = re.compile(
    r"(?<![\w.,])([0-9]+(?:[.,][0-9]+)*)\s*(km|quilometros?|kilometros?|metros?|m)\b(?!\s*(?:/|\^|por hora|quadrados?|cubicos?))"
)


def _distances(text):
    plain = normalize_place_text(text.replace("*", "").replace("`", ""))
    return {(number, "m" if unit.startswith("m") else "km")
            for number, unit in _DISTANCE.findall(plain)}


def distances_supported(answer, excerpts):
    """Never turn a count, year or different unit into a distance."""
    required = _distances(answer)
    if not required:
        return True
    for excerpt in excerpts:
        required.difference_update(_distances(excerpt))
        if not required:
            return True
    return False


# A short, affirmative relation can be answered without generating extra claims.
_NAME = r"[A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ]+(?: (?:d[aeo]s? )?[A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ]+){0,4}"
_BEACH = rf"[Pp]raia (?:d[aeo]s? )?{_NAME}"
_BEACH_FIRST = re.compile(
    rf"(?:[Aa] )?(?P<beach>{_BEACH}) (?:fica|está localizada|está situada) "
    rf"(?:em|no município de) (?P<city>{_NAME})"
)
_CITY_FIRST = re.compile(
    rf"(?:[Ee]m (?P<city>{_NAME})(?:, (?:no|na) (?P<state>{_NAME}))?, fica a|"
    rf"(?P<subject>{_NAME}) abriga a) (?P<beach>{_BEACH})"
)


def single_beach_reply(question, metadata):
    """Use only complete sentences from selected sources and existing citation IDs."""
    if not re.search(r"\b(?:uma|alguma) praia\b", normalize_place_text(question)):
        return None
    return _verified_beaches(metadata, 1)


def beach_reply(question, metadata):
    """Return only attributable names, with no model fallback for missing facts."""
    text = normalize_place_text(question)
    limit = 1 if re.search(r"\b(?:uma|alguma) praia\b", text) else 2 if "duas" in text else 3
    return (_verified_beaches(metadata, limit)
            or "Não consegui confirmar nas fontes quais praias ficam nesse município.")


def _verified_beaches(metadata, limit):
    target = metadata.get("place_target")
    if not target or len(target) != 2 or not metadata.get("factual_place"):
        return None
    if not any(p in str(metadata.get("provider")).lower() for p in ("tavily", "google")):
        return None
    visible = metadata.get("model_source_ids") or []
    candidates = {}
    matched = set()
    for source in metadata.get("sources") or []:
        if not isinstance(source, dict) or source.get("shown_to_model") is False:
            continue
        key = source.get("citation_id")
        number = source.get("citation_number")
        if (key not in visible or not re.fullmatch(r"S[0-9]{2}", str(key))
                or type(number) is not int or number < 1):
            continue
        excerpt = str(source.get("model_evidence", source.get("snippet")) or "")
        for sentence in re.split(r"(?<=[.!?])\s+", excerpt):
            if len(sentence) > 180 or not sentence.endswith("."):
                continue
            clause = sentence[:-1].strip()
            match = _BEACH_FIRST.fullmatch(clause) or _CITY_FIRST.fullmatch(clause)
            if not match:
                continue
            state = match.groupdict().get("state")
            city = match["city"] or match["subject"]
            beach = match["beach"]
            label = normalize_place_text(beach)
            if (normalize_place_text(city) != target[0]
                    or (state and normalize_place_text(state) != BRAZILIAN_STATES.get(target[1]))):
                candidates[label] = None
            else:
                matched.add(label)
                candidates.setdefault(label, f"A {beach[0].upper()}{beach[1:]} fica em {city}. [[SRC:{key}]]")
    replies = [reply for reply in candidates.values() if reply]
    if matched and not replies:
        return "As fontes divergem sobre a localização da praia. Não consegui confirmar o município."
    return "\n".join(replies[:limit]) or None
