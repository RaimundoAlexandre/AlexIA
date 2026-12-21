"""Small field suite for unseen facts. Expected answers never enter the model prompt.

Only the disposable validation DB and the ordinary chat route are used.
No facts are seeded, no production settings or model weights are changed.
"""
import json
import re
from unittest.mock import patch

from backend.memory.semantic_v7.engine import attribute_coverage, norm, valid_url

# Stable public facts; these expectations belong exclusively to the evaluator.
CASES = {
    "geografia": {
        "subjects": ("Nova Zelândia", "New Zealand"),
        "properties": ("capital", "cidade capital", "capital do país"),
        "values": ("Wellington",),
        "path": ("geografia", "paises"),
        "scope": "",  # The fixture names an unambiguous country, no qualifier.
    },
    "literatura": {
        "subjects": ("Frankenstein", "romance Frankenstein", "livro Frankenstein"),
        "properties": ("autor", "autora", "escritor", "escritora", "escrito por", "autoria", "autor do livro", "autor do romance"),
        "values": ("Mary Shelley", "Mary Wollstonecraft Shelley"),
        "path": ("educacao", "literatura"),
    },
    "quimica": {
        "subjects": ("tungstênio", "tungstenio", "wolfrâmio", "wolframio"),
        "properties": ("símbolo", "símbolo químico", "símbolo do elemento", "símbolo do elemento químico"),
        "values": ("W",),
        "path": ("ciencias", "quimica"),
    },
    "pintura": {
        "subjects": ("Guernica", "quadro Guernica", "pintura Guernica"),
        "properties": ("autor", "pintor", "criador", "pintado por", "autoria", "artista", "autor da pintura"),
        "values": ("Pablo Picasso", "Pablo Ruiz Picasso", "Picasso"),
        "path": ("artes_cultura", "pintura"),
    },
}


def canonical(value):
    return norm(value).strip(" .!?\"'") if isinstance(value, str) else ""


def matches(value, choices):
    return canonical(value) in {canonical(v) for v in choices}


def subject_matches(item, case):
    return matches(item.get("subject"), case["subjects"])


def snapshot(database, item):
    """Read back the projection and its exact journal event, never write."""
    with database.connect() as db:
        row = db.execute("""SELECT f.*, e.payload AS journal FROM sinapse_v7_facts f
                            JOIN sinapse_v7_events e ON e.id=f.event_id WHERE f.event_id=?""",
                         (item.get("event_id"),)).fetchone()
    if row is None:
        return None
    result = dict(row)
    if json.loads(result["journal"]) != {k: result[k] for k in
            ("key", "value", "proof", "verified", "category", "subcategory")}:
        return None
    return result


def observation(database, trace, key, *, status, expected=None):
    """Assess content, category, provenance and actual persistence independently."""
    case = CASES[key]
    candidates = [x for x in trace.get("items", []) if subject_matches(x, case)]
    item = candidates[0] if len(candidates) == 1 else {}
    row = snapshot(database, item)
    evidence = json.loads(row["proof"]) if row else []
    valid_evidence = bool(isinstance(evidence, list) and evidence and
                          all(isinstance(s, dict) and valid_url(s.get("url")) and
                              {"publisher", "text", "official"} <= s.keys() for s in evidence)
                          and attribute_coverage(evidence))
    checks = {
        "entity": bool(item),
        "property": matches(item.get("property"), case["properties"]),
        "value": matches(item.get("value"), case["values"]),
        "category": (item.get("category"), item.get("subcategory")) == case["path"],
        "status": item.get("status") == status,
        "persisted": bool(row and all(row[k] == item.get(k) for k in
                          ("subject", "scope", "property", "value", "category", "subcategory", "event_id"))),
        "proof": valid_evidence,
    }
    if "scope" in case:
        checks["scope"] = bool(item) and item.get("scope") == case["scope"]
    if status == "local":
        checks.update(same_event=bool(expected and row == expected and item.get("event_id") in
                      trace.get("retrieval", {}).get("used_event_ids", [])),
                      no_search=trace.get("search_calls") == trace.get("search_requests") == 0)
    else:
        checks["research"] = trace.get("search_requests", 0) > 0 and item.get("reason") == "verified"
    return checks, row, item


def event_count(database):
    with database.connect() as db:
        return db.execute("SELECT count(*) FROM sinapse_v7_events").fetchone()[0]


