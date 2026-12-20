"""Resolve a user contestation to a single preceding public fact.

Only the original public subject/relation leaves the conversation. Neither
the assistant's disputed answer nor the user's proposed value is evidence.
"""
from dataclasses import dataclass
import re
import json

from backend.analysis.question_analyzer import analyze_question
from backend.analysis.research_intent import (
    normalize_place_text as norm, public_profile_subject, public_place_subject,
)
from backend.memory import knowledge_general as general, knowledge_intake as intake, knowledge_learning as historical

_BARE = re.compile(
    r"(?:na verdade[, ]+)?(?:(?:voce|vc) (?:errou|se confundiu|(?:esta|ta) errad[oa])|"
    r"(?:isso |a resposta |essa informacao )?(?:esta errad[oa]|esta incorret[oa]|nao esta corret[oa]))"
    r"[,.!?]*(?: (?:confira|verifique|corrija|pesquise)(?: novamente| de novo)?(?: em (?:uma |outra )?fonte(?: oficial| confiavel)?)?[.!?]*)?|(?:continua|ainda esta) errad[oa][.!?]*|(?:vc|voce) (?:esta )?repetindo o mesmo erro(?:[, ].*)?|essa fonte e sobre .{1,100}"
)
_MARKER = re.compile(r"^(?:na verdade[,!: ]|corrigindo[,!: ]|(?:voce|vc) (?:errou|se confundiu|(?:esta|ta) errad[oa])\b)")


@dataclass(frozen=True)
class Recheck:
    query: str
    original_message_id: int
    question: general.Question | None
    foundation: bool


def resolve(db, conversation_id, before, content, analysis, *, private):
    """Return a safe adjacent target, or None. No inference, I/O or writes."""
    plain = norm(content)
    bare = bool(_BARE.fullmatch(plain))
    marked = bool(_MARKER.match(plain))
    if (not (bare or marked or analysis.intent == "answer_review")
            or analysis.external_search_prohibited or private(content)):
        return None
    rows = db.execute(
        "SELECT id,role,content,generation_status,research_metadata FROM messages "
        "WHERE conversation_id=? AND id<? ORDER BY id DESC LIMIT 2",
        (conversation_id, before),
    ).fetchall()
    if (len(rows) != 2 or rows[0]["role"] != "assistant" or rows[1]["role"] != "user"
            or any(row["generation_status"] != "completed" or private(row["content"])
                   or row["content"].startswith("[Conteúdo temporário omitido") for row in rows)):
        return None
    # A second contestation can refer to the recheck immediately before
    # it. Resolve its audited original assistant ID inside the same chat.
    if bare or analysis.intent == "answer_review":
        try:
            previous_meta = json.loads(rows[0]["research_metadata"] or "{}")
            original_id = previous_meta.get("correction_of") if isinstance(previous_meta, dict) else None
        except (TypeError, ValueError):
            original_id = None
        if type(original_id) is int and 0 < original_id < rows[0]["id"]:
            original = db.execute(
                "SELECT id,role,content,generation_status,research_metadata FROM messages "
                "WHERE conversation_id=? AND id<=? ORDER BY id DESC LIMIT 2",
                (conversation_id, original_id),
            ).fetchall()
            if (len(original) == 2 and original[0]["id"] == original_id
                    and original[0]["role"] == "assistant" and original[1]["role"] == "user"
                    and all(row["generation_status"] == "completed" and not private(row["content"])
                            and not row["content"].startswith("[Conteúdo temporário omitido") for row in original)):
                rows = original
    prior = rows[1]["content"]
    previous_analysis = analyze_question(prior)
    if (previous_analysis.external_search_prohibited or previous_analysis.requires_current_information
            or (previous_analysis.requires_conversation_context and not previous_analysis.public_place_query)):
        return None
    candidate = intake.detect(prior, private=private)
    query = previous_analysis.public_place_query or (candidate.query if candidate else prior)
    # Contextual recommendations may be a short location clarification. The
    # previous turn already recorded the public query, never the personal text.
    try:
        previous = json.loads(rows[0]["research_metadata"] or "{}")
        recorded = previous.get("query", "")
        if (isinstance(recorded, str) and recorded.startswith("Praias da cidade de ")
                and public_place_subject(norm(recorded)) and not private(recorded)):
            query = recorded
    except (AttributeError, TypeError, ValueError):
        pass
    question = general.parse_question(query, allow_search=True, private=private)
    if not question:
        creators = general.creator_questions(query, private=private)
        if creators and len(creators) == 1 and general.lookup_verified(db, creators[0], private=private):
            question = creators[0]
            query = "Quem criou o software " + question.subject + "?"
    foundation = historical.foundation_subject(query, allow_search=True)
    profile = public_profile_subject(query)
    place = public_place_subject(norm(query))
    if not (question or foundation or profile or place):
        return None
    # A private project name must never be reclassified as a public entity.
    subject = question.subject if question else (candidate.subject if candidate else
                                               profile or (place[0] if place else foundation))
    probe = intake.Candidate(subject, "review", "", query, question)
    if intake.concerns_private_project(db, conversation_id, probe):
        return None
    if not bare and analysis.intent != "answer_review":
        supplied = intake.detect(content, private=private)
        if question and supplied and supplied.question:
            if (supplied.question.key, supplied.question.relation) != (question.key, question.relation):
                return None
        elif foundation and supplied and supplied.relation == "foundation_year":
            if historical.foundation_subject(supplied.query) != foundation:
                return None
        elif not subject or not re.search(r"(?<!\w)" + re.escape(norm(subject)) + r"(?!\w)", plain):
            return None
    return Recheck(query, rows[0]["id"], question, bool(foundation))


def bare_contestation(content):
    return bool(_BARE.fullmatch(norm(content)))
