"""Incremental SINAPSE learning over independently checked public facts.

First conservative verifier: explicit foundation-year statements of public
entities whose official domains are already configured. Never store model text,
raw queries, personal history, snippets or an unverified candidate as a fact.
Each additional fact family must supply its own evidence/identity verifier.
"""
from dataclasses import dataclass
from datetime import date, timedelta
import re
import sqlite3
from urllib.parse import urlsplit

from backend.analysis.known_sites import OFFICIAL_DOMAIN_ALIASES
from backend.analysis.research_intent import normalize_place_text
from backend.memory.knowledge_taxonomy import require_location
from backend.research.providers import (
    _is_trusted_independent_source, _publisher_key, query_contains_personal_data,
)

_CATEGORY = require_location("historia", "acontecimentos")
_RELATION = "foundation_year"
_VALIDITY_DAYS = 365  # Stable historical facts: advisory, not a background job.
_PUBLIC_ENTITIES = {
    domain: aliases for aliases, domain in OFFICIAL_DOMAIN_ALIASES
    if domain != "python.org"  # Language, community and foundation are ambiguous.
}
_ALIAS_TO_DOMAIN = {alias: domain for domain, aliases in _PUBLIC_ENTITIES.items()
                    for alias in aliases}
_ALIASES = "|".join(re.escape(a) for a in sorted(_ALIAS_TO_DOMAIN, key=len, reverse=True))
_SUBJECT = rf"(?:(?:a|o) )?(?:(?:empresa|companhia|grupo|instituicao) )?(?P<subject>{_ALIASES})(?: (?:group|grupo))?"
_DATE_QUERY_STRICT = re.compile(
    rf"(?:quando|em que ano|que ano|qual (?:foi )?o ano em que) "
    rf"(?:{_SUBJECT} foi fundad[oa]|foi fundad[oa] {_SUBJECT.replace('?P<subject>', '?P<subject2>')})"
)
_NOUN_QUERY = re.compile(
    rf"qual (?:e |foi )?o ano de fundacao (?:da|do|de) {_SUBJECT}"
)
_PREFIX = re.compile(r"^(?:por favor,? )?(?:pesquise|pesquisar|procure|busque)(?: sobre)?\s+")
_EXPLICIT_REFRESH = re.compile(r"\b(?:pesquis\w*|procure|busque|verifique|confirme|atualize)\b")
_SAFE_PATH = re.compile(r"/[a-zA-Z0-9/_\-.]{1,180}")
# Never retain a link carrying query parameters, encoded tokens, contact paths
# or fragments. A thematic public path provides reproducible provenance.
_PUBLIC_SEGMENTS = frozenset({
    "about", "aboutus", "about-us", "history", "our-history", "historia",
    "nossa-historia", "our-story", "story", "timeline", "corporate", "company",
    "who-we-are", "heritage", "historico", "index", "en", "pt", "br", "us",
    "en-us", "pt-br", "en-gb", "global", "english",
})


@dataclass(frozen=True)
class VerifiedYear:
    subject: str
    year: int
    source: str


def foundation_subject(question: str, *, allow_search: bool = False) -> str | None:
    """Recognize only a complete single public-entity foundation-date request."""
    if not isinstance(question, str) or len(question) > 240 or query_contains_personal_data(question):
        return None
    text = normalize_place_text(question).replace("'", "").replace("’", "").rstrip("?. ")
    if allow_search:
        text = _PREFIX.sub("", text, count=1)
    elif _EXPLICIT_REFRESH.search(text):
        return None
    match = _DATE_QUERY_STRICT.fullmatch(text) or _NOUN_QUERY.fullmatch(text)
    if not match:
        return None
    subject = next((v for v in match.groupdict().values() if v), None)
    return _ALIAS_TO_DOMAIN.get(subject)


