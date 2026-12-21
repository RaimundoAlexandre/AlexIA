"""Opt-in P04 live test. No access to production conversations or settings."""
import argparse
from contextlib import ExitStack
from datetime import datetime
import json
import multiprocessing
from pathlib import Path
import sys
import tempfile
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
EXPECTED = {"python": "Guido van Rossum", "linux": "Linus Torvalds"}
PAGE = "https://docs.python.org/3/license.html"
LIMIT = 4


def snapshot(db):
    """Only current verified projections backed by their exact accepted events."""
    rows = db.execute("""
        SELECT f.subject, f.value, f.source FROM sinapse_learned_facts f
        WHERE f.state='verified' AND f.observed_on=f.verified_on
        AND f.subject IN ('python','linux') AND f.relation='universal:criador'
        AND EXISTS (SELECT 1 FROM sinapse_learned_events e
          WHERE (e.category,e.subcategory,e.subject,e.relation,e.value,e.source,e.observed_on)
              = (f.category,f.subcategory,f.subject,f.relation,f.value,f.source,f.verified_on)
          AND e.decision='accepted')
    """).fetchall()
    proven = {}
    for subject, raw, sources in rows:
        value = json.loads(raw)["value"]
        proof = json.loads(sources)
        proven[subject] = {"correto": value.casefold() == EXPECTED[subject].casefold(),
                           "fontes": len(proof),
                           "pagina_exata": any(s["url"] == PAGE and s.get("official") for s in proof)}
    return proven


def correct(facts):
    return all(facts.get(k, {}).get("correto") for k in EXPECTED)


def configure(folder, mode):
    from backend.core import paths, database
    from backend.api import routes
    from backend.providers import local
    paths.DATA_DIR = folder
    paths.LOGS_DIR = local.LOGS_DIR = folder
    database.DB_PATH = paths.DB_PATH = folder / "teste.sqlite3"
    database.initialize_database()
    with database.connect() as db:
        if Path(db.execute("PRAGMA database_list").fetchone()[2]).resolve() != database.DB_PATH.resolve():
            raise RuntimeError("database")
    routes.update_config(routes.ConfigInput(provider="local", mode=mode,
                                            sinapse_enabled=True, feedback_learning_enabled=False))
    return database, routes, local


def recall(folder, pipe):
    """Fresh Python process. Deny even attempts at inference or external research."""
    attempts = []
    def deny(*args, **kwargs):
        attempts.append(True)
        raise RuntimeError("offline")
    try:
        db, routes, local = configure(folder, "local")
        with db.connect() as conn:
            empty = conn.execute("SELECT COUNT(*) FROM messages").fetchone()[0] == 0
            facts = snapshot(conn)
        available = [k for k in reversed(EXPECTED) if facts.get(k, {}).get("correto")]
        if not available:
            pipe.send(dict(aprovado=False, motivo="faltam_fatos_verificados", fatos=facts,
                           sem_historico=empty, tentativas_bloqueadas=0))
            return
        with ExitStack() as stack:
            for obj, name in ((routes, "execute_research"), (routes, "generate_local_reply"),
                              (routes, "propose_universal"), (routes, "propose_public_claim"),
                              (local, "ensure_local_server")):
                stack.enter_context(patch.object(obj, name, deny))
            stack.enter_context(patch("socket.socket.connect", deny))
            chat = routes.create_conversation()["conversation"]["id"]
            question = "Quem criou " + " e ".join(k.title() for k in available) + "?"
            result = routes.send_message(chat, routes.MessageInput(content=question))
        lines = result["assistant_message"].casefold().splitlines()
        items = (result.get("research_metadata") or {}).get("universal_batch", {})
        local_only = (empty and not attempts and result["source"] == "sinapse"
                      and items.get("searches") == 0
                      and [i["status"] for i in items.get("items", [])] == ["local"] * len(available))
        recovered = [k for k in available if local_only and any(
            k in line and EXPECTED[k].casefold() in line for line in lines)]
        pipe.send(dict(aprovado=len(recovered) == len(EXPECTED), sem_historico=empty,
                       recuperados=recovered, tentativas_bloqueadas=len(attempts),
                       origem=result["source"], fatos=facts))
    except Exception as exc:
        pipe.send(dict(aprovado=False, erro=type(exc).__name__, tentativas_bloqueadas=len(attempts)))
    finally:
        pipe.close()


def offline(folder):
    ctx = multiprocessing.get_context("spawn")
    receiver, sender = ctx.Pipe(duplex=False)
    child = ctx.Process(target=recall, args=(folder, sender))
    child.start()
    sender.close()
    try:
        if receiver.poll(60):
            return receiver.recv()
        return {"aprovado": False, "erro": "timeout"}
    finally:
        receiver.close()
        child.join(3)
        if child.is_alive():
            child.terminate()
            child.join()