def run_organic(report, turn, chat, mode, database, local, providers):
    checks = report["organic_checks"] = {}
    details = report["organic_details"] = {}
    saved = {}

    def record(name, components, trace, item=None):
        # Verify the user-facing answer too, not only internal retrieval metadata.
        answer = canonical(report["turns"][-1]["answer"])
        if item is not None:
            value = canonical(item.get("value"))
            components["answer_contains_value"] = bool(value and re.search(
                r"(?<!\w)" + re.escape(value) + r"(?!\w)", answer))
        else:
            components["nonempty_social_reply"] = bool(answer and not any(
                phrase in answer for phrase in ("nao consegui confirmar", "nao consegui interpretar",
                                                 "nao vou registrar", "evidencias suficientes")))
        checks[name] = all(components.values())
        details[name] = dict(checks=components, event_id=(item or {}).get("event_id"),
                             model_calls=trace.get("model_calls", 0),
                             search_requests=trace.get("search_requests", 0))

    with database.connect() as db:
        existing = [dict(row) for row in db.execute("SELECT subject FROM sinapse_v7_facts")]
    novel = {key: not any(subject_matches(row, case) for row in existing) for key, case in CASES.items()}
    mode("hybrid")
    c = chat()
    trace = turn("inedito_afirmacao", c, "A capital da Nova Zelândia é Wellington.")
    components, row, item = observation(database, trace, "geografia", status="learned")
    components.update(novel=novel["geografia"], isolated=len(trace.get("items", [])) == 1)
    record("aprendizado_geografia", components, trace, item)
    saved["geografia"] = row if all(v for k,v in components.items() if k != "category") else None

    trace = turn("inedito_contestacao", c, "Acho que você errou. A capital da Nova Zelândia é Auckland.")
    components, row, item = observation(database, trace, "geografia", status="revalidated")
    before = saved["geografia"]
    components["same_identity"] = bool(before and row and row["key"] == before["key"]
                                        and row["event_id"] != before["event_id"])
    record("autocorrecao", components, trace, item)
    if all(v for k,v in components.items() if k != "category"):
        saved["geografia"] = row

    before = event_count(database)
    trace = turn("inedito_social", c, "Obrigado pela ajuda!")
    record("interacao_social", {"no_search": trace.get("search_requests", 0) == 0,
                                "no_write": event_count(database) == before,
                                "no_facts": not trace.get("items")}, trace)
    before = event_count(database)
    trace = turn("inedito_continuidade", c, "Qual é mesmo a capital dela?")
    components, _, item = observation(database, trace, "geografia", status="local", expected=saved["geografia"])
    components.update(no_write=event_count(database) == before, isolated=len(trace.get("items", [])) == 1)
    record("continuidade", components, trace, item)

    trace = turn("inedito_lote", chat(), "Quem escreveu o romance Frankenstein e qual é o símbolo químico do tungstênio?")
    for key in ("literatura", "quimica"):
        components, row, item = observation(database, trace, key, status="learned")
        components.update(novel=novel[key], batch=len(trace.get("items", [])) == 2)
        record("aprendizado_"+key, components, trace, item)
        saved[key] = row if all(v for k,v in components.items() if k != "category") else None

    trace = turn("inedito_pintura", chat(), "Estava lendo sobre arte. Quem pintou o quadro Guernica?")
    components, row, item = observation(database, trace, "pintura", status="learned")
    components.update(novel=novel["pintura"], isolated=len(trace.get("items", [])) == 1)
    record("aprendizado_pintura", components, trace, item)
    saved["pintura"] = row if all(v for k,v in components.items() if k != "category") else None

    # Stop the inference server once; both retrievals occur in new local chats.
    if local._process is not None:
        local.stop_local_server()
    mode("local")
    for label, question, keys in (
        ("inedito_reinicio_geo_arte", "Qual é a capital da Nova Zelândia e quem pintou o quadro Guernica?",
         ("geografia", "pintura")),
        ("inedito_reinicio_livro_elemento", "Qual é a autoria do romance Frankenstein e qual é o símbolo químico do tungstênio?",
         ("literatura", "quimica")),
    ):
        before = event_count(database)
        with patch.object(providers, "_request_json", side_effect=AssertionError("rede proibida no modo local")) as web:
            trace = turn(label, chat(), question)
        unchanged = event_count(database) == before
        for key in keys:
            components, _, item = observation(database, trace, key, status="local", expected=saved[key])
            components.update(no_network=not web.called, no_write=unchanged,
                              batch=len(trace.get("items", [])) == 2)
            record("recuperacao_"+key, components, trace, item)

    organic_turns = [t["trace"] for t in report["turns"] if t["label"].startswith("inedito_")]
    report["organic_summary"] = dict(passed=sum(checks.values()), total=len(checks),
        approved=len(checks) == 11 and all(checks.values()), novel_topics=novel,
        search_requests=sum(t.get("search_requests", 0) for t in organic_turns),
        model_calls=sum(t.get("model_calls", 0) for t in organic_turns))


def run_v22_regressions(report, turn, chat, mode, database, providers):
    """Additional real-route checks; expected answers are evaluator-only.
    No seeded facts, no production writes, and only one new internet topic.
    """
    checks=report["regression_checks"]={}
    mode("hybrid")
    trace=turn("inedito_regressao_descricao",chat(),"Fale sobre Edimburgo.")
    found=[i for i in trace.get("items",[]) if canonical(i.get("subject"))=="edimburgo"]
    item=found[0] if len(found)==1 else {}
    row=snapshot(database,item)
    checks["descricao_hibrida"] = bool(row and item.get("status")=="learned"
        and item.get("reason")=="verified" and trace.get("search_requests",0)>0
        and attribute_coverage(json.loads(row["proof"])))
    before=event_count(database)
    mode("local")
    with patch.object(providers,"_request_json",side_effect=AssertionError("rede proibida no modo local")) as web:
        trace=turn("inedito_regressao_local",chat(),"Fale sobre Edimburgo.")
    local=[i for i in trace.get("items",[]) if canonical(i.get("subject"))=="edimburgo"]
    checks["descricao_local_consistente"]=bool(not web.called and event_count(database)==before
        and len(local)==1 and (local[0].get("status")=="local" and row
            and local[0].get("event_id")==row["event_id"] if row else local[0].get("status")=="offline"))
    with patch.object(providers,"_request_json",side_effect=AssertionError("rede proibida no modo local")) as web:
        trace=turn("inedito_regressao_lote_parcial",chat(),
                   "Quem escreveu o romance Frankenstein? E qual é o símbolo químico do paládio?")
    items=trace.get("items",[])
    checks["recuperacao_parcial_explicita"]=bool(not web.called and len(items)==2
        and any(subject_matches(i,CASES["literatura"]) and i.get("status")=="local" for i in items)
        and any(canonical(i.get("subject")) in {"paladio","paládio"} and i.get("status")=="offline" for i in items)
        and event_count(database)==before)
    report["regression_summary"]=dict(passed=sum(checks.values()),total=len(checks),
                                      approved=all(checks.values()))
