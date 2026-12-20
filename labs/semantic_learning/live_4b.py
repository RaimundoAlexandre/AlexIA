"""Opt-in field validation of the approved 4B coordinator with real Tavily."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import subprocess
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
from compare import preflight, sample, metrics, NEW
from engine import Coordinator, Store, norm
from run import ROOT, Qwen, Tavily, runtime, p, MAX_TAVILY
from run_controlled import turn, found, deny

PAGE="https://docs.python.org/3/license.html"

def verify_cycle(installation,directory,model,report):
    stages=report["stages"]={}
    checks=report["criteria"]={}
    samples=[sample()]
    path=directory/"experimental.sqlite3"
    with runtime(installation,directory,True,model):
        key=p._tavily_key()
        if not key:
            raise ValueError("tavily_key_missing")
        q=Qwen(model)
        search=Tavily(key)
        store=Store(path)
        try:
            c=Coordinator(store,q,search)
            def ask(label,message):
                r=stages[label]=turn(c,label,message)
                samples.append(sample())
                return r
            greeting=ask("greeting","Bom dia! Pode me ajudar?")
            initial=ask("open_search","Quem criou a linguagem Python?")
            correction=ask("official_correction","Acho que você errou sobre quem criou Python. Confira a fonte oficial: "+PAGE)
            follow=ask("context","E quem foi mesmo seu criador?")
            thanks=ask("thanks","Muito obrigado!")
            other=ask("topic_change","Mudando de assunto, qual é a capital da Austrália?")
            dispute=ask("false_correction","Você errou sobre a capital da Austrália, é Sydney. Verifique de novo.")
            report["calls"]={"qwen":q.calls,"tavily":search.calls}
            report["measurements"]=q.measurements
            py={"Python":"Guido van Rossum"}
            au={"Austrália":"Camberra"}
            # Both accepted Portuguese spelling and English spelling are valid.
            def australia(stage,states):
                return found(stage,au,states) or found(stage,{"Austrália":"Canberra"},states)
            def event(stage):
                return stage["items"][0].get("event_id") if len(stage["items"])==1 else None
            checks.update(
                conversation=all(r["status"]=="chat" and not r["search_calls"] and not r["items"] and r["answer"] for r in (greeting,thanks)),
                open_search=found(initial,py,{"learned"}) and initial["search_calls"]==1,
                official_source=found(correction,py,{"learned","updated","revalidated"}) and correction["search_calls"]==1
                    and any(s["url"]==PAGE and s["official"] for i in correction["items"] for s in i.get("sources",[])),
                context=found(follow,py,{"local"}) and follow["search_calls"]==0
                    and event(correction) is not None and follow["retrieval"].get("used_event_ids")==[event(correction)],
                topic_change=australia(other,{"learned"}) and other["search_calls"]==1,
                false_correction=australia(other,{"learned"}) and australia(dispute,{"revalidated","updated"})
                    and dispute["search_calls"]==1 and event(other)!=event(dispute),
                classification=all((i["category"],i["subcategory"]) in expected
                    for stage,expected in (
                        (initial,{("tecnologia","programacao"),("tecnologia","software")}),
                        (correction,{("tecnologia","programacao"),("tecnologia","software")}),
                        (other,{("geografia","paises")}))
                    for i in stage["items"]) and all(stage["status"]=="verified" for stage in (initial,correction,other))
                    and {tuple(r) for r in store.db.execute("SELECT category,subcategory FROM facts")} in (
                        {("tecnologia","programacao"),("geografia","paises")},
                        {("tecnologia","software"),("geografia","paises")}),
                identities=sorted(norm(r[0]) for r in store.db.execute("SELECT subject FROM facts"))==["australia","python"],
                budget=search.calls<=MAX_TAVILY,
            )
            latest={norm(r[0]):r[1] for r in store.db.execute("SELECT subject,event_id FROM facts")}
        finally:
            store.close()
    # New model process, SQLite reopened, no history and no network adapter.
    with runtime(installation,directory,True,model):
        store=Store(path)
        try:
            q=Qwen(model)
            for label,message in (("new_chat_python","Quem criou Python?"),
                                  ("new_chat_australia","Qual é a capital da Austrália?")):
                c=Coordinator(store,q,deny,False)
                stages[label]=turn(c,label,message)
                samples.append(sample())
            report["calls"]["qwen_restart"]=q.calls
            report["restart_measurements"]=q.measurements
        finally:
            store.close()
    for label,entity,ok in (
        ("new_chat_python","python",found(stages["new_chat_python"],py,{"local"})),
        ("new_chat_australia","australia",australia(stages["new_chat_australia"],{"local"})),
    ):
        r=stages[label]
        checks[label]=bool(ok and r["search_calls"]==0 and entity in latest
                           and r["retrieval"].get("used_event_ids")==[latest[entity]])
    checks["memory_first"]=all(r["events"][:1]==["sinapse_lookup"] for r in stages.values())
    samples.append(sample())
    report["hardware_snapshots"]=metrics(samples)
    report["result"]="APROVADO" if all(checks.values()) else "REPROVADO"

def main():
    parser=argparse.ArgumentParser(description="Teste real Qwen3.5-4B e Tavily em conversas separadas.")
    parser.add_argument("--instalacao",type=Path,default=ROOT.parent/"AlexIA")
    parser.add_argument("--executar",action="store_true",help="Autoriza até seis chamadas Tavily; não baixa modelos.")
    args=parser.parse_args()
    if not args.executar:
        parser.print_help()
        return 2
    directory=ROOT/"Logs"/("validacao-real-"+datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
    directory.mkdir(parents=True,exist_ok=False)
    dest=directory/"report.json"
    report={"result":"INCONCLUSIVO","model":NEW,"evidence_mode":"real Tavily and real Qwen; no synthetic sources",
            "context":4096}
    print("Relatorio:",dest,flush=True)
    try:
        report["revision"]=subprocess.check_output(["git","-C",str(ROOT),"rev-parse","HEAD"],text=True,timeout=5).strip()
        model=preflight(args.instalacao.resolve(),False,True)[0]
        verify_cycle(args.instalacao.resolve(),directory,model,report)
    except Exception as exc:
        report["error"]=type(exc).__name__
        # No raw HTTP exception text (may include secrets or personal data).
        if isinstance(exc,ValueError):
            report["reason"]=str(exc)[:160]
    finally:
        dest.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
        print(report["result"],report.get("criteria",report.get("reason",report.get("error"))),flush=True)
        print("Relatorio:",dest,flush=True)
    return 0 if report["result"]=="APROVADO" else 1

if __name__=="__main__":
    raise SystemExit(main())