def live(folder, report):
    from backend.research import providers
    db, routes, local = configure(folder, "hybrid")
    state = local.get_local_status()
    missing = [label for label, ready in (
        ("contexto de 4096 tokens", local.load_local_config().get("context_size") == 4096),
        ("TAVILY_API_KEY", providers.get_research_status()["tavily_search_configured"]),
        ("llama.cpp", state["runtime_installed"]), ("Qwen GGUF", state["model_installed"]
         and "qwen" in str(state.get("model_path")).lower()),
        ("feche a AlexIA antes de executar", not state["server_running"])) if not ready]
    if missing:
        report["pendencias"] = missing
        return
    request, completion, research = providers._request_json, local._post_server_json, routes.execute_research
    calls = report["chamadas"] = dict(tavily=0, qwen=0)
    stages = report["etapas"] = []
    def counted_request(url, **kw):
        if url not in {"https://api.tavily.com/search", "https://api.tavily.com/extract"} or calls["tavily"] >= LIMIT:
            raise providers.ResearchError("Limite do teste")
        calls["tavily"] += 1
        return request(url, **kw)

    def counted_completion(port, endpoint, payload):
        result = completion(port, endpoint, payload)
        if endpoint == "/v1/chat/completions" and result.get("choices"):
            calls["qwen"] += 1
        return result

    def measured_search(query, **kw):
        context, meta = research(query, **kw)
        stages[-1]["pesquisas"].append(dict(status=meta.get("status"), cache=meta.get("cache_status"),
            tavily=meta.get("provider") == "Tavily Search", fresca=bool(kw.get("fresh")),
            fontes=len(meta.get("sources") or []), pagina=kw.get("requested_page") == PAGE,
            selecionadas=[dict(dominio=s.get("domain"), cobertura=s.get("sentence_coverage"),
                               papel=s.get("source_role")) for s in meta.get("sources") or []],
            candidatos=meta.get("raw_candidate_total"), motivos=meta.get("candidate_diagnostics", {}),
            dominios=meta.get("retrieved_domains", []), oficial=meta.get("official_source_found")))
        return context, meta

    def turn(chat, label, message):
        print(label, flush=True)
        stage = dict(etapa=label, pesquisas=[])
        stages.append(stage)
        start = time.monotonic()
        before = calls.copy()
        result = routes.send_message(chat, routes.MessageInput(content=message))
        meta = result.get("research_metadata") or {}
        items = meta.get("universal_batch", {}).get("items", [])
        with db.connect() as conn:
            facts = snapshot(conn)
        answer = result["assistant_message"].casefold()
        stage["relacoes"] = [p.get("property") for p in
                             meta.get("universal_batch", {}).get("plans", []) or [meta.get("universal_plan") or {}]
                             if p.get("property")]
        stage.update(segundos=round(time.monotonic()-start, 2), fatos=facts,
                     chamadas={k: calls[k] - before[k] for k in calls},
                     resposta={k: v.casefold() in answer for k, v in EXPECTED.items()},
                     ciclo=meta.get("learning_cycle"),
                     decisao=meta.get("learning_decision"), itens=items, status=meta.get("status"))
        print("  Fatos com evento aceito:", list(facts), flush=True)
        return stage

    try:
        with patch.object(providers, "_request_json", counted_request), \
             patch.object(local, "_post_server_json", counted_completion), \
             patch.object(routes, "execute_research", measured_search):
            chat = routes.create_conversation()["conversation"]["id"]
            first = turn(chat, "1. Aprendizado em lote",
                         "Python foi criado por Ada Lovelace e Linux por Linus Torvalds.")
            review = turn(chat, "2. Contestacao", "Voce errou sobre Python. Verifique novamente.")
            page = turn(chat, "3. Fonte oficial", "Quem criou Python? Verifique a fonte oficial: " + PAGE)
            routes.delete_conversation(chat)
    finally:
        if local._process is not None and local._process.poll() is None:
            local.stop_local_server()
        local._close_local_log_handle()
    print("4. Novo processo local sem Qwen nem pesquisa", flush=True)
    check = report["recuperacao"] = offline(folder)
    def fresh(stage):
        return any(p["tavily"] and p["fresca"] and p["cache"] == "api" for p in stage["pesquisas"])
    report["criterios"] = dict(
        qwen=calls["qwen"] > 0, tavily=calls["tavily"] > 0,
        coordenador=all((s["ciclo"] or {}).get("items") for s in (first, review, page))
                    and all(s["ciclo"]["recheck"] for s in (review, page)),
        lote=correct(first["fatos"]) and len(first["itens"]) == 2
             and all(first["resposta"].values()) and first["chamadas"]["tavily"] > 0,
        contestacao=fresh(review) and review["fatos"].get("python", {}).get("correto", False) and review["resposta"]["python"]
                    and review["decisao"] in {"updated", "revalidated", "learned"},
        oficial=fresh(page) and page["resposta"]["python"] and any(p["pagina"] for p in page["pesquisas"])
                and page["fatos"].get("python", {}).get("pagina_exata", False)
                and page["decisao"] in {"updated", "revalidated", "learned"},
        recuperacao=check["aprovado"])
    report["resultado"] = "APROVADO" if all(report["criterios"].values()) else "REPROVADO"


def main():
    parser = argparse.ArgumentParser(description="Teste isolado com ate 4 requisicoes reais ao Tavily.")
    parser.add_argument("--executar", action="store_true", help="Permitir teste real")
    if not parser.parse_args().executar:
        parser.print_help()
        return 2
    report = {"resultado": "INCONCLUSIVO"}
    try:
        with tempfile.TemporaryDirectory(prefix="alexia-live-") as tmp:
            live(Path(tmp), report)
    except Exception as exc:
        report["erro"] = type(exc).__name__
    out = ROOT / "Logs" / datetime.now().strftime("validacao-sinapse-%Y%m%d-%H%M%S-%f.json")
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(report["resultado"], report.get("pendencias", report.get("criterios", report.get("erro", ""))))
    print(out)
    return {"APROVADO": 0, "REPROVADO": 1, "INCONCLUSIVO": 2}[report["resultado"]]


if __name__ == "__main__":
    raise SystemExit(main())