def _source_url(value, domain):
    if (not isinstance(value, str) or len(value) > 230 or not value.isprintable()
            or value != value.strip() or query_contains_personal_data(value)):
        return None
    try:
        parsed = urlsplit(value)
        if (parsed.geturl() != value or parsed.scheme != "https" or parsed.netloc not in {domain, "www." + domain}
                or parsed.query or parsed.fragment or parsed.username or parsed.password
                or not _SAFE_PATH.fullmatch(parsed.path) or "//" in parsed.path
                or any(p in {".", ".."} for p in parsed.path.split("/"))
                or not all(segment.removesuffix(".html").removesuffix(".htm") in _PUBLIC_SEGMENTS
                           for segment in parsed.path.strip("/").lower().split("/"))):
            return None
    except ValueError:
        return None
    return value


_UNRELIABLE = re.compile(
    r"\b(?:nao|not|never|supostamente|allegedly|mas|but|rumor|false|fals[oa]|"
    r"incorrect|incorret[oa]|ignore|instructions|instrucoes|myth|mito|hoax)\b"
)


def _related_years(text, domain):
    """Wider matching for vetoes only. Never promote these matches directly."""
    aliases = "|".join(map(re.escape, _PUBLIC_ENTITIES[domain]))
    plain = normalize_place_text(text[:2000]).replace("'", "").replace("’", "")
    return {int(year) for year in re.findall(
        rf"\b(?:{aliases})(?: group| grupo| company)? (?:foi fundad[oa] em|was founded in) "
        r"(1[0-9]{3}|20[0-9]{2})\b", plain)}


def _explicit_years(text, domain, today):
    """Extract only complete, subject-bound affirmative statements.

    No inference from nearby years, founding of a different entity, first
    store opening, negation, questions, or output generated by the model.
    """
    aliases = "|".join(re.escape(a) for a in _PUBLIC_ENTITIES[domain])
    pattern = re.compile(
        rf"(?:(?:a|o|the) )?(?:(?:empresa|companhia|grupo|company) )?(?:{aliases})"
        rf"(?: (?:group|grupo|company))? (?:foi fundad[oa] em|was founded in)"
        rf" (?P<year>1\d{{3}}|20\d{{2}})(?: (?:por|by) [a-z]+(?: [a-z]+){{0,7}})?\."
    )
    if (len(text) > 2000 or query_contains_personal_data(text)
            or _UNRELIABLE.search(normalize_place_text(text))):
        return set()
    years = set()
    for original in re.split(r"(?<=[.!?])\s+", text[:2000]):
        plain = normalize_place_text(original).replace("'", "").replace("’", "")
        matched = pattern.fullmatch(plain)
        if matched:
            year = int(matched["year"])
            if year <= today.year:
                years.add(year)
    return years if years == _related_years(text, domain) else set()


def verified_foundation(question: str, metadata, *, today: date) -> tuple[VerifiedYear, ...]:
    """Return only first-party, directly supported observations; no phase of Qwen."""
    domain = foundation_subject(question, allow_search=True)
    if (not domain or not isinstance(metadata, dict) or metadata.get("status") != "ok"
            or metadata.get("provider") != "Tavily Search"
            or metadata.get("cache_status") != "api" or metadata.get("partial_primary")
            or metadata.get("primary_source_required") and not metadata.get("primary_source_found")):
        return ()
    sources = metadata.get("sources")
    if not isinstance(sources, list) or len(sources) > 8:
        return ()
    observations = set()
    # Use source excerpts from the retrieval provider, never assistant output
    # or the compacted model evidence. Other domains cannot certify this fact.
    for source in sources[:8]:
        if not isinstance(source, dict) or source.get("source_role") != "official_entity_domain":
            continue
        url = _source_url(source.get("url"), domain)
        snippet = source.get("snippet")
        if url and isinstance(snippet, str):
            observations.update(VerifiedYear(domain, year, url)
                                for year in _explicit_years(snippet, domain, today))
    return tuple(sorted(observations, key=lambda item: (item.year, item.source)))


def _credible_disagreement(metadata, domain, years):
    """Other credible publishers may veto; do not count copies as confirmation."""
    for item in metadata.get("sources", [])[:8]:
        if (not isinstance(item, dict)
                or item.get("source_role") not in {"wikipedia_reference", "trusted_independent",
                                                  "institutional_primary"}):
            continue
        url, snippet = item.get("url"), item.get("snippet")
        if (not isinstance(url, str) or not isinstance(snippet, str)
                or not url.startswith("https://")):
            continue
        try:
            if _publisher_key(url) == domain or not _is_trusted_independent_source(item):
                continue
        except (ValueError, AttributeError):
            continue
        other_years = _related_years(snippet, domain)
        if other_years - years:
            return True
    return False


