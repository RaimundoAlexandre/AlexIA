"""Multi-subject coordination over the SAME open SINAPSE proof and journal.

At most three interpreted items, two neutral searches, one joint evidence
completion. There is no new store, relation vocabulary or external inference.
"""
from dataclasses import dataclass, field, replace
import json
import re
import sqlite3

from backend.analysis.research_intent import normalize_place_text as norm
from backend.memory import knowledge_universal as universal, knowledge_intake
from backend.research.providers import query_contains_personal_data, registered_page

MAX_SEARCHES = 2
MAX_INPUT = 2600  # provider's existing bounded structured-completion input
_STOP_STATUSES = {"disabled", "not_configured", "quota_exhausted", "rate_limited", "privacy_blocked"}

VERIFY_PROMPT = universal.VERIFY_RULES + (
    " Há até três itens independentes identificados por slot. Considere apenas as fontes "
    "cujos IDs estão em source_ids do item; não transfira evidências entre itens. "
    "Considere apenas official_ids daquele item como oficiais. Retorne uma lista JSON "
    'de objetos {"slot":1,"facts":[{"subject":"...","property":"...","value":"...","evidence":{"S01":1}}]}. '
    "No máximo um fato por item; use facts=[] para os itens não confirmados. "
    "Prefira trechos completos e concisos em vez de parágrafos longos. "
    "Não junte assuntos, não omita um item por causa da falha de outro."
)


@dataclass
class Item:
    slot: int
    plan: universal.Plan | None
    status: str = "pending"
    cached: tuple = ()
    evidence: tuple = ()
    facts: tuple = ()
    fresh: bool = False
    searched: bool = False
    decision: str = ""
    diagnostic: str = ""
    eligible_sources: int = 0


@dataclass
class Batch:
    items: list[Item] = field(default_factory=list)
    has_more: bool = False
    searches: int = 0
    recheck: bool = False

    @property
    def all_local(self):
        return bool(self.items) and not self.has_more and all(i.status == "local" for i in self.items)

    def render(self):
        lines = []
        displayed = set()
        def append_facts(facts, citations=False):
            for fact in facts:
                key = (fact.plan.key, fact.relation, norm(fact.value))
                if key not in displayed:
                    lines.append(fact.render(citations=citations))
                    displayed.add(key)
        for item in self.items:
            plan = item.plan
            if item.status == "local":
                append_facts(item.cached)
            elif item.status == "verified":
                append_facts(item.facts, citations=True)
            elif item.status == "covered":
                continue
            elif item.status == "storage_error":
                lines.append("Não consegui registrar um dos conhecimentos verificados.")
            elif item.status == "private":
                lines.append("Um item privado não foi pesquisado nem registrado.")
            elif item.status == "ambiguous":
                lines.append("Há afirmações incompatíveis sobre uma mesma propriedade; não escolhi uma delas.")
            elif item.status == "unresolved":
                lines.append("Um conhecimento não foi interpretado com segurança.")
            elif plan:
                label = f"{plan.subject} — {plan.property}"
                reason = {"limit": "limite de pesquisas deste turno",
                          "contested": "evidências divergentes; conhecimento em revisão",
                          "unavailable": "pesquisa indisponível",
                          "offline": "sem evidência local verificada",
                          "older_observation": "observação anterior ao registro vigente"}.get(
                              item.status, "sem confirmação suficiente")
                lines.append(f"{label}: {reason}.")
        if self.has_more:
            lines.append("Há outros conhecimentos na mensagem; envie-os em outro turno para verificá-los.")
        return "\n".join(lines) or "Não consegui interpretar conhecimentos públicos verificáveis."

    def audit_metadata(self):
        # Keep only the actually used, verified public evidence; no user span,
        # asserted value, blocked subject, or unreviewed search snippet.
        used = {}
        plans = []
        statuses = []
        for item in self.items:
            statuses.append({"slot": item.slot, "status": item.status,
                             "learning_decision": item.decision or item.status,
                             "reason": item.diagnostic or item.status,
                             "eligible_sources": item.eligible_sources})
            if item.plan and item.status not in {"private", "unresolved", "ambiguous"}:
                plans.append(item.plan.audit())
            if item.status == "verified" and item.decision != "deduplicated":
                for f in item.facts:
                    for source in f.sources:
                        old = used.get(source.id)
                        if old and source.text not in old.text:
                            used[source.id] = replace(old, text=old.text + " " + source.text)
                        else:
                            used.setdefault(source.id, source)
        sources = [dict(url=s.url, title=s.publisher, snippet=s.text, citation_id=s.id,
                        citation_number=n, shown_to_model=True)
                   for n, s in enumerate(used.values(), 1)]
        return {
            "provider": "Tavily Search" if self.searches else None,
            "status": "ok" if sources else "local_retrieved" if self.all_local else "insufficient_sources",
            "cache_status": "batch" if self.searches else "not_used",
            "sources": sources, "model_source_ids": list(used),
            "learning_decision": "batch",
            "universal_batch": {"plans": plans, "items": statuses, "searches": self.searches,
                                "has_more": self.has_more},
        }


