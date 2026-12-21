"""In-process checks. Never trust the generator itself as the reference answer."""
from types import SimpleNamespace
from unittest.mock import patch

from backend.analysis import cognitive_coordinator as coordinator
from backend.analysis.context_evidence import _local_evidence_status
from backend.analysis.generation_budget import GenerationBudget, current_generation_budget, use_generation_budget
from backend.analysis.python_code_validation import complete_example_imports, validate_python_answer
from backend.analysis.question_analyzer import analyze_question
from backend.analysis.response_validation import normalize_citation_text
from backend.memory import sinapse
from backend.providers.local import _fit_messages_to_context, PromptBudgetError
from backend.research import providers
from backend.research.cache import ResearchCache
from scripts.acceptance.sinapse_cases import check_answer


class Mismatch(Exception):
    """Short codes only. No question, response or system paths in diagnostics."""


def require(ok, code):
    if not ok:
        raise Mismatch(code)


def check_sinapse(case):
    question = case["inputs"]["question"]
    result = sinapse.consult(question, analyze_question(question))
    require(len(result.context) <= 750, "evidence_overflow")
    require(check_answer(case, result.verified_answer), "unexpected_" + case["oracle"])
    if case["oracle"] != "none":
        require("https://" in result.context and "revisão" in result.context, "missing_evidence")
    return "abstained" if case["oracle"] == "none" else "verified"


def _context(length, mode):
    header = "SINAPSE local. Referências."
    first = "[dados/sqlite-count, revisão 2026-12-17] " + "x"*length + " https://www.sqlite.org/"
    second = "[programacao/python-range, revisão 2026-12-17] Item https://docs.python.org/"
    partial = header + "\n" + first
    full = partial + "\n" + second
    current = {"role": "user", "content": "Pergunta"}
    history = [current]
    protected = None
    budget = len("S") + len(current["content"])
    expected = "omitida"
    extra = None
    if mode == "full":
        budget += len(full)
        extra, expected = full, "enviada"
    elif mode in ("compact", "boundary"):
        budget += len(full)-1 if mode == "boundary" else len(partial)
        extra, expected = partial, "parcial"
    elif mode == "drop":
        budget += len(partial)-1
    elif mode == "protected":
        protected = extra = "arquivo " + "p"*length
        budget += len(protected) + len(full)
    elif mode == "overflow":
        protected = "p"*length
        budget += length-1
    elif mode == "old_turn":
        history = [{"role": "user", "content": full}, {"role": "assistant", "content": "A"}, current]
        budget += len(full)
    elif mode == "malformed":
        full = full.replace("https://", "http://")
        budget += len(partial)
    else:
        raise ValueError(mode)

    def count(messages):
        return sum(len(m["content"]) for m in messages)

    try:
        actual = _fit_messages_to_context("S", "", history, budget+40, 32, 8, count,
                                          protected_context_message=protected, local_evidence=full)
    except PromptBudgetError:
        require(mode == "overflow", "unexpected_overflow")
        return
    wanted = [{"role": "system", "content": "S"}]
    if extra:
        wanted.append({"role": "user", "content": extra})
    require(mode != "overflow" and actual == wanted + [current] and count(actual) <= budget,
            "invalid_context")
    require(_local_evidence_status(full, actual) == expected, "wrong_provenance")


def coordination(scenario, x):
    if scenario == "route":
        analysis = SimpleNamespace(topic="youtube_channel" if x["channel"] else "general",
                                   explicit_search_requested=x["explicit"], requires_web_search=x["web"],
                                   requires_current_information=x["current"], external_search_prohibited=x["forbidden"])
        result = coordinator.choose_research(provider="local" if x["local"] else "demo", analysis=analysis,
                                             operation_mode="hybrid" if x["hybrid"] else "local",
                                             literal_reply=x["literal"])
        require(result.value == x["expected"], "wrong_route")
    elif scenario == "gate":
        allowed = coordinator.should_consult_sinapse(provider="local" if x["local"] else "demo",
                                                     enabled=x["enabled"], **x["flags"])
        require(allowed is x["expected"], "wrong_gate")
    elif scenario == "context":
        _context(**x)
    elif scenario == "budget":
        budget = GenerationBudget(x["limit"])
        with use_generation_budget(budget):
            for i in range(x["calls"]):
                try:
                    with use_generation_budget(budget):
                        allowed = current_generation_budget().consume()
                        require(allowed == (i < x["expected"]), "retry_policy")
                        if allowed and x["failure"]:
                            raise TimeoutError()
                except TimeoutError:
                    pass
                require(current_generation_budget() is budget, "lost_budget")
        require(budget.used == x["expected"] and budget.remaining == x["limit"]-x["expected"]
                and current_generation_budget() is not budget, "budget_accounting")
    else:
        raise ValueError(scenario)


