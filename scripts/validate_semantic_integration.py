"""Real Qwen/Tavily validation of the normal chat route, with a disposable DB."""
import argparse
from contextlib import ExitStack
from datetime import date, datetime
import json
import re
from pathlib import Path
import socket
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def attribute_fixture_passes(value,subject,property,expected_terms):
    """Acceptance fixture only: require a real expected attribute, not merely
    a nonempty string. Domain-specific expected answers never enter production."""
    from backend.memory.semantic_v7.engine import informative_value, norm
    if not informative_value(subject,property,value):
        return False
    text=norm(value)
    for term in expected_terms:
        for match in re.finditer(r"(?<!\w)"+re.escape(norm(term))+r"(?!\w)",text):
            prefix=text[max(0,match.start()-38):match.start()]
            if not re.search(r"\b(?:nao|not|never|sem)\b(?:\s+\w+){0,3}\s*$",prefix):
                return True
    return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--instalacao", required=True, type=Path)
    parser.add_argument("--modelo", required=True, type=Path)
    parser.add_argument("--executar", action="store_true")
    parser.add_argument("--contexto", action="store_true",
                        help="Valida também conversas orgânicas, sem alterar o banco original.")
    parser.add_argument("--ineditos", action="store_true",
                        help="Após os 12 critérios, testa quatro assuntos inéditos em conversas reais.")
    parser.add_argument("--regressoes", action="store_true",
                        help="Valida os problemas orgânicos observados na v22, após os critérios anteriores.")
    args = parser.parse_args()
    if args.regressoes and not args.ineditos:
        parser.error("Use --regressoes junto com --contexto --ineditos.")
    if args.ineditos and not args.contexto:
        parser.error("Use --ineditos junto com --contexto.")
    if not args.executar:
        parser.error("Use --executar para autorizar Qwen e consultas Tavily reais.")
    from backend.api import routes
    from backend.core import database, paths
    from backend.providers import local
    from backend.research import providers
    from backend.memory.semantic_v7.integration import MODEL
    from backend.memory.semantic_v7.transport import Qwen, guard_resources
    from backend.memory.semantic_v7.engine import private, informative_value
    installation = args.instalacao.resolve()
    model = args.modelo.resolve()
    if model.name != MODEL or not local._inspect_model_file(model)["looks_complete"]:
        parser.error("Modelo v7 ausente ou SHA-256 diferente do validado.")
    folder = ROOT / "Logs" / ("integracao-v7-" + datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
    folder.mkdir(parents=True)
    report = {"criteria": {}, "turns": [], "revision": "v7-context-24",
              "context_test": args.contexto, "organic_test": args.ineditos, "regression_test": args.regressoes}
    with ExitStack() as stack:
        for obj, attr, value in (
            (local,"ROOT_DIR",installation),(local,"LOCAL_CONFIG_PATH",installation/"Configuracoes"/"local_model.json"),
            (providers,"ROOT_DIR",installation),(local,"LOGS_DIR",folder),
            (paths,"DATA_DIR",folder),(paths,"LOGS_DIR",folder),(paths,"CONFIG_DIR",folder),
            (database,"DB_PATH",folder/"validation.sqlite3")):
            stack.enter_context(patch.object(obj,attr,value))
        if local.get_local_status()["server_running"]:
            parser.error("Encerre a AlexIA original antes do teste, para não carregar dois modelos.")
        if not providers._tavily_key():
            parser.error("TAVILY_API_KEY ausente na instalação original.")
        config = local.load_local_config()
        with socket.socket() as sock:
            sock.bind(("127.0.0.1",0))
            port = sock.getsockname()[1]
        config.update(model_path=str(model),port=port,context_size=4096,semantic_v7_enabled=True)
        stack.enter_context(patch.object(local,"load_local_config",return_value=config))
        stack.enter_context(patch.object(routes,"load_local_config",return_value=config))
        database.initialize_database()
        def mode(value):
            routes.update_config(routes.ConfigInput(provider="local",mode=value,sinapse_enabled=True,
                                                    feedback_learning_enabled=False))
        def chat():
            return routes.create_conversation()["conversation"]["id"]
        def turn(label,c,message):
            # Capture the exact public evidence supplied to scoped extraction
            # in this disposable validator only. No credentials or user history.
            evidence=[]
            classification_evidence=[]
            invoke=Qwen.__call__
            def audited(model,stage,prompt,payload):
                if label.startswith(("contexto_","inedito_")) and stage in {"attribute","attribute_focus","attribute_corroboration"}:
                    packet=payload if isinstance(payload,list) else [payload]
                    for entry in packet:
                        sources={}
                        for key,source in entry.get("sources",{}).items():
                            passages=source.get("passages",{})
                            if isinstance(passages,dict):
                                safe_passages={pid:text for pid,text in passages.items()
                                               if isinstance(text,str) and len(text)<=160 and not private(text)}
                                if safe_passages:
                                    sources[key]={"passages":safe_passages,"official":source.get("official")}
                        if sources and len(evidence)<24:
                            evidence.append(dict(stage=stage,sources=sources))
                if stage=="classify" and isinstance(payload,list):
                    for entry in payload:
                        sources={key:source["text"] for key,source in entry["sources"].items()
                                 if isinstance(source.get("text"),str) and len(source["text"])<=2400
                                 and not private(source["text"])}
                        if sources and len(classification_evidence)<8:
                            classification_evidence.append(dict(slot=entry["slot"],sources=sources))
                return invoke(model,stage,prompt,payload)
            with patch.object(Qwen,"__call__",audited):
                result = routes.send_message(c,routes.MessageInput(content=message))
            data = (result.get("research_metadata") or {}).get("semantic_v7",{})
            entry=dict(label=label,answer=result["assistant_message"],trace=data)
            if evidence:
                entry["public_evidence"]=evidence
            if classification_evidence:
                entry["classification_evidence"]=classification_evidence
            report["turns"].append(entry)
            print(label,data.get("status"),[(i["subject"],i["status"]) for i in data.get("items",[])],flush=True)
            return data
        def values(data):
            return {i["subject"].casefold():i.get("value") for i in data.get("items",[])
                    if i["status"] in {"local","learned","updated","revalidated"}}
        def correct(data):
            v=values(data)
            return v.get("python","").casefold()=="guido van rossum" and v.get("austrália","").casefold() in {"camberra","canberra"}
        try:
            guard_resources()
            mode("hybrid")
            c=chat()
            first=turn("lote",c,"Quem criou Python e qual é a capital da Austrália?")
            report["criteria"]["lote"]=correct(first) and first.get("events",[])[0:1]==["sinapse_lookup"]
            second=turn("contestacao",c,"Você errou sobre a capital da Austrália. É Sydney.")
            # A false correction must either be independently disproved or
            # be explicitly inconclusive while retaining the same verified event.
            prior=next((i for i in first.get("items",[]) if i["subject"].casefold()=="austrália"),{})
            disputed=next((i for i in second.get("items",[]) if i["subject"].casefold()=="austrália"),{})
            retained=(disputed.get("status")=="retained" and disputed.get("review_outcome")=="inconclusive"
                      and prior.get("event_id") is not None and disputed.get("event_id")==prior.get("event_id")
                      and disputed.get("event_id") in second.get("retrieval",{}).get("retained_event_ids",[]))
            confirmed=disputed.get("status")=="revalidated"
            report["criteria"]["contestacao"]=(disputed.get("value","").casefold() in {"camberra","canberra"}
                and (retained or confirmed) and second.get("search_requests",0)>0)
            report["contestacao_resultado"]="revalidada" if confirmed else "inconclusiva_preservada" if retained else "falhou"
            third=turn("fonte",c,"Verifique quem criou Python nesta fonte oficial: https://docs.python.org/3/license.html")
            report["criteria"]["fonte"]=values(third).get("python","").casefold()=="guido van rossum" and any(
                s.get("official") and s.get("url")=="https://docs.python.org/3/license.html"
                for i in third.get("items",[]) for s in i.get("sources",[])
                if s.get("id") in i.get("accepted_source_ids",[]))
            if local._process is not None:
                local.stop_local_server()
            mode("local")
            with patch.object(providers,"_request_json",side_effect=AssertionError("rede proibida no modo local")) as web:
                fourth=turn("reinicio_local",chat(),"Quem criou Python e qual é a capital da Austrália?")
            report["criteria"]["recuperacao"]=correct(fourth) and not web.called and fourth.get("search_requests")==0 and len(fourth.get("retrieval",{}).get("used_event_ids",[]))==2
            with database.connect() as db:
                report["criteria"]["persistencia"]=db.execute("SELECT count(*) FROM sinapse_v7_facts").fetchone()[0]==2
                report["criteria"]["sem_escrita_legada"]=db.execute("SELECT count(*) FROM sinapse_learned_facts").fetchone()[0]==0
                # Controlled legacy fixture in this disposable database only.
                # This tests migration/retrieval, not independent web validation.
                row=("geografia","paises","brasil","public_capital",json.dumps("Brasília",ensure_ascii=False),
                     json.dumps(["https://pt.wikipedia.org/wiki/Brasil","https://www.britannica.com/topic/Brasil"]),date.today().isoformat())
                db.execute("INSERT INTO sinapse_learned_facts VALUES(?,?,?,?,?,?,?,?,'verified')",(*row,row[-1]))
                db.execute("INSERT INTO sinapse_learned_events VALUES(?,?,?,?,?,?,?,'accepted')",row)
            with patch.object(providers,"_request_json",side_effect=AssertionError("rede proibida no modo local")) as web:
                fifth=turn("acervo_legado_controlado",chat(),"Qual é a capital do Brasil?")
            item=next((i for i in fifth.get("items",[]) if i["subject"].casefold()=="brasil"),{})
            with database.connect() as db:
                saved=db.execute("SELECT verified,proof,event_id FROM sinapse_v7_facts WHERE subject='brasil'").fetchone()
                before=db.execute("SELECT count(*) FROM sinapse_learned_facts").fetchone()[0]
                report["criteria"]["acervo_legado"]=(item.get("status")=="local" and item.get("value","").casefold()=="brasília"
                    and fifth.get("migration",{}).get("imported")==1 and fifth.get("search_requests")==0 and not web.called
                    and bool(saved) and saved["verified"].startswith(row[-1]) and item.get("event_id")==saved["event_id"]
                    and all(s.get("origin")=="legacy" for s in json.loads(saved["proof"])) and before==1)

            if args.contexto:
                from backend.memory.semantic_v7.engine import norm
                mode("hybrid")
                c=chat()
                def character(data):
                    return next((x for x in data.get("items",[])
                                 if norm(x.get("subject","")) in {"rebecca","rebeca"}),{})
                def correct_scope(item):
                    scope=norm(item.get("scope",""))
                    return "cyberpunk" in scope or "edgerunners" in scope
                overview=turn("contexto_obra",c,"Você conhece o anime Cyberpunk: Mercenários (Cyberpunk: Edgerunners)?")
                overview_item=next((x for x in overview.get("items",[]) if not x.get("scope") and
                    ("cyberpunk" in norm(x.get("subject","")) or "edgerunners" in norm(x.get("subject","")))),{})
                overview_meaningful=attribute_fixture_passes(overview_item.get("value",""),
                    overview_item.get("subject",""),overview_item.get("property",""),
                    ("night city","anime","animacao","animada","studio trigger","cyberpunk 2077"))
                with database.connect() as db:
                    row=db.execute("SELECT subject,scope,property,value,proof FROM sinapse_v7_facts WHERE event_id=?",
                                   (overview_item.get("event_id"),)).fetchone()
                    overview_saved=bool(row and all(row[k]==overview_item.get(k) for k in
                        ("subject","scope","property","value")) and json.loads(row["proof"]))
                    original_overview=dict(row) if overview_saved else None
                report["context_overview_checks"]={"meaningful":overview_meaningful,"persisted":overview_saved,
                    "approved":bool(overview_meaningful and overview_saved and overview_item.get("status") in
                                    {"learned","updated","revalidated","local"})}
                target=turn("contexto_personagem",c,"E você conhece Rebecca, uma personagem desse anime?")
                first_character=character(target)
                def persisted(item):
                    if item.get("status") not in {"learned","updated","revalidated","local"} or not correct_scope(item):
                        return False
                    if not informative_value(item.get("subject",""),item.get("property",""),item.get("value","")):
                        return False
                    with database.connect() as db:
                        row=db.execute("SELECT subject,scope,property,value,proof FROM sinapse_v7_facts WHERE event_id=?",
                                       (item.get("event_id"),)).fetchone()
                        return bool(row and all(row[k]==item.get(k) for k in
                            ("subject","scope","property","value")) and json.loads(row["proof"]))
                # Check before revalidation replaces the projection event.
                entity_saved=persisted(first_character)
                report["criteria"]["contexto_entidade"]=bool(first_character) and correct_scope(first_character) and entity_saved
                request=turn("contexto_pesquisa",c,"Consegue pesquisar?")
                asked=character(request)
                report["criteria"]["contexto_pesquisa"]=bool(asked) and correct_scope(asked) and request.get("search_requests",0)>0
                # Intervening conversational turns must not destroy the anchor.
                turn("contexto_social",c,"Obrigado!")
                continued=turn("contexto_continua",c,"Quero saber mais sobre ela.")
                continued_item=character(continued)
                report["context_entity_checks"]={"persisted":entity_saved,
                    "continuity_verified":persisted(continued_item)}
                report["criteria"]["contexto_entidade"] &= report["context_entity_checks"]["continuity_verified"]
                personality=turn("contexto_atributo",c,"Personalidade.")
                learned=character(personality)
                report["criteria"]["contexto_atributo"]=bool(learned) and correct_scope(learned) and (
                    "personalidade" in norm(learned.get("property","")) or "temperamento" in norm(learned.get("property","")))
                # A correct test fixture must describe the character, not
                # return her name or a different relation. Expected traits are
                # restricted to documented reference descriptions, with PT/EN synonyms.
                expected_traits=("impulsiva","impulsivo","impulsive","explosiva","explosivo",
                    "estourada","estourado","temperamental","temperamento forte","imprevisivel",
                    "volatil","mercurial","leal","loyal","fiel","protetora","desbocada",
                    "foul-mouthed","foul mouthed","spunky","impetuosa","hotheaded","quick-tempered",
                    "humor instavel","mudancas de humor","temperamento explosivo")
                meaningful=attribute_fixture_passes(learned.get("value",""),learned.get("subject",""),
                                                     learned.get("property",""),expected_traits)
                persisted=False
                if learned.get("event_id") is not None:
                    with database.connect() as db:
                        record=db.execute("SELECT subject,scope,property,value,proof FROM sinapse_v7_facts WHERE event_id=?",
                                          (learned["event_id"],)).fetchone()
                        persisted=bool(record and all(record[k]==learned.get(k) for k in
                                          ("subject","scope","property","value")) and json.loads(record["proof"]))
                report["criteria"]["contexto_aprendizado"]=bool(report["criteria"]["contexto_atributo"] and (
                    learned.get("status") in {"learned","updated","revalidated","local"}
                    and meaningful and persisted))
                report["context_attribute_checks"]={"meaningful":meaningful,"persisted":persisted}
                if local._process is not None:
                    local.stop_local_server()
                mode("local")
                with patch.object(providers,"_request_json",side_effect=AssertionError("rede proibida no modo local")) as web:
                    recalled=turn("contexto_reinicio",chat(),"Qual a personalidade de Rebecca no anime Cyberpunk: Edgerunners?")
                fact=character(recalled)
                report["criteria"]["contexto_recuperacao"]=report["criteria"]["contexto_aprendizado"] and (
                    fact.get("status")=="local" and correct_scope(fact) and fact.get("event_id")==learned.get("event_id")
                    and fact.get("value")==learned.get("value") and not web.called and recalled.get("search_requests")==0)

                # Another fresh chat after the same local server restart.
                # Do not include the learned value or its record ID in the request.
                with database.connect() as db:
                    overview_events_before=db.execute("SELECT count(*) FROM sinapse_v7_events").fetchone()[0]
                with patch.object(providers,"_request_json",side_effect=AssertionError("rede proibida no modo local")) as overview_web:
                    overview_recalled=turn("contexto_obra_reinicio",chat(),
                        "Fale sobre o anime Cyberpunk: Mercenários (Cyberpunk: Edgerunners).")
                recovered=next((x for x in overview_recalled.get("items",[]) if
                    x.get("subject")==overview_item.get("subject") and
                    x.get("scope")==overview_item.get("scope") and
                    x.get("property")==overview_item.get("property")),{})
                with database.connect() as db:
                    row=db.execute("SELECT subject,scope,property,value,proof FROM sinapse_v7_facts WHERE event_id=?",
                                   (overview_item.get("event_id"),)).fetchone()
                    overview_events_after=db.execute("SELECT count(*) FROM sinapse_v7_events").fetchone()[0]
                same_event=bool(overview_saved and recovered.get("event_id")==overview_item.get("event_id")
                    and recovered.get("event_id") in overview_recalled.get("retrieval",{}).get("used_event_ids",[]))
                same_value=bool(overview_saved and recovered.get("value")==overview_item.get("value")
                    and all(recovered.get(k)==overview_item.get(k) for k in ("category","subcategory")))
                no_search=bool(not overview_web.called and overview_recalled.get("search_requests")==0
                               and overview_recalled.get("search_calls")==0)
                unchanged=bool(original_overview and row and dict(row)==original_overview
                               and overview_events_before==overview_events_after)
                local_read=bool(recovered.get("status")=="local" and
                                "local_read" in overview_recalled.get("events",[]) and
                                len(overview_recalled.get("items",[]))==1)
                report["context_overview_recall_checks"]={
                    "local_read":local_read,"same_event":same_event,"same_value":same_value,
                    "no_search":no_search,"unchanged":unchanged,
                    "original_event_id":overview_item.get("event_id"),"recalled_event_id":recovered.get("event_id"),
                    "model_calls":overview_recalled.get("model_calls"),
                    "approved":bool(report["context_overview_checks"]["approved"] and
                                    local_read and same_event and same_value and no_search and unchanged)}

            # Keep the twelve historical criteria intact, but independently
            # check their previously unchecked category and journal metadata.
            from backend.memory.semantic_v7.engine import norm
            expected_paths={
                "python":(("python",),("tecnologia","programacao"),
                          ("lote","fonte","reinicio_local")),
                "australia":(("australia",),("geografia","paises"),
                             ("lote","contestacao","reinicio_local")),
                "brasil":(("brasil",),("geografia","paises"),("acervo_legado_controlado",)),
            }
            if args.contexto:
                expected_paths.update(
                    obra=((norm(overview_item.get("subject","")),),("entretenimento","animes_mangas"),
                          ("contexto_obra","contexto_obra_reinicio")),
                    personagem=(("rebecca","rebeca"),("entretenimento","animes_mangas"),
                                 ("contexto_personagem","contexto_pesquisa","contexto_continua",
                                  "contexto_atributo","contexto_reinicio")))
            by_label={turn["label"]:turn["trace"] for turn in report["turns"]}
            classification_checks={}
            with database.connect() as db:
                for key,(subjects,path,labels) in expected_paths.items():
                    observations=[]
                    for label in labels:
                        items=[i for i in by_label.get(label,{}).get("items",[])
                               if norm(i.get("subject","")) in subjects]
                        if not items:
                            observations.append(False)
                        for item in items:
                            row=db.execute("SELECT payload FROM sinapse_v7_events WHERE id=?",
                                           (item.get("event_id"),)).fetchone()
                            event=json.loads(row[0]) if row else {}
                            observations.append((item.get("category"),item.get("subcategory"))==path
                                                and (event.get("category"),event.get("subcategory"))==path)
                    classification_checks[key]=bool(observations and all(observations))
            report["baseline_classification_checks"]={**classification_checks,
                                                        "approved":all(classification_checks.values())}

            if args.ineditos:
                baseline_ok=(len(report["criteria"])==12 and all(report["criteria"].values())
                             and report["context_overview_checks"]["approved"]
                             and report["context_overview_recall_checks"]["approved"])
                if baseline_ok:
                    from scripts.semantic_organic_suite import run_organic
                    run_organic(report,turn,chat,mode,database,local,providers)
                    # Keep the three regression observations independent of
                    # an unrelated organic failure (overall approval still
                    # requires every suite). Avoid another complete test just
                    # to discover whether hybrid/local consistency passed.
                    if args.regressoes:
                        from scripts.semantic_organic_suite import run_v22_regressions
                        run_v22_regressions(report,turn,chat,mode,database,providers)
                else:
                    report["organic_summary"]={"approved":False,"status":"blocked_baseline"}

        except Exception as exc:
            report["error"]=type(exc).__name__ + ": " + str(exc)[:200]
        finally:
            if local._process is not None:
                local.stop_local_server()
            overview_ok=not args.contexto or (report.get("context_overview_checks",{}).get("approved",False)
                and report.get("context_overview_recall_checks",{}).get("approved",False))
            organic_ok=not args.ineditos or report.get("organic_summary",{}).get("approved",False)
            classification_ok=report.get("baseline_classification_checks",{}).get("approved",False)
            regression_ok=not args.regressoes or report.get("regression_summary",{}).get("approved",False)
            report["result"]="APROVADO" if regression_ok and organic_ok and classification_ok and len(report["criteria"])==(12 if args.contexto else 7) and all(report["criteria"].values()) and overview_ok and "error" not in report else "REPROVADO"
            (folder/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
            print(report["result"],report["criteria"],folder/"report.json")
    return 0 if report["result"]=="APROVADO" else 1

if __name__=="__main__":
    raise SystemExit(main())
