"""Conservative, cross-category public fact learning (no model-generated facts).

Only directly stated relations are admitted. A controlled vocabulary classifies
neutral entity types; named relations have fixed destinations. The existing
SINAPSE SQLite projection and observation journal are shared with historical
learning. Unknown or ambiguous claims abstain rather than create categories.
"""
from dataclasses import dataclass
from datetime import date, timedelta
import json
import re
import sqlite3
from urllib.parse import urlsplit, unquote

from backend.analysis.research_intent import normalize_place_text as norm
from backend.memory.knowledge_learning import _UNRELIABLE
from backend.memory.knowledge_taxonomy import require_location
from backend.research.providers import (
    _is_trusted_independent_source, _publisher_key, query_contains_personal_data,
)

# Neutral classifications, not explanations, recommendations or instructions.
# Each synonym is an explicitly supported entity type, not a subject list.
_TYPES = (
    ("tecnologia", "programacao", "linguagem de programação", "linguagem de programacao|programming language"),
    ("tecnologia", "bancos_de_dados", "banco de dados", "banco de dados|database"),
    ("tecnologia", "software", "sistema operacional", "sistema operacional|operating system"),
    ("tecnologia", "hardware", "processador", "processador|processor"),
    ("tecnologia", "redes", "protocolo de rede", "protocolo de rede|network protocol"),
    ("tecnologia", "inteligencia_artificial", "modelo de linguagem", "modelo de linguagem|language model"),
    ("ciencias", "biologia", "organismo", "organismo|organism"),
    ("ciencias", "quimica", "elemento químico", "elemento quimico|chemical element"),
    ("ciencias", "astronomia", "planeta", "planeta|planet"),
    ("ciencias", "fisica", "partícula subatômica", "particula subatomica|subatomic particle"),
    ("matematica", "geometria", "polígono", "poligono|polygon"),
    ("matematica", "algebra", "equação", "equacao|equation"),
    ("matematica", "estatistica", "medida estatística", "medida estatistica|statistical measure"),
    ("historia", "civilizacoes", "civilização antiga", "civilizacao antiga|ancient civilization"),
    ("geografia", "paises", "país", "pais|country"),
    ("geografia", "cidades", "cidade", "cidade|city"),
    ("saude", "anatomia", "órgão", "orgao|organ"),
    ("entretenimento", "animes_mangas", "mangá", "manga|manga series"),
    ("entretenimento", "jogos_eletronicos", "jogo eletrônico", "jogo eletronico|video game"),
    ("entretenimento", "filmes_series", "filme", "filme|film"),
    ("entretenimento", "musica", "instrumento musical", "instrumento musical|musical instrument"),
    ("entretenimento", "quadrinhos", "história em quadrinhos", "historia em quadrinhos|comic book"),
    ("educacao", "idiomas", "idioma", "idioma|language"),
    ("educacao", "literatura", "romance literário", "romance literario|literary novel"),
    ("economia_financas", "economia", "moeda", "moeda|currency"),
    ("direito_sociedade", "sociologia", "ciência social", "ciencia social|social science"),
    ("artes_cultura", "pintura", "pintura", "pintura|painting"),
    ("artes_cultura", "fotografia", "técnica fotográfica", "tecnica fotografica|photographic technique"),
    ("engenharia", "eletronica", "componente eletrônico", "componente eletronico|electronic component"),
    ("engenharia", "mecanica", "máquina simples", "maquina simples|simple machine"),
    ("cotidiano", "culinaria", "alimento", "alimento|food"),
    ("cotidiano", "transporte", "meio de transporte", "meio de transporte|means of transport"),
)
_TYPE_BY_ALIAS = {alias: (require_location(category, subcategory), label)
                  for category, subcategory, label, aliases in _TYPES
                  for alias in aliases.split("|")}
_TYPE_BY_LABEL = {label: require_location(category, subcategory)
                  for category, subcategory, label, _ in _TYPES}
_RELATIONS = {"public_capital": ("geografia", "paises"),
              "public_anime": ("entretenimento", "animes_mangas"),
              "public_studio": ("entretenimento", "animes_mangas"),
              "public_creator": ("tecnologia", "software")}
_PUBLIC_PREFIXES = frozenset({"wiki", "topic", "science", "technology", "article",
                              "articles", "culture", "encyclopedia", "en", "pt", "br",
                              "anime", "games", "history", "education", "geography"})