def recover_clauses(interpretation, text, *, private=query_contains_personal_data):
    """Reuse deterministic public parsers when the model lost a coordinated claim."""
    if (not universal.eligible(text, private=private) or "?" in text
            or not universal.multiple_hint(text) or interpretation.has_more):
        return interpretation
    parts = re.split(r"\s+e\s+|;\s*|(?<=[.!])\s+", text.strip(), flags=re.I)
    if not 2 <= len(parts) <= 3:
        return interpretation
    # Portuguese ellipsis: the next clause can omit the repeated property.
    prefix = re.match(r"^((?:a|o) [\w-]+) (?:do|da|de) ", parts[0], re.I)
    plans = []
    for part in parts:
        if prefix and re.match(r"^(?:o|a) (?:do|da|de) ", part, re.I):
            part = prefix[1] + part[1:]
        candidate = knowledge_intake.detect(part, private=private)
        plan = universal.compatible_plan(candidate.question) if candidate else None
        if not plan or not universal._contains(text, plan.subject):
            return interpretation
        plans.append(replace(plan, kind="statement", claimed_value=candidate.value))
    return universal.Interpretation(tuple(plans), multiple=True)


def from_candidates(candidates):
    """Keep the inexpensive typed interpretation and use the common proof gate."""
    if len(candidates) < 2 or not all(candidates):
        return None
    plans = []
    for candidate in candidates:
        plan = universal.compatible_plan(candidate.question)
        if not plan:
            return None
        plans.append(replace(plan, kind="statement", claimed_value=candidate.value))
    return universal.Interpretation(tuple(plans), multiple=True)


def prepare(db, conversation_id, interpretation, *, allow_web, explicit_search=False,
            recheck=False, private=query_contains_personal_data):
    """Deduplicate and consult local facts BEFORE any external operation."""
    batch = Batch(has_more=interpretation.has_more, recheck=recheck)
    by_key = {}
    for slot, plan in enumerate(interpretation.plans, 1):
        if not plan:
            reason = interpretation.reasons[slot - 1] if slot <= len(interpretation.reasons) else "unresolved"
            batch.items.append(Item(slot, None, "unresolved", diagnostic=reason))
            continue
        key = (plan.key, plan.relation)
        if key in by_key:
            previous = by_key[key]
            a, b = previous.plan, plan
            if ((a.category, a.subcategory) != (b.category, b.subcategory)
                    or (a.claimed_value and b.claimed_value
                        and norm(a.claimed_value) != norm(b.claimed_value))):
                previous.status = "ambiguous"
                previous.cached = ()
            elif not a.claimed_value and b.claimed_value:
                # Prefer the explicit assertion; no duplicate search.
                previous.plan = b
            continue
        item = Item(slot, plan)
        by_key[key] = item
        batch.items.append(item)
    for item in batch.items:
        if item.status != "pending":
            continue
        plan = item.plan
        try:
            probe = knowledge_intake.Candidate(plan.subject, "universal",
                                                " ".join((plan.property, plan.claimed_value or "")), plan.query)
            if knowledge_intake.concerns_private_project(db, conversation_id, probe):
                item.status = "private"
                item.plan = None
                continue
            item.cached = universal.lookup(db, plan, private=private)
        except (sqlite3.Error, TypeError, ValueError):
            item.status = "unavailable"
            continue
        agrees = bool(plan.claimed_value and any(norm(f.value) == norm(plan.claimed_value)
                                                for f in item.cached))
        force = recheck or explicit_search or (plan.kind == "statement" and not agrees)
        # If a projection exists but failed journal, freshness or conflict checks,
        # the provider cache cannot revalidate that same observation.
        stale = not item.cached and universal.known(db, plan)
        item.fresh = recheck or explicit_search or stale or bool(item.cached and force)
        if stale and not allow_web:
            item.diagnostic = "unverified_local_record"
        if item.cached and not (allow_web and force):
            item.status = "local"
        elif not allow_web:
            item.status = "offline"
    return batch


