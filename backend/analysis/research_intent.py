"""Conservative positive evidence for automatic public-information retrieval.

Time words indicate when something happens, not whether the user wants us
to retrieve external facts. Uncertain utterances stay with the local model;
explicit search and privacy policy remain separate in the coordinator.
Inputs are normalized by the caller; the original message is never rewritten.
"""
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

_DISCOURSE = re.compile(r"^(?:(?:agora|entao|enfim|bom|bem|e|por hoje|por favor|pf)\s*[,;:]?\s+)+")
_QUERY = re.compile(
    r"^(?:(?:eu\s+)?(?:quero|preciso|gostaria)\s+(?:de\s+)?(?:saber|conhecer)\s+|"
    r"(?:(?:vc|voce)\s+)?(?:(?:pode|poderia|consegue)\s+)?"
    r"(?:qual|quais|quanto|quantos|quanta|quantas|quem|quando|onde|"
    r"em que ano|que horas|que dia|o que aconteceu|o que esta acontecendo|vai chover|vai fazer (?:frio|calor)|chovera|"
    r"como (?:esta|estao|anda|andam)|e verdade que|"
    r"(?:me\s+)?(?:diga|dizer|informe|informar|conte|contar|fale|falar|mostre|mostrar)|"
    r"explique|explicar|liste|listar|compare|comparar|verifique|verificar|pesquise|pesquisar|procure|busque|encontre|localize|faca uma pesquisa|realize uma pesquisa))\b"
)
# Display requests can mention information-like words as literal content.
_PRESENTATION = re.compile(
    r"^(?:(?:vc|voce)\s+)?(?:(?:pode|poderia|consegue)\s+)?"
    r"(?:me\s+)?(?:mostre|mostrar|escreva|escrever|fale|diga|repita)\s+"
    r"(?:(?:o|a|os|as|um|uma)\s+)?(?:palavra|frase|emoji|emoticon|letra|simbolo|desenho)\b"
)
# Standalone retrieval objects; not arbitrary occurrences in declarations.
_LOOKUP_OBJECT = re.compile(
    r"^(?:(?:o|a|os|as)\s+)?(?:cotacao|taxa de cambio|preco|previsao do tempo|"
    r"temperatura|noticias?|placar|horario|historia (?:de|do|da)|origem (?:de|do|da))\b"
)
_TIME = re.compile(
    r"\b(?:agora|hoje|atualmente|neste momento|em tempo real|"
    r"atual|atuais|mais recente(?:s|mente)?|ultim[oa]s?)\b"
)
_DYNAMIC_OBJECT = re.compile(
    r"\b(?:cotacao|taxa|preco|valor|temperatura|clima|previsao do tempo|chover|chovera|frio|calor|"
    r"noticias?|horas?|horario|data|placar|presidente|governador|prefeito|"
    r"transito|resultado (?:do|da|dos|das)|versao|lancad[oa]s?|"
    r"lancamento|acontecendo|aconteceu|venceu|ganhou|eleit[oa]s?)\b"
)
# Requests to create an artifact can genuinely require live input. Require
# an explicit data dependency, not a temporal word embedded in its content.
_DATA_DEPENDENCY = re.compile(
    r"^(?:desenhe|crie|gere|faca|monte|produza|elabore)\b.{0,180}"
    r"\b(?:com|usando|a partir de)\s+(?:o|a|os|as)?\s*"
    r"(?:cotacao|preco|temperatura|noticias?|placar|dados)\b"
)


def request_frame(text: str) -> str:
    return _DISCOURSE.sub("", text.strip())


def information_request(text: str) -> bool:
    query = request_frame(text)
    return bool(_DATA_DEPENDENCY.match(query) or (not _PRESENTATION.match(query)
                and (_QUERY.match(query) or _LOOKUP_OBJECT.match(query))))


def current_information_request(text: str) -> bool:
    query = request_frame(text)
    return bool(information_request(text) and _TIME.search(text)
                and _DYNAMIC_OBJECT.search(query))


# Specific public-history detail requests require evidence, not merely
# language-model recall. Creative stories and personal subjects stay out.
_HISTORICAL_DETAIL = re.compile(
    r"\b(?:(?:curiosidades?|fatos?|acontecimentos?|eventos?|dados) histor(?:ic[oa]s?)"
    r"|curiosidades? sobre (?:a )?historia|fundador(?:a|es|as)?|fundacao)\b"
)
_SUMMARY_REQUEST = re.compile(r"^(?:faca|gere|escreva|elabore) (?:um )?resumo\b")
_NON_PUBLIC_HISTORY = re.compile(
    r"\b(?:fictici[oa]s?|inventad[oa]s?|imaginari[oa]s?|"
    r"(?:meu|minha|nosso|nossa) (?:projeto|empresa|familia|vida|historia))\b"
)


