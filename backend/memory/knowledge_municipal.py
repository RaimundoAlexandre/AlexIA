"""Verified municipal location facts from the municipality's own public page.

The existing SQLite projection stores a bounded relation, not page text or a
model-written profile. A municipal site is competent about its own location.
"""
from dataclasses import dataclass
from datetime import date, timedelta
import json
import re
from urllib.parse import urlsplit

from backend.analysis.research_intent import (
    BRAZILIAN_STATES, municipality_index, normalize_place_text as norm, public_place_subject,
)
from backend.memory.knowledge_taxonomy import require_location
from backend.research.providers import (
    safe_requested_place_page, _same_requested_page, place_overview_source, query_contains_personal_data,
)

_CATEGORY = require_location("geografia", "cidades")
_RELATIONS = {"municipal_state", "municipal_state_capital"}


def page_target(url):
    safe = safe_requested_place_page(url)
    if not safe:
        return None
    host = (urlsplit(safe).hostname or "").removeprefix("www.")
    match = re.fullmatch(r"([a-z0-9-]+)\.([a-z]{2})\.gov\.br", host)
    if not match:
        return None
    slug, state = match.groups()
    slug = slug.replace("-", "")
    targets = [(name, state) for name, states in municipality_index().items()
               if state in states and re.sub(r"[^a-z0-9]", "", name) == slug]
    return targets[0] if len(targets) == 1 else None


def target_for(query):
    if not isinstance(query, str) or norm(query).startswith("praias da cidade de "):
        return None
    target = public_place_subject(norm(query))
    return target if target and target[1] in municipality_index().get(target[0], ()) else None


def _subject(target):
    return target[0] + ", " + target[1].upper()


@dataclass(frozen=True)
class Fact:
    target: tuple[str, str]
    relation: str
    url: str
    citation: str
    contested: bool = False


def observation(query, metadata, *, requested_page=None, private=query_contains_personal_data):
    target = target_for(query)
    if (not target or private(query) or not isinstance(metadata, dict)
            or metadata.get("status") != "ok" or metadata.get("provider") != "Tavily Search"
            or metadata.get("cache_status") != "api" or metadata.get("partial_primary")
            or metadata.get("primary_source_required") and not metadata.get("primary_source_found")):
        return None
    name, uf = target
    state = re.escape(BRAZILIAN_STATES[uf])
    city = re.escape(name)
    facts = []
    for source in (metadata.get("sources") or [])[:8]:
        if not isinstance(source, dict) or source.get("source_role") not in {"official_entity_domain", "institutional_primary"}:
            continue
        url, snippet, citation = source.get("url"), source.get("snippet"), source.get("citation_id")
        if (not isinstance(url, str) or private(url) or page_target(url) != target
                or not place_overview_source(source, query)
                or requested_page and not _same_requested_page(url, requested_page)
                or not isinstance(snippet, str) or len(snippet) > 2000 or private(snippet)
                or not isinstance(citation, str) or not re.fullmatch(r"S\d{2}", citation)
                or citation not in (metadata.get("model_source_ids") or []) or source.get("shown_to_model") is False):
            continue
        for sentence in re.split(r"(?<=[.!?])\s+", snippet.strip()):
            plain = norm(sentence)
            if re.fullmatch(rf"(?:a cidade de )?{city} nao e a capital (?:do|de|da) (?:estado (?:do|de|da) )?{state}\.", plain):
                facts.append(Fact(target, "municipal_state_capital", url, citation, True))
            elif re.fullmatch(rf"(?:a cidade de )?{city} e a capital (?:do|de|da) (?:estado (?:do|de|da) )?{state}\.", plain):
                facts.append(Fact(target, "municipal_state_capital", url, citation))
            elif re.fullmatch(rf"(?:a cidade de )?{city} (?:fica|esta localizada|e um municipio) "
                              rf"(?:no estado (?:do|de|da)|no|na|em|do|de|da) {state}\.", plain):
                facts.append(Fact(target, "municipal_state", url, citation))
    return min(facts, key=lambda f: (not f.contested, f.relation != "municipal_state_capital", f.url)) if facts else None


