"""Conservative positive evidence for automatic public-information retrieval.

Time words indicate when something happens, not whether the user wants us
to retrieve external facts. Uncertain utterances stay with the local model;
explicit search and privacy policy remain separate in the coordinator.
Inputs are normalized by the caller; the original message is never rewritten.
"""
import re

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
