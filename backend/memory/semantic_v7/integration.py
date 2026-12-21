"""Opt-in integration of the validated semantic engine in the ordinary chat route."""
import json
import re

from backend.analysis.question_analyzer import analyze_question
from backend.providers import local
from backend.memory import sinapse
from backend.research import providers
from .engine import Coordinator, Store, private, safe, factual_question, assertion_roles, CHALLENGE, norm
from .transport import Qwen, Tavily, guard_resources
from .legacy import migrate

MODEL = "Qwen3.5-4B-Q4_K_M.gguf"


def active(config):
    return (config.get("semantic_v7_enabled") is True
            and local._model_path(config).name == MODEL
            and int(config["context_size"]) == 4096)


def eligible(message, analysis, previous):
    # Keep specialist operations, private memory, code, calculations and
    # explicit realtime requests in their established application routes.
    if (len(message) > 800 or private(message) or analysis.requires_current_information
            or analysis.topic not in {"general", "programming", "technical_advice"}
            or analysis.intent not in {"general_question", "continuity_follow_up",
                                       "programming_help", "technical_advice"}):
        return False
    if "```" in message or re.search(r"\b(?:implemente|escreva|gere|crie|calcule|programa|codigo)\b", norm(message)):
        return False
    # General language is interpreted by Qwen, not a domain-specific grammar.
    if analysis.topic == "general":
        return True
    return bool(factual_question(message) or assertion_roles(message)
                or CHALLENGE.search(norm(message)) or "https://" in message
                or (previous and analysis.requires_conversation_context))


def context(db, conversation, before, private_check):
    """Only the two immediately preceding public turns, from this chat."""
    previous = []
    history = []
    rows = db.execute(
        "SELECT role,content,research_metadata FROM messages WHERE conversation_id=? "
        "AND id<? AND generation_status='completed' ORDER BY id DESC LIMIT 4",
        (conversation, before)).fetchall()
    for row in reversed(rows):
        text = row["content"]
        if not text or private_check(text) or private(text) or text.startswith("[Conteúdo temporário"):
            history = []
            previous = []
            continue
        if row["role"] == "user":
            history.append({"user": re.sub(r"https://[^\s<>]+", "[fonte]", text)[:800], "assistant": ""})
        elif history:
            history[-1]["assistant"] = "[resposta anterior]"
    for row in rows:
        if not row["content"] or private_check(row["content"]) or private(row["content"]) or row["content"].startswith("[Conteúdo temporário"):
            break
        if row["role"] != "assistant":
            continue
        try:
            metadata = json.loads(row["research_metadata"] or "{}")
            targets = metadata.get("semantic_v7", {}).get("targets", [])
            if isinstance(targets, list):
                previous = [t for t in targets if isinstance(t, dict)
                            and set(t) == {"subject", "scope", "property"}
                            and all(safe(v, 100, True) and not private_check(v) for v in t.values())][:2]
        except (ValueError, TypeError, AttributeError):
            pass
        break
    if not history:
        previous = []
    return history[-2:], previous


def run(db, message, config, history, previous, *, online, analysis=None, route_history=None):
    guard_resources()
    store = Store(db)
    migration = migrate(store)
    # The shipped, reviewed packs remain a distinct read-only reference layer.
    # Reuse their deterministic specialist answers only for ordinary requests,
    # never bypass a stored identity (including a contested one) or a correction.
    if (analysis is not None and sinapse.eligible(analysis)
            and not CHALLENGE.search(norm(message)) and not assertion_roles(message)
            and "https://" not in message):
        candidates,_,_=store.lookup.shortlist(message,previous)
        if not candidates:
            consultation=sinapse.consult(message,analysis,history=route_history)
            if consultation.verified_answer:
                return dict(items=[],events=["sinapse_lookup","curated_read"],
                            answer=consultation.verified_answer,status="verified",
                            model_calls=0,search_calls=0,model_attempts=0,search_requests=0,
                            retrieval={"method":"curated","curated":True},migration=migration,targets=[])
    model = Qwen(config)
    # No API key is read and no Tavily callable is invoked in local mode.
    key = providers._tavily_key() if online else ""
    search = Tavily(key)
    engine = Coordinator(store, model, search, online=bool(online and key))
    engine.history = history
    engine.last_targets = previous
    report = engine.turn(message)
    report["migration"] = migration
    report["targets"] = engine.last_targets
    report["model_attempts"] = model.calls
    report["search_requests"] = search.calls
    return report


def metadata(report):
    sources = {}
    for item in report["items"]:
        accepted = set(item.get("accepted_source_ids", []))
        candidates = (item.get("previous_sources", []) if item["status"] == "retained"
                      else item.get("sources", []))
        for source in candidates:
            if item["status"] in {"local", "retained"} or source.get("id") in accepted:
                url = source["url"]
                sources[url] = {"url": url, "title": url,
                                "domain": providers._source_host(source),
                                "source_role": "official" if source.get("official") else "independent"}
    return {"status": report["status"], "provider": "Tavily Search" if report["search_requests"] else None,
            "sources": list(sources.values()), "learning_decision": "semantic_v7",
            "semantic_v7": {k: v for k, v in report.items() if k != "answer"}}