def render(fact):
    city = fact.target[0].title()
    uf = fact.target[1].upper()
    if fact.contested:
        return f"A página oficial contesta que **{city}** seja a capital do estado ({uf}). Não confirmo a afirmação anterior."
    return (f"**{city}** é a capital do estado ({uf})." if fact.relation == "municipal_state_capital"
            else f"**{city}** é um município do estado ({uf}).")


def persist(db, fact, *, today=None):
    day = (today or date.today()).isoformat()
    identity = (*_CATEGORY, _subject(fact.target), fact.relation)
    value = json.dumps(fact.target[1], ensure_ascii=False)
    previous = db.execute("""
        SELECT value,source,verified_on,observed_on,state FROM sinapse_learned_facts
        WHERE category=? AND subcategory=? AND subject=? AND relation=?
    """, identity).fetchone()
    if previous and day < previous[3]:
        return "older_observation"
    if fact.contested:
        db.execute("INSERT OR IGNORE INTO sinapse_learned_events VALUES(?,?,?,?,?,?,?,?)",
                   (*identity, value, fact.url, day, "contested"))
        if previous:
            db.execute("""
                UPDATE sinapse_learned_facts SET state='contested', observed_on=?
                WHERE category=? AND subcategory=? AND subject=? AND relation=?
            """, (day, *identity))
        return "contested"
    if previous and previous[0] == value and previous[1] == fact.url and previous[2] == day and previous[4] == "verified":
        return "unchanged"
    db.execute("INSERT OR IGNORE INTO sinapse_learned_events VALUES(?,?,?,?,?,?,?,?)",
               (*identity, value, fact.url, day, "accepted"))
    db.execute("""
        INSERT INTO sinapse_learned_facts VALUES(?,?,?,?,?,?,?,?,'verified')
        ON CONFLICT(category,subcategory,subject,relation) DO UPDATE SET
          value=excluded.value, source=excluded.source, verified_on=excluded.verified_on,
          observed_on=excluded.observed_on, state='verified'
    """, (*identity, value, fact.url, day, day))
    return "revalidated" if previous else "learned"


def lookup(db, query, *, private=query_contains_personal_data, today=None):
    target = target_for(query)
    if not target or private(query):
        return None
    today = today or date.today()
    rows = db.execute("""
        SELECT relation,value,source,verified_on,observed_on,state FROM sinapse_learned_facts
        WHERE category=? AND subcategory=? AND subject=?
        AND relation IN ('municipal_state','municipal_state_capital')
        ORDER BY relation DESC
    """, (*_CATEGORY, _subject(target))).fetchall()
    for relation, value, url, verified, observed, state in rows:
        try:
            if (relation not in _RELATIONS or state != "verified" or verified != observed
                    or date.fromisoformat(verified) > today or json.loads(value) != target[1]
                    or private(url) or page_target(url) != target
                    or not place_overview_source({"url": url}, query)):
                continue
        except (TypeError, ValueError):
            continue
        if not db.execute("""
            SELECT 1 FROM sinapse_learned_events WHERE category=? AND subcategory=? AND subject=?
              AND relation=? AND value=? AND source=? AND observed_on=? AND decision='accepted'
        """, (*_CATEGORY, _subject(target), relation, value, url, verified)).fetchone():
            continue
        answer = "Informação validada disponível na SINAPSE: " + render(Fact(target, relation, url, ""))
        if today - date.fromisoformat(verified) >= timedelta(days=365):
            answer += f" Verificada em {verified}; pode precisar de revisão."
        return answer + f"\n\nFonte · [Página oficial]({url}) (registro local, sem pesquisa nesta resposta)."
    return None