def historical_detail_request(text: str) -> bool:
    query = request_frame(text)
    return bool(
        (information_request(text) or _SUMMARY_REQUEST.match(query))
        and _HISTORICAL_DETAIL.search(query)
        and not _NON_PUBLIC_HISTORY.search(query)
    )


_PLACE_LOOKUP = re.compile(
    r"^(?:(?:voce|vc) )?(?:(?:pode|poderia) )?(?:conhece|(?:me )?(?:fale|falar|conte|contar|diga|dizer) (?:um pouco )?sobre|"
    r"o que (?:(?:voce|vc) )?sabe sobre) (?:a |o )?"
    r"(?:cidade|municipio) (?:de |do |da )?(?P<place>[^?!;]{2,100})[?!.]*$"
)


# Brazilian state names are qualifiers, not part of a municipality name.
BRAZILIAN_STATES = {
    "ac": "acre", "al": "alagoas", "ap": "amapa", "am": "amazonas", "ba": "bahia",
    "ce": "ceara", "df": "distrito federal", "es": "espirito santo", "go": "goias",
    "ma": "maranhao", "mt": "mato grosso", "ms": "mato grosso do sul", "mg": "minas gerais",
    "pa": "para", "pb": "paraiba", "pr": "parana", "pe": "pernambuco", "pi": "piaui",
    "rj": "rio de janeiro", "rn": "rio grande do norte", "rs": "rio grande do sul",
    "ro": "rondonia", "rr": "roraima", "sc": "santa catarina", "sp": "sao paulo",
    "se": "sergipe", "to": "tocantins",
}
_STATE_BY_NAME = {name: code for code, name in BRAZILIAN_STATES.items()}
_STATE_SUFFIX = re.compile(
    r"\s*(?:[,–-]\s*|\s+(?:tambem\s+)?(?:no|na|em|do|da)\s+)"
    r"(?P<state>" + "|".join(sorted([*BRAZILIAN_STATES, *_STATE_BY_NAME], key=len, reverse=True)) + r")$"
)
_PLACE_NAME = re.compile(r"[a-z]+(?:[ '-][a-z]+){0,7}")


def normalize_place_text(value: str) -> str:
    return " ".join("".join(c for c in unicodedata.normalize("NFKD", value.casefold())
                            if not unicodedata.combining(c)).split())


@lru_cache(maxsize=1)
def municipality_index() -> dict[str, tuple[str, ...]]:
    result: dict[str, set[str]] = {}
    try:
        with (Path(__file__).parent / "data" / "municipios.tsv").open(encoding="utf-8") as file:
            for line in file:
                name, _, uf = line.rstrip("\n").partition("\t")
                if uf.lower() in BRAZILIAN_STATES:
                    result.setdefault(normalize_place_text(name), set()).add(uf.lower())
    except OSError:
        return {}
    return {name: tuple(sorted(states)) for name, states in result.items()}


_NAMED_LOOKUP = re.compile(
    r"^(?:(?:voce|vc) )?(?:(?:pode|poderia) )?"
    r"(?:conhece|conhecer|(?:pesquise|pesquisar|busque|procure|saber) sobre|(?:me )?(?:fale|falar|conte|contar|diga|dizer) "
    r"(?:(?:um pouco |(?:um |uma )?(?:fato|curiosidade)(?: historico| historica| interessante)? )?sobre)|"
    r"o que (?:(?:voce|vc) )?sabe sobre) (?P<place>[^?!;]{2,100})[?!.]*$"
)


def place_summary_request(text: str) -> bool:
    text = normalize_place_text(text)
    return bool(
        re.search(r"\b(?:(?:as|essas|estas|aquelas) (?:duas|2) cidades|(?:duas|2) cidades (?:citadas|mencionadas|anteriores))\b", text)
        and re.search(r"\b(?:resumo|resuma|fontes|referi|mencionando|compare|comparacao)\b", text)
        or re.search(r"\bfontes por cidade\b", text)
    )


def place_format_request(text: str) -> bool:
    text = normalize_place_text(text)
    if re.fullmatch(r"(?:(?:por favor|pf)[, ]+)?(?:deixe|deixar|torne|faca|refaca|reformate|organize) "
                    r"(?:a |essa |esta )?(?:apresentacao|formatacao|resposta|resumo) "
                    r"(?:mais )?(?:bonita|bonito|organizada|organizado|visual|clara|claro)(?:[,. ]+(?:por favor|pf))?[?!.]*", text):
        return True
    return bool(re.search(r"\bfontes\b", text)
                and not re.search(r"\bfontes? de (?:energia|alimentacao|agua|renda)\b", text)
                and re.search(r"\b(?:exagero|menos|reduza|reduzir|somente|apenas|bonita|bonito|suficiente)\b", text))