def research(scenario, x):
    if scenario == "channel":
        found = providers._extract_youtube_channel_locator(x["url"])
        wanted = x["expected"]
        require(found == ({"filter": "forHandle", "query": wanted, "value": wanted} if wanted else None),
                "wrong_channel")
        return
    if scenario == "ttl":
        cache = ResearchCache(limit=2, ttl=x["ttl"])
        item = providers.ResearchResult("test", "q", "", ({"details": {"value": 1}},))
        with patch("backend.research.cache.time", monotonic=lambda: 100):
            cache.put("q", item)
            item.sources[0]["details"]["value"] = 2
        expiry = 100+x["ttl"]
        with patch("backend.research.cache.time", monotonic=lambda: expiry-1):
            first = cache.get("q")
            require(first and first.sources[0]["details"]["value"] == 1, "writer_alias")
            first.sources[0]["details"]["value"] = 3
        with patch("backend.research.cache.time", monotonic=lambda: expiry+x["shift"]):
            found = cache.get("q")
            require((found is not None) == x["expected"], "cache_expiry")
            require(not found or found.sources[0]["details"]["value"] == 1, "reader_alias")
        return

    with (patch.object(providers, "_CACHE", ResearchCache()),
          patch.object(providers, "_tavily_key", return_value="test"),
          patch.object(providers, "_youtube_key", return_value="test"),
          patch.object(providers, "_gemini_search_enabled", return_value=False),
          patch.object(providers, "_gemini_key", return_value=""),
          patch.object(providers, "_request_json") as send):
        if scenario == "private":
            _, meta = providers.execute_research(x["query"], topic=x["topic"])
            require(not send.called and meta["status"] == "privacy_blocked" and not meta["sources"],
                    "privacy_boundary")
        elif scenario == "transport":
            errors = {"quota_exhausted": "limite de uso configurado",
                      "rate_limited": "limite temporário de requisições", "error": "indisponível"}
            if x["issue"] in errors:
                send.side_effect = providers.ResearchError(errors[x["issue"]])
            else:
                send.return_value = {"results": []}
            _, meta = providers.execute_research(x["query"], topic="general")
            require(send.call_count == 1 and meta["status"] == x["issue"] and not meta["sources"]
                    and not len(providers._CACHE), "transport_policy")
        elif scenario == "source":
            url = "https://example.org/info"
            record = {"url": url, "title": x["query"], "content": "Uma referência de teste."}
            send.return_value = {"results": [dict(record, url="http://example.org/"), record, record]}
            query = ("AUTORIZO PESQUISA EXTERNA: " if x["authorized"] else "") + x["query"]
            first, second = [providers.search_tavily(query, topic=x["topic"]) for _ in range(2)]
            require([s["url"] for s in first.sources] == [url] and first.sources == second.sources,
                    "source_filter")
            require(first.cache_status == "api" and (second.cache_status == "cache") == x["expected_cache"]
                    and send.call_count == (1 if x["expected_cache"] else 2), "cache_policy")
        else:
            raise ValueError(scenario)


def validation(scenario, x):
    if scenario == "citation":
        actual = normalize_citation_text(x["text"], {x["key"]: x["number"]})
        require(actual == (x["expected"], 1, 1), "citation_integrity")
    elif scenario == "static":
        report = validate_python_answer(f"~~~python\n{x['code']}\n~~~")
        expected = [x["issue"]] if x["issue"] else []
        require(report.blocks == 1 and [i.kind for i in report.issues] == expected, "static_diagnostic")
    elif scenario == "imports":
        prefix = "~~~python\nimport math\n~~~\n~~~py\n"
        tail = f"print(math.sqrt({x['value']}))\n~~~"
        question = "Mostre o erro proposital." if x["intentional"] else "Calcule em Python."
        original = validate_python_answer(prefix + tail, question)
        require(original.blocks == 2 and [i.kind for i in original.issues] == ["name"], "missing_diagnostic")
        text, report = complete_example_imports(prefix + tail, question, original)
        expected = prefix + ("" if x["intentional"] else "import math\n") + tail
        require(text == expected and report.passed != x["intentional"] and
                report == validate_python_answer(text, question), "wrong_repair")
    else:
        raise ValueError(scenario)