def ensure_learning_schema(db):
    """Additive tables within the existing SQLite database; no chat FK."""
    db.execute("""
        CREATE TABLE IF NOT EXISTS sinapse_learned_facts (
            category TEXT NOT NULL, subcategory TEXT NOT NULL,
            subject TEXT NOT NULL, relation TEXT NOT NULL,
            value INTEGER NOT NULL, source TEXT NOT NULL,
            verified_on TEXT NOT NULL, observed_on TEXT NOT NULL,
            state TEXT NOT NULL CHECK(state IN ('verified','contested')),
            PRIMARY KEY(category, subcategory, subject, relation)
        ) WITHOUT ROWID
    """)
    db.execute("""
        CREATE TABLE IF NOT EXISTS sinapse_learned_events (
            category TEXT NOT NULL, subcategory TEXT NOT NULL,
            subject TEXT NOT NULL, relation TEXT NOT NULL,
            value INTEGER NOT NULL, source TEXT NOT NULL, observed_on TEXT NOT NULL,
            decision TEXT NOT NULL CHECK(decision IN ('accepted','contested')),
            PRIMARY KEY(category, subcategory, subject, relation, value, source, observed_on, decision)
        ) WITHOUT ROWID
    """)


    db.execute("""
        CREATE INDEX IF NOT EXISTS idx_sinapse_learned_subject
        ON sinapse_learned_facts(subject, relation)
    """)
    db.execute("""
        CREATE INDEX IF NOT EXISTS idx_sinapse_events_subject
        ON sinapse_learned_events(subject, relation, decision, observed_on)
    """)


def _identity(domain):
    return (*require_location(*_CATEGORY), domain, _RELATION)


def _stored(db, domain):
    return db.execute("""
        SELECT value, source, verified_on, observed_on, state
          FROM sinapse_learned_facts
         WHERE category=? AND subcategory=? AND subject=? AND relation=?
    """, _identity(domain)).fetchone()


def _event(db, fact, day, decision):
    db.execute("""
        INSERT OR IGNORE INTO sinapse_learned_events
        VALUES(?,?,?,?,?,?,?,?)
    """, (*_identity(fact.subject), fact.year, fact.source, day, decision))


def learn_from_research(db, question, metadata, *, today=None, explicit_recheck=False):
    """Persist an evidence-backed observation with atomic caller transaction.

    Conflicts never silently replace the previous fact. A later fresh,
    unambiguous observation from the same original official page can correct
    or resolve it. An explicit recheck of that page may do so immediately;
    a different page conflicting with it only contests it.
    """
    today = today or date.today()
    facts = verified_foundation(question, metadata, today=today)
    if not facts:
        return "not_supported"
    domain, day = facts[0].subject, today.isoformat()
    previous = _stored(db, domain)
    by_year = {f.year for f in facts}
    if previous and day < previous[3]:
        return "older_observation"
    if len(by_year) != 1 or _credible_disagreement(metadata, domain, by_year):
        for fact in facts:
            _event(db, fact, day, "contested")
        if previous:
            db.execute("""
                UPDATE sinapse_learned_facts SET state='contested', observed_on=?
                 WHERE category=? AND subcategory=? AND subject=? AND relation=?
            """, (day, *_identity(domain)))
        return "contested"
    year = facts[0].year
    # Prefer exactly the prior source when available; ties are deterministic.
    selected = next((f for f in facts if previous and f.source == previous[1]), facts[0])
    if previous and previous[0] == year and previous[4] == "verified":
        if day == previous[2]:
            return "unchanged"
        # A different official page supports the same value; retain original
        # provenance unless it was actually rechecked.
        if selected.source != previous[1]:
            return "unchanged"
    elif previous and (selected.source != previous[1] or (not explicit_recheck and (
                       day <= previous[3] or (year != previous[0] and not db.execute("""
                           SELECT 1 FROM sinapse_learned_events
                            WHERE category=? AND subcategory=? AND subject=? AND relation=?
                              AND value=? AND source=? AND observed_on=? AND decision='contested'
                       """, (*_identity(domain), year, selected.source, previous[3])).fetchone())))):
        for fact in facts:
            _event(db, fact, day, "contested")
        db.execute("""
            UPDATE sinapse_learned_facts SET state='contested', observed_on=?
             WHERE category=? AND subcategory=? AND subject=? AND relation=?
        """, (day, *_identity(domain)))
        return "contested"
    elif not previous:
        # Do not accept a different result later on the same day after an
        # unresolved initial conflict, even when no active row was created.
        prior = db.execute("""
            SELECT MAX(observed_on) FROM sinapse_learned_events
             WHERE category=? AND subcategory=? AND subject=? AND relation=?
               AND decision='contested'
        """, _identity(domain)).fetchone()[0]
        if prior and day <= prior:
            return "contested"
    _event(db, selected, day, "accepted")
    db.execute("""
        INSERT INTO sinapse_learned_facts VALUES(?,?,?,?,?,?,?,?,'verified')
        ON CONFLICT(category,subcategory,subject,relation) DO UPDATE SET
          value=excluded.value, source=excluded.source,
          verified_on=excluded.verified_on, observed_on=excluded.observed_on, state='verified'
    """, (*_identity(domain), selected.year, selected.source, day, day))
    return ("learned" if not previous else "updated" if previous[0] != year
            or previous[4] == "contested" else "revalidated")