def public_place_subject(text: str) -> tuple[str, str] | None:
    """Explicit locality or standalone municipality + state; strip qualifiers."""
    query = request_frame(text).strip(" ?!.")
    query = re.sub(r"^(?:(?:eu )?(?:quero|gostaria|preciso) que (?:(?:voce|vc) )?)", "", query)
    query = re.sub(r"^(?:(?:eu )?gostaria de )(?=(?:saber|conhecer|me falar))", "", query)
    explicit = _PLACE_LOOKUP.fullmatch(query)
    named = _NAMED_LOOKUP.fullmatch(query)
    match = explicit or named
    if (
        _NON_PUBLIC_HISTORY.search(text)
        or re.search(r"\b(?:onde moro|em que moro|que mencionei|que falei|"
                     r"do meu livro|no meu livro|da minha historia|fictici[oa]|"
                     r"imaginari[oa]|inventad[oa])\b", text)
    ):
        return None
    place = match.group("place").strip(" .") if match else query
    if named and not explicit:
        place = re.sub(r"^(?:a |o )?(?:cidade|municipio) (?:de |do |da )?", "", place)
    place = re.sub(r"\s+(?:e )?(?:pf|por favor)[, ]*resuma$", "", place)
    suffix = _STATE_SUFFIX.search(place)
    state = ""
    if suffix:
        value = suffix.group("state")
        state = _STATE_BY_NAME.get(value, value)
        place = place[:suffix.start()].strip()
    index = municipality_index()
    # A UF separated only by whitespace is accepted for a catalogued name.
    if not state:
        abbreviated = re.fullmatch(r"(.+) ([a-z]{2})", place)
        if abbreviated and abbreviated.group(2) in index.get(abbreviated.group(1), ()):
            place, state = abbreviated.groups()
    if not _PLACE_NAME.fullmatch(place) or re.match(r"(?:onde|que|qual|esta|essa|aquela|meu|minha|nosso|nossa)\b", place):
        return None
    if not explicit:
        if not named and not state:
            return None
        if re.search(r"\b(?:eu|voce|vc|moro|resido|nasci|estou|trabalho|endereco|nome)\b", place):
            return None
        if not state and place not in index:
            return None
    if not state and len(index.get(place, ())) == 1:
        state = index[place][0]
    return place, state


def public_place_fact_request(text: str) -> bool:
    return public_place_subject(text) is not None


# Bare names are ambiguous without an established topic. Infer a locality
# only in a short, uninterrupted sequence of explicitly geographic questions.
_BARE_PLACE = re.compile(
    r"^(?:(?:voce|vc) )?(?:conhece|(?:me )?(?:fale|conte|diga) (?:um pouco )?sobre)"
    r" (?P<place>[^\W\d_]+)(?:\s+(?:e )?(?:pf|por favor)[, ]*resuma)?[?!.]*$",
    re.IGNORECASE,
)


_SAME_STATE = re.compile(
    r"^e\s+(?:a cidade de\s+)?(?P<name>[\w'-]+(?:\s+[\w'-]+){0,7}?)"
    r",?\s+(?:que fica\s+)?(?:também\s+|tambem\s+)?no mesmo estado[?!.]*$",
    re.IGNORECASE,
)


def contextual_place_query(question: str, history: list[dict] | None) -> str | None:
    def normalize(value: str) -> str:
        return "".join(c for c in unicodedata.normalize("NFKD", value)
                       if not unicodedata.combining(c))

    def bare(value: str):
        match = _BARE_PLACE.fullmatch(normalize(value).strip())
        if match and match.group("place")[0].isupper():
            return match.group("place")
        return None

    # Use apenas o último pedido público do usuário. Nunca herde uma UF
    # inventada pela resposta anterior nem envie o histórico para a busca.
    same = _SAME_STATE.fullmatch(question.strip()) if len(question) <= 160 else None
    if same:
        previous = next((item.get("content") for item in reversed(history or [])
                         if item.get("role") == "user"), None)
        if not previous:
            return None
        anchor = public_place_subject(normalize_place_text(previous))
        name = " ".join(same["name"].split())
        index = municipality_index()
        if (anchor and anchor[1] in index.get(anchor[0], ())
                and anchor[1] in index.get(normalize_place_text(name), ())):
            return f"Me fale sobre a cidade de {name}, {anchor[1].upper()}"
        return None

    name = bare(question)
    if not name:
        return None
    recent = [str(item.get("content") or "") for item in (history or [])
              if item.get("role") == "user"][-3:]
    for previous in reversed(recent):
        if public_place_subject(normalize(previous).casefold()):
            return "Me fale sobre a cidade de " + name
        if not bare(previous):
            break
    return None