def research(batch, execute_research, *, private=query_contains_personal_data, single=False):
    """Group missing properties by subject; cap network requests independently of Qwen."""
    groups = {}
    for item in batch.items:
        if item.status == "pending":
            p = item.plan
            groups.setdefault((p.key, p.category, p.subcategory), []).append(item)
    evidence_ids = {}
    stopped = False
    for group in groups.values():
        if stopped or batch.searches >= MAX_SEARCHES:
            for item in group:
                item.status = "unavailable" if stopped else "limit"
            continue
        properties = list(dict.fromkeys(i.plan.property for i in group))
        if len(properties) > 1 and "perfil" in properties:
            properties.remove("perfil")
        query = " ".join(filter(None, (group[0].plan.subject, group[0].plan.scope, " ".join(properties))))
        if private(query):
            for item in group:
                item.status, item.plan = "private", None
            continue
        fresh = any(i.fresh for i in group)
        batch.searches += 1
        for item in group:
            item.searched = True
        try:
            _, metadata = execute_research(query, topic="knowledge", **({"fresh": True} if fresh else {}))
            if not isinstance(metadata, dict):
                metadata = {}
        except Exception:
            metadata = {"status": "error"}
        if metadata.get("status") in _STOP_STATUSES:
            stopped = True
        for item in group:
            candidates = universal.sources(metadata, plan=item.plan, fresh_required=fresh, private=private)
            # The provider normally selects two sources. Keep the first two
            # distinct publishers, with literal bounded excerpts.
            selected = []
            for source in sorted(candidates, key=lambda s: not s.official):
                if any(s.publisher == source.publisher for s in selected):
                    continue
                excerpt = source.text[:380]
                if len(source.text) > 380:
                    boundaries = list(re.finditer(r"[.!?](?=\s|$)", excerpt))
                    if not boundaries:
                        continue
                    excerpt = excerpt[:boundaries[-1].end()]
                if len(excerpt) < 15:
                    continue
                key = (source.url, excerpt)
                ident = source.id if single else evidence_ids.setdefault(key, f"S{len(evidence_ids)+1:02d}")
                selected.append(replace(source, id=ident, text=excerpt))
                if len(selected) == 2:
                    break
            item.eligible_sources = len(selected)
            if len(selected) >= 2 or any(s.official for s in selected):
                item.evidence = tuple(selected)
                item.facts = universal.literal_facts(item.plan, item.evidence, private=private)
                if item.facts:
                    item.status = "verified"
            else:
                item.status = "unavailable" if stopped or metadata.get("status") == "error" else "not_supported"
                item.diagnostic = ("provider_unavailable" if item.status == "unavailable" else
                                   "single_non_authoritative" if selected else
                                   "excerpt_unusable" if candidates else
                                   "source_filter" if metadata.get("sources") else "no_sources")