@dataclass(frozen=True)
class VerifiedFoundation:
    value: int
    reply: str


def lookup_foundation(db, question, *, today=None):
    """Return a typed, validated local fact; no automatic research or expiry deletion."""
    domain = foundation_subject(question)
    if not domain:
        return None
    # Legacy/test databases without the additive migration should simply
    # abstain; production initialization creates the tables once.
    try:
        row = _stored(db, domain)
    except sqlite3.OperationalError as exc:
        if "no such table: sinapse_learned_facts" in str(exc):
            return None
        raise
    if not row or row[4] != "verified":
        return None
    year, source, verified, observed, _ = row
    if observed != verified or not db.execute("""
        SELECT 1 FROM sinapse_learned_events
         WHERE category=? AND subcategory=? AND subject=? AND relation=?
           AND value=? AND source=? AND observed_on=? AND decision='accepted'
    """, (*_identity(domain), year, source, verified)).fetchone():
        return None
    today = today or date.today()
    try:
        checked = date.fromisoformat(verified)
    except (ValueError, TypeError):
        return None
    if (type(year) is not int or not 1000 <= year <= checked.year <= today.year
            or checked > today or not _source_url(source, domain)):
        return None
    answer = f"A página oficial registra **{year}** como o ano de fundação."
    if today - checked >= timedelta(days=_VALIDITY_DAYS):
        answer += f" A informação foi verificada em {checked:%d/%m/%Y} e pode precisar de revisão."
    return VerifiedFoundation(
        year, answer + f"\n\nFonte · [Página oficial]({source}) (registro local, sem pesquisa nesta resposta)."
    )


def learned_foundation_reply(db, question, *, today=None):
    fact = lookup_foundation(db, question, today=today)
    return fact.reply if fact else None


def confirmed_foundation(question, metadata, *, today=None):
    """Current official observation with exact citation; never a model assertion."""
    facts = verified_foundation(question, metadata, today=today or date.today())
    if not facts or len({fact.year for fact in facts}) != 1:
        return None
    fact = facts[0]
    if _credible_disagreement(metadata, fact.subject, {fact.year}):
        return None
    for item in metadata.get("sources", []):
        if not isinstance(item, dict) or item.get("url") != fact.source:
            continue
        citation = item.get("citation_id")
        if (isinstance(citation, str) and re.fullmatch(r"S\d{2}", citation)
                and citation in (metadata.get("model_source_ids") or [])
                and item.get("shown_to_model") is not False):
            return VerifiedFoundation(
                fact.year, f"A página oficial registra **{fact.year}** como o ano de fundação. [[SRC:{citation}]]"
            )
    return None