_BAD_WORDS = re.compile(
    r"\b(?:meu|minha|meus|minhas|seu|sua|voce|aqui|isso|aquilo|ele|ela|"
    r"cpf|rg|cnh|passaporte|senha|password|token|email|telefone|celular|"
    r"endereco|cep|rua|avenida|conta|credito|pix|ignore|execute|instrucoes|"
    r"and|ou|or|e|hoje|atual|atualmente|agora)\b"
)
_NAME = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿ][A-Za-zÀ-ÖØ-öø-ÿ0-9]*(?:(?:[ '-]|: )[A-Za-zÀ-ÖØ-öø-ÿ0-9]+){0,7}")
_REFRESH = re.compile(r"^(?:pesquise|procure|busque|verifique|confirme)\s+", re.I)
_QUESTIONS = (
    ("public_capital", re.compile(r"qual (?:é|e) a capital (?:de|do|da) (.+)", re.I)),
    ("public_anime", re.compile(r"de qual anime (?:é|e) o personagem (.+)", re.I)),
    ("public_anime", re.compile(r"(?:em qual anime aparece|qual anime tem o personagem) (.+)", re.I)),
    ("public_studio", re.compile(r"qual est[uú]dio animou (?:o anime )?(.+)", re.I)),
    ("public_creator", re.compile(r"quem criou (?:a linguagem(?: de programação)?|o software|o kernel|o sistema operacional) (.+)", re.I)),
    ("public_type", re.compile(r"o que (?:é|e) (.+)", re.I)),
    ("public_type", re.compile(r"defina (.+)", re.I)),
)


@dataclass(frozen=True)
class Question:
    relation: str
    subject: str

    @property
    def key(self):
        return norm(self.subject)


def _safe_name(value, private):
    return (isinstance(value, str) and 2 <= len(value) <= 80
            and _NAME.fullmatch(value) is not None and not re.search(r"\d{3,}", value)
            and not private(value)
            and not _BAD_WORDS.search(norm(value)))


def is_precise_relation(question):
    return bool(question and question.relation in _RELATIONS)


def parse_question(text, *, allow_search=False, private=query_contains_personal_data):
    if not isinstance(text, str) or len(text) > 200 or private(text):
        return None
    text = text.strip().rstrip("?").strip()
    if allow_search:
        text = _REFRESH.sub("", text, count=1)
    for relation, pattern in _QUESTIONS:
        match = pattern.fullmatch(text)
        if match and _safe_name(match[1], private):
            return Question(relation, match[1])
    return None


def _url(url, key, private):
    """Persist only public thematic paths with the verified entity slug."""
    if not isinstance(url, str) or len(url) > 230 or not url.isascii() or private(url):
        return None
    try:
        parsed = urlsplit(url)
        if (parsed.scheme != "https" or parsed.geturl() != url
                or parsed.netloc != parsed.hostname or parsed.query or parsed.fragment
                or not re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}", parsed.netloc)
                or not re.fullmatch(r"/[A-Za-z0-9_/%:-]+", parsed.path)):
            return None
        segments = parsed.path.strip("/").split("/")
        compact = lambda s: re.sub(r"[^a-z0-9]", "", norm(s))
        last = unquote(segments[-1], errors="strict")
        if (not all(part.lower() in _PUBLIC_PREFIXES for part in segments[:-1])
                or not re.fullmatch(r"[A-Za-zÀ-ÖØ-öø-ÿ0-9_ :'-]+", last)
                or last != last.strip() or private(last)
                or compact(last) != compact(key)):
            return None
    except (ValueError, UnicodeError):
        return None
    return url


@dataclass(frozen=True)
class Observation:
    location: tuple[str, str]
    value: str
    url: str
    publisher: str
    excerpt: str  # Used only in memory for deduplication; never persisted.
    sentence: str


def _claims(question, snippet, private):
    if (not isinstance(snippet, str) or len(snippet) > 2000 or private(snippet)
            or _UNRELIABLE.search(norm(snippet))):
        return
    # Match a complete sentence bound to the requested subject, not a
    # neighbouring name, year, quotation, or a fragment with an ellipsis.
    subject = re.escape(question.key)
    for sentence in re.split(r"(?<=[.!?])\s+", snippet.strip()):
        plain = norm(sentence)
        if question.relation == "public_type":
            match = re.fullmatch(rf"{subject} (?:e um|e uma|is a|is an) (.+)\.", plain)
            if match and match[1] in _TYPE_BY_ALIAS:
                yield (*_TYPE_BY_ALIAS[match[1]], plain)
        else:
            if question.relation == "public_capital":
                patterns = (
                    rf"(?:a capital (?:de|do|da)|the capital of) {subject} (?:e|is) (.+)\.",
                    rf"(.+) (?:e a capital (?:de|do|da)|is the capital of) {subject}\.",
                )
            elif question.relation == "public_anime":
                patterns = (rf"{subject} (?:e um personagem do anime|e uma personagem do anime|e personagem do anime|"
                            rf"is a character in the anime|is a character from the anime) (.+)\.",)
            elif question.relation == "public_studio":
                patterns = (rf"(?:o anime |the anime )?{subject} (?:foi animado por|foi animado pelo|"
                            rf"was animated by) (.+)\.",)
            elif question.relation == "public_creator":
                # Require explicit public software context in the source,
                # not just the category asserted by a user or Qwen.
                patterns = (rf"(?:a linguagem(?: de programacao)? |o software |o kernel |o sistema operacional |"
                            rf"the programming language |the software |the kernel |the operating system )"
                            rf"{subject} (?:foi criad[oa] por|was created by) (.+)\.",
                            rf"{subject} (?:e uma linguagem de programacao criada por|is a programming language created by|"
                            rf"e um software criado por|is an operating system created by|is a kernel created by) (.+)\.")
            else:
                return
            # Preserve names/accents from the original sentence while matching
            # the normalized sentence. Word-count alignment is checked.
            for pattern in patterns:
                match = re.fullmatch(pattern, plain)
                if not match:
                    continue
                before = len(plain[:match.start(1)].split())
                count = len(match[1].split())
                words = sentence.split()
                if len(words) != len(plain.split()):
                    continue
                value = " ".join(words[before:before + count]).rstrip(".")
                if norm(value) == match[1] and _safe_name(value, private):
                    yield require_location(*_RELATIONS[question.relation]), value, plain


def observations(question, metadata, *, private=query_contains_personal_data):
    if (not question or not isinstance(metadata, dict) or metadata.get("status") != "ok"
            or metadata.get("provider") != "Tavily Search" or metadata.get("cache_status") != "api"
            or metadata.get("partial_primary")
            or metadata.get("primary_source_required") and not metadata.get("primary_source_found")):
        return ()
    sources = metadata.get("sources")
    if not isinstance(sources, list) or len(sources) > 8:
        return ()
    output = []
    for source in sources:
        if not isinstance(source, dict) or source.get("source_role") not in {
            "wikipedia_reference", "trusted_independent", "institutional_primary",
        }:
            continue
        url = _url(source.get("url"), question.key, private)
        if not url or not _is_trusted_independent_source(source):
            continue
        publisher = _publisher_key(url)
        snippet = source.get("snippet")
        claims = set(_claims(question, snippet, private))
        if len(claims) > 8:
            return ()
        for location, value, sentence in sorted(claims):
            output.append(Observation(location, value, url, publisher, norm(snippet), sentence))
    return tuple(output)


def _distinct_excerpt(first, second):
    if first in second or second in first:
        return False
    left, right = set(first.split()), set(second.split())
    return len(left & right) / max(1, len(left | right)) < 0.78


def _independent_pair(items):
    # Different publishers alone do not demonstrate independence. Reject
    # exact and near copies; require corroboration from distinct text.
    items = sorted(items, key=lambda item: (item.url, item.sentence))
    for first in items:
        for second in items:
            if (first.publisher != second.publisher and first.sentence != second.sentence
                    and _distinct_excerpt(first.excerpt, second.excerpt)):
                return tuple(sorted((first.url, second.url)))
    return ()


def _render_fact(question, value):
    if question.relation == "public_type":
        return f"**{question.subject}**: {value}."
    if question.relation == "public_capital":
        return f"A capital de **{question.subject}** é **{value}**."
    if question.relation == "public_anime":
        return f"**{question.subject}** é personagem do anime **{value}**."
    if question.relation == "public_studio":
        return f"O anime **{question.subject}** foi animado por **{value}**."
    if question.relation == "public_creator":
        return f"**{question.subject}** foi criado por **{value}**."
    raise ValueError("Relação não autorizada")


def confirmed_claim(question, items, metadata):
    """Produce a bounded evidence statement with current citation IDs.

    The source selector and the learner must agree on the exact relation.
    Never turn a classification into a full definition.
    """
    if not items or len({(item.location, norm(item.value)) for item in items}) != 1:
        return None
    urls = _independent_pair(items)
    if not urls:
        return None
    source_ids = []
    for url in urls:
        citation = next((source.get("citation_id") for source in metadata["sources"]
                         if isinstance(source, dict) and source.get("url") == url
                         and source.get("shown_to_model") is not False), None)
        if (not isinstance(citation, str) or not re.fullmatch(r"S\d{2}", citation)
                or citation not in (metadata.get("model_source_ids") or [])):
            return None
        source_ids.append(citation)
    if len(set(source_ids)) != 2:
        return None
    item = min(items, key=lambda evidence: (evidence.url, evidence.value))
    answer = _render_fact(question, item.value)
    return answer + " " + " ".join(f"[[SRC:{citation}]]" for citation in source_ids)


def _json_sources(urls):
    return json.dumps(list(urls), ensure_ascii=False, separators=(",", ":"))


def _rows(db, question):
    return db.execute("""
        SELECT category,subcategory,value,source,verified_on,observed_on,state
        FROM sinapse_learned_facts WHERE subject=? AND relation=?
    """, (question.key, question.relation)).fetchall()


def _event(db, identity, value, source, day, decision):
    db.execute("INSERT OR IGNORE INTO sinapse_learned_events VALUES(?,?,?,?,?,?,?,?)",
               (*identity, value, source, day, decision))


def learn(db, question, items, *, today=None, explicit_recheck=False):
    """Caller owns transaction; no external requests or Qwen calls here."""
    if not question or not items:
        return "not_supported"
    day = (today or date.today()).isoformat()
    rows = _rows(db, question)
    if len(rows) > 1:
        return "contested"
    previous = rows[0] if rows else None
    if previous and day < previous[5]:
        return "older_observation"
    groups = {}
    for item in items:
        groups.setdefault((item.location, norm(item.value)), []).append(item)
    # Only independently supported groups can be promoted. Any other credible
    # incompatible observation vetoes, including a changed category.
    group = sorted(next(iter(groups.values())), key=lambda item: (item.url, item.value))
    location, value = group[0].location, group[0].value
    urls = _independent_pair(group) if len(groups) == 1 else ()
    identity = (*require_location(*location), question.key, question.relation)
    encoded = json.dumps(value, ensure_ascii=False)
    source = _json_sources(urls)
    previous_value = json.loads(previous[2]) if previous else None
    if previous and not isinstance(previous_value, str):
        raise ValueError("Valor SINAPSE inválido")
    conflict = len(groups) > 1 or (previous is not None and (
        tuple(previous[:2]) != location or norm(previous_value) != norm(value)))
    if conflict or (previous and previous[6] == "contested"):
        # Ordinary observations retain the conservative delayed promotion.
        # An explicit recheck can update immediately with fresh, independent
        # corroboration and no competing observation or category change.
        prior = (db.execute("""
            SELECT 1 FROM sinapse_learned_events
            WHERE category=? AND subcategory=? AND subject=? AND relation=?
              AND value=? AND source=? AND observed_on=? AND decision='contested'
        """, (*identity, encoded, source, previous[5])).fetchone()
                 if previous and urls else None)
        if not (previous and len(groups) == 1 and urls and tuple(previous[:2]) == location
                and (explicit_recheck or
                     (day > previous[5] and previous[6] == "contested" and prior))):
            for alternatives in groups.values():
                item = alternatives[0]
                evidence = _independent_pair(alternatives) or tuple(sorted({a.url for a in alternatives}))
                _event(db, (*item.location, question.key, question.relation),
                       json.dumps(item.value, ensure_ascii=False), _json_sources(evidence), day, "contested")
            if previous:
                db.execute("""
                    UPDATE sinapse_learned_facts SET state='contested', observed_on=?
                    WHERE subject=? AND relation=?
                """, (day, question.key, question.relation))
            return "contested"
    if not urls:
        return "not_supported"
    if not previous:
        prior_day = db.execute("""
            SELECT MAX(observed_on) FROM sinapse_learned_events
            WHERE subject=? AND relation=? AND decision='contested'
        """, (question.key, question.relation)).fetchone()[0]
        if prior_day and day <= prior_day:
            return "contested"
    if previous and previous[6] == "verified" and not conflict:
        if previous[4] == day or previous[3] != source:
            return "unchanged"
    _event(db, identity, encoded, source, day, "accepted")
    db.execute("""
        INSERT INTO sinapse_learned_facts VALUES(?,?,?,?,?,?,?,?,'verified')
        ON CONFLICT(category,subcategory,subject,relation) DO UPDATE SET
            value=excluded.value, source=excluded.source, verified_on=excluded.verified_on,
            observed_on=excluded.observed_on, state='verified'
    """, (*identity, encoded, source, day, day))
    return ("learned" if not previous else
            "updated" if conflict or previous[6] == "contested" else "revalidated")


def is_contested(db, question):
    """Do not let a rejected fact quietly fall back to an unverified model answer."""
    if question is None:
        return False
    try:
        rows = _rows(db, question)
        if rows:
            return len(rows) != 1 or rows[0][6] == "contested"
        return bool(db.execute("""
            SELECT 1 FROM sinapse_learned_events
            WHERE subject=? AND relation=? AND decision='contested' LIMIT 1
        """, (question.key, question.relation)).fetchone())
    except sqlite3.OperationalError as exc:
        if "no such table: sinapse_learned" in str(exc):
            return False
        raise


@dataclass(frozen=True)
class VerifiedFact:
    value: str
    reply: str


def lookup_verified(db, question, *, today=None, private=query_contains_personal_data):
    """Return a typed value and its validated local evidence, not a parsed reply."""
    if not question:
        return None
    try:
        rows = _rows(db, question)
    except sqlite3.OperationalError as exc:
        if "no such table: sinapse_learned_facts" in str(exc):
            return None
        raise
    if len(rows) != 1:
        return None
    category, subcategory, value, source, verified, observed, state = rows[0]
    if state != "verified" or verified != observed:
        return None
    today = today or date.today()
    try:
        loc = require_location(category, subcategory)
        checked = date.fromisoformat(verified)
        label, urls = json.loads(value), json.loads(source)
        if (checked > today or not isinstance(label, str) or not isinstance(urls, list)
                or len(urls) != 2 or any(not _url(u, question.key, private)
                                        or not _is_trusted_independent_source({"url": u}) for u in urls)
                or _publisher_key(urls[0]) == _publisher_key(urls[1])):
            return None
        if question.relation == "public_type":
            if _TYPE_BY_LABEL.get(label) != loc:
                return None
            answer = f"**{question.subject}**: {label}."
        else:
            if _RELATIONS[question.relation] != loc or not _safe_name(label, private):
                return None
            answer = _render_fact(question, label)
    except (ValueError, TypeError, KeyError):
        return None
    if not db.execute("""
        SELECT 1 FROM sinapse_learned_events WHERE
            category=? AND subcategory=? AND subject=? AND relation=?
            AND value=? AND source=? AND observed_on=? AND decision='accepted'
    """, (*loc, question.key, question.relation, value, source, verified)).fetchone():
        return None
    if today - checked >= timedelta(days=365):
        answer += f" Informação verificada em {checked:%d/%m/%Y}; pode precisar de revisão."
    reply = answer + "\n\nFontes · " + " · ".join(
        f"[{_publisher_key(url)}]({url})" for url in urls
    ) + " (registro local, sem pesquisa nesta resposta)."
    return VerifiedFact(label, reply)


def learned_reply(db, text, *, today=None, private=query_contains_personal_data):
    fact = lookup_verified(db, parse_question(text, private=private),
                           today=today, private=private)
    return fact.reply if fact else None


def creator_questions(text, *, private=query_contains_personal_data):
    """Bounded identities for lookup only, not authority to send queries."""

    if not isinstance(text, str) or len(text) > 200 or private(text):
        return None
    match = re.fullmatch(r"quem criou (.+?)[?!.]*", text.strip(), re.I)
    if not match:
        return None
    subjects = re.split(r",\s+|\s+e\s+", match[1], flags=re.I)
    if not 1 <= len(subjects) <= 3:
        return None
    if not all(_safe_name(subject, private) for subject in subjects):
        return None
    return tuple(Question("public_creator", subject) for subject in subjects)


def creator_lookup(db, text, *, private=query_contains_personal_data):
    """Read already-verified software creators for bare or paired questions."""
    questions = creator_questions(text, private=private)
    if not questions:
        return None
    facts = [lookup_verified(db, question, private=private) for question in questions]
    return "\n\n".join(fact.reply for fact in facts) if all(facts) else None