def verification_input(batch):
    """One compact packet with per-item source ACLs. No cross-item citation reuse."""
    rows, sources = [], {}
    for item in batch.items:
        if item.status != "pending" or not item.evidence:
            continue
        row = {"slot": item.slot, "subject": item.plan.subject, "property": item.plan.property,
               **({"scope": item.plan.scope} if item.plan.scope else {}),
               "source_ids": [s.id for s in item.evidence],
               "official_ids": [s.id for s in item.evidence if s.official]}
        proposed_sources = {**sources, **{s.id: universal.sentences(s.text) for s in item.evidence}}
        payload = json.dumps({"items": [*rows, row], "sources": proposed_sources},
                             ensure_ascii=False, separators=(",", ":"))
        if len(payload) > MAX_INPUT:
            item.status = "limit"
            item.diagnostic = "packet_limit"
            continue
        rows.append(row)
        sources = proposed_sources
    return json.dumps({"items": rows, "sources": sources}, ensure_ascii=False, separators=(",", ":")) if rows else None


def verify(batch, output, *, private=query_contains_personal_data):
    try:
        rows = universal._structured_json(output)
        if not isinstance(rows, list) or len(rows) > 3:
            rows = []
    except (ValueError, TypeError, RecursionError):
        rows = []
    indexed, seen_slots, duplicate = {}, set(), set()
    for row in rows:
        if not isinstance(row, dict) or type(row.get("slot")) is not int:
            continue
        slot = row["slot"]
        if slot in seen_slots:
            duplicate.add(slot)
        seen_slots.add(slot)
        if set(row) != {"slot", "facts"} or not isinstance(row["facts"], list) or len(row["facts"]) > 1:
            continue
        indexed[slot] = row["facts"]
    for item in batch.items:
        if item.status != "pending":
            continue
        facts = () if item.slot in duplicate else universal.verified_facts(
            item.plan, json.dumps(indexed.get(item.slot, []), ensure_ascii=False), item.evidence, private=private)
        if not facts:
            item.diagnostic = ("model_unavailable" if not output else
                               "invalid_model_output" if item.slot not in indexed or item.slot in duplicate else
                               "no_claim" if not indexed[item.slot] else "invalid_proof")
        item.facts = facts
        item.status = "verified" if facts else "not_supported"


def persist(db, batch, *, explicit_recheck=False):
    """Isolate each item in the surrounding message transaction."""
    seen = {}
    for item in batch.items:
        if item.status != "verified":
            continue
        fact = item.facts[0]
        key = (fact.plan.key, fact.relation)
        seen.setdefault(key, []).append(item)
    # Profile and specific-property plans can produce the same atomic fact.
    # Never write conflicting results or migrate the same projection twice.
    for items in seen.values():
        if len(items) > 1:
            values = {(norm(i.facts[0].value), i.plan.category, i.plan.subcategory) for i in items}
            if len(values) != 1:
                for item in items:
                    item.status = "ambiguous"
                continue
            for item in items[1:]:
                item.decision = "deduplicated"
    for item in batch.items:
        if item.status != "verified" or item.decision == "deduplicated":
            continue
        db.execute("SAVEPOINT universal_batch_item")
        try:
            decision, = universal.persist(db, item.facts, explicit_recheck=explicit_recheck or batch.recheck)
            if decision in {"learned", "updated", "revalidated"}:
                fact = item.facts[0]
                saved = universal.lookup(db, replace(fact.plan, property=fact.property))
                if not any(f.relation == fact.relation and f.value == fact.value for f in saved):
                    raise ValueError("Fato não recuperável após gravação")
            item.decision = decision
            if decision in {"contested", "older_observation"}:
                item.status = decision
        except (sqlite3.Error, ValueError, TypeError, KeyError, AttributeError):
            db.execute("ROLLBACK TO universal_batch_item")
            item.status, item.decision = "storage_error", "storage_error"
        finally:
            db.execute("RELEASE universal_batch_item")
    if batch.recheck or explicit_recheck:
        # No search results, unusable sources and failed parsing do not
        # constitute a factual dispute against the previously accepted value.
        for item in batch.items:
            if (not item.searched or item.status != "not_supported"
                    or item.diagnostic not in {"", "no_claim"}):
                continue
            db.execute("SAVEPOINT universal_batch_item")
            try:
                if universal.contest(db, item.plan):
                    item.status, item.decision = "contested", "contested"
            except (sqlite3.Error, ValueError, TypeError):
                db.execute("ROLLBACK TO universal_batch_item")
                item.status, item.decision = "storage_error", "storage_error"
            finally:
                db.execute("RELEASE universal_batch_item")
    # A deduplicated display cannot claim success when the actual write failed.
    for items in seen.values():
        for item in items[1:]:
            if item.decision == "deduplicated" and items[0].status != "verified":
                item.status = items[0].status


    # A profile retrieved locally can overlap a targeted fresh verification
    # in the same message. Do not render a superseded/disputed cached value.
    covered = {(f.plan.key, f.relation) for i in batch.items if i.status == "verified" for f in i.facts}
    disputed = {(f.plan.key, f.relation) for i in batch.items if i.status == "contested" for f in i.facts}
    # An unsuccessful recheck has a plan but no newly verified facts.
    disputed.update((i.plan.key, i.plan.relation) for i in batch.items
                    if i.status == "contested" and i.plan and not i.facts)
    for item in batch.items:
        if item.status != "local":
            continue
        keys = {(f.plan.key, f.relation) for f in item.cached}
        item.cached = tuple(f for f in item.cached if (f.plan.key, f.relation) not in covered | disputed)
        if not item.cached and keys & (covered | disputed):
            item.status = "covered" if keys & covered else "contested"


