"""Recheck the adjacent exchange without replaying prompts or initiating searches."""
from __future__ import annotations

import json
import re

from backend.analysis.question_analyzer import analyze_question
from backend.analysis.response_validation import normalize_citation_text
from backend.memory import sinapse
from backend.research.place_evidence import beach_reply


def _review_beaches(question, metadata, links):
    # Do not turn arbitrary stored URLs or hidden citations into visible sources.
    by_number = {link.get("citation_number"): link["url"] for link in links
                 if type(link.get("citation_number")) is int}
    sources = []
    numbers = {}
    for source in metadata.get("sources") or []:
        if not isinstance(source, dict):
            continue
        key, number = source.get("citation_id"), source.get("citation_number")
        if (isinstance(key, str) and key in (metadata.get("model_source_ids") or [])
                and type(number) is int and number in by_number
                and by_number[number] == source.get("url")
                and source.get("shown_to_model") is not False):
            if key in numbers or number in numbers.values():
                return None
            sources.append(source)
            numbers[key] = number
    candidate = beach_reply(question, {**metadata, "sources": sources})
    text, valid, removed = normalize_citation_text(candidate, numbers)
    if valid and not removed:
        return "Revendo os trechos registrados, só posso confirmar o seguinte.\n\n" + text
    return None


def review_previous(db, conversation_id, before, *, local_enabled, recorded_links, evidence_check):
    rows = db.execute(
        "SELECT id,role,content,generation_status,research_metadata FROM messages "
        "WHERE conversation_id=? AND id<? ORDER BY id DESC LIMIT 2",
        (conversation_id, before),
    ).fetchall()
    if (len(rows) != 2 or rows[0]["role"] != "assistant" or rows[1]["role"] != "user"
            or any(row["generation_status"] != "completed" for row in rows)):
        return "Qual resposta você quer que eu confira?", None
    answer, request = rows
    question = request["content"] or ""
    try:
        data = json.loads(answer["research_metadata"] or "{}")
    except (TypeError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    if (not isinstance(data.get("model_source_ids", []), list)
            or not all(isinstance(key, str) for key in data.get("model_source_ids", []))):
        data = {}
    if data.get("status") == "ok":
        links = recorded_links(data)
        if links:
            record = dict(status="recorded_sources", original_message_id=answer["id"],
                          original_status="ok", sources=links, notice_in_response=True,
                          provider=data.get("provider"))
            target = data.get("place_target")
            if (data.get("factual_place") and isinstance(target, list) and len(target) == 2
                    and all(isinstance(part, str) for part in target)
                    and re.search(r"\bpraias?\b", question, re.I)):
                review = _review_beaches(question, data, links)
                if review:
                    return review, record
                return ("Não consegui confirmar a localização das praias nos trechos registrados. "
                        "Retiro essa atribuição."), record
            if (not isinstance(data.get("citation_integrity"), dict)
                    or not evidence_check(answer["content"] or "", data)):
                return ("Retiro a confirmação anterior. As referências registradas não sustentam "
                        "a resposta como foi apresentada."), record
            return ("Os links registrados não bastam para confirmar cada afirmação. "
                    "Qual informação você quer que eu confira?"), record
    if local_enabled and not data:
        analysis = analyze_question(question)
        if sinapse.eligible(analysis):
            result = sinapse.consult(question, analysis)
            if result.verified_answer:
                return result.verified_answer, None
    return ("Não consegui verificar a resposta anterior com as informações disponíveis. "
            "Qual ponto você quer que eu confira?"), None