def correction_plan(db, conversation_id, target, correction, before, *, page=None, private=query_contains_personal_data):
    """Return (was_batch, selected item). Vague disputes do not guess a target."""
    if not target:
        return False, None
    def audit(row):
        try:
            value = json.loads(row[0] or "{}") if row else {}
            return value if isinstance(value, dict) else {}
        except (TypeError, ValueError):
            return {}
    original = audit(db.execute(
        "SELECT research_metadata FROM messages WHERE conversation_id=? AND id=? AND role='assistant'",
        (conversation_id, target[1])).fetchone())
    batch = original.get("universal_batch")
    if not isinstance(batch, dict):
        return False, None
    recent = audit(db.execute(
        "SELECT research_metadata FROM messages WHERE conversation_id=? AND id<? AND role='assistant' "
        "ORDER BY id DESC LIMIT 1", (conversation_id, before)).fetchone())
    plans = [universal.parse_plan(json.dumps(item), target[0], private=private)
             for item in batch.get("plans", []) if isinstance(item, dict)]
    plans = [p for p in plans if p]
    if not plans:
        recovered = recover_clauses(universal.Interpretation(()), target[0], private=private)
        plans = list(recovered.plans)
    subject_matches = [p for p in plans if universal._contains(correction, p.subject)]
    candidates = subject_matches or [p for p in plans if universal._contains(correction, p.property)]
    if len(candidates) > 1:
        candidates = [p for p in candidates if universal._contains(correction, p.property)]
    if page:
        # Only the provided page can disambiguate otherwise unnamed subjects.
        # An explicit subject must never be replaced with a different one.
        eligible = [p for p in (candidates or subject_matches or plans) if registered_page(page, p.subject)]
        return True, eligible[0] if len(eligible) == 1 else None
    if len(candidates) == 1:
        return True, candidates[0]
    # A second bare dispute may refer to the specific item just rechecked.
    if not candidates and recent.get("correction_of") == target[1]:
        p = universal.parse_plan(json.dumps(recent.get("universal_plan")), target[0], private=private)
        if p and any((p.key, p.relation) == (x.key, x.relation) for x in plans):
            return True, p
    return True, None

def pending_clarification(db, conversation_id, before):
    row = db.execute("SELECT research_metadata FROM messages WHERE conversation_id=? AND id<? "
                     "AND role='assistant' ORDER BY id DESC LIMIT 1", (conversation_id, before)).fetchone()
    try:
        value = json.loads(row[0] or "{}") if row else {}
        return isinstance(value, dict) and value.get("universal_batch_clarification") is True
    except (ValueError, TypeError):
        return False
