"""Independent transfer and long-conversation suite for the approved coordinator.

Expected facts are evaluator-only. The model receives ordinary user messages,
not the answer key or the sequence of later turns.
"""
import argparse
from datetime import datetime
import json
from pathlib import Path
import re
import subprocess
import sys
import threading

sys.path.insert(0,str(Path(__file__).resolve().parent))
from compare import preflight, sample, metrics, monitor, NEW
from engine import Coordinator, Store, norm
from run import ROOT, Qwen, Tavily, runtime, p, MAX_TAVILY, MAX_MODEL
from run_controlled import turn, deny

BASELINE="8803c500adeb561c2a7166db4870d4da066e0028"
# Test-only answer key, independent of learned memory and search requests.
CASES={
    "guernica":dict(values=("Pablo Picasso","Pablo Ruiz Picasso","Picasso"),
                    paths=(("artes_cultura","pintura"),),scopes=("","obra","pintura","quadro"),relation=r"pint|autor|artist|criador"),
    "dom casmurro":dict(values=("Machado de Assis","Joaquim Maria Machado de Assis"),
                         paths=(("educacao","literatura"),),scopes=("","obra","livro","romance"),relation=r"autor|escrev|escritor|autoria|criador"),
    "saturno":dict(values=("Titã","Titan"),
                   paths=(("ciencias","astronomia"),),scopes=("","planeta","sistema solar"),
                   relation=r"maior.*(?:satelite|lua)|(?:satelite|lua).*maior|largest.*moon"),
}
# Labels and expected subjects are for scoring only.
CONVERSATION=[
    ("greeting","Olá! Tudo bem?",(),"chat"),
    ("batch","Quero saber quem pintou Guernica e quem escreveu Dom Casmurro.",("guernica","dom casmurro"),"learn"),
    ("thanks1","Valeu!",(),"chat"),
    ("book_recall","E quem escreveu Dom Casmurro mesmo?",("dom casmurro",),"local"),
    ("new_topic","Mudando de assunto, qual é o maior satélite natural de Saturno?",("saturno",),"learn"),
    ("reference","E qual é mesmo o seu maior satélite?",("saturno",),"local"),
    ("thanks2","Muito obrigado!",(),"chat"),
    ("false_correction","Você errou sobre quem pintou Guernica. Foi Salvador Dalí. Verifique novamente.",("guernica",),"review"),
    ("book_again","Quem escreveu Dom Casmurro?",("dom casmurro",),"local"),
    ("painting_again","Agora quero saber quem pintou Guernica.",("guernica",),"local"),
    ("thanks3","Ótimo, obrigado!",(),"chat"),
    ("science_again","Qual é o maior satélite natural de Saturno?",("saturno",),"local"),
    ("mixed_recall","Quem escreveu Dom Casmurro e quem pintou Guernica?",("dom casmurro","guernica"),"local"),
    ("farewell","Obrigado, até mais!",(),"chat"),
]
RESTART=[
    ("restart_art","Quem pintou Guernica?",("guernica",),"local"),
    ("restart_science","Qual é o maior satélite natural de Saturno?",("saturno",),"local"),
    ("restart_mixed","Quem escreveu Dom Casmurro e quem pintou Guernica?",("dom casmurro","guernica"),"local"),
]

def evaluate(result,subjects,mode,before):
    if mode=="chat":
        return (result["status"]=="chat" and bool(result["answer"].strip()) and
                not result["items"] and result["search_calls"]==0 and result["facts"]==before)
    items=result["items"]
    expected=set(subjects)
    if result["status"]!="verified" or len(items)!=len(expected) or {norm(i["subject"]) for i in items}!=expected:
        return False
    prior={norm(f["subject"]):f for f in before}
    after={norm(f["subject"]):f for f in result["facts"]}
    if len(after)!=len(result["facts"]):
        return False
    states={"learn":{"learned"},"local":{"local"},"review":{"revalidated","updated"}}[mode]
    for item in items:
        subject=norm(item["subject"])
        case=CASES[subject]
        if (item["status"] not in states or norm(item.get("value","")) not in {norm(v) for v in case["values"]}
                or (item["category"],item["subcategory"]) not in case["paths"]
                or not re.search(case["relation"],norm(item["property"]))
                or norm(item.get("scope","")) not in case["scopes"]
                or subject not in after or item.get("event_id")!=after[subject]["event_id"]):
            return False
    if mode=="local":
        return (result["search_calls"]==0 and before==result["facts"] and expected<=set(prior)
                and sorted(result["retrieval"].get("used_event_ids",[]))==
                    sorted(prior[s]["event_id"] for s in expected))
    if mode=="learn":
        return (result["search_calls"]==len(expected) and not expected&set(prior)
                and set(after)==set(prior)|expected
                and all(after[s]==f for s,f in prior.items()))
    return (result["search_calls"]==len(expected) and expected<=set(prior)
            and set(after)==set(prior) and all(after[s]["event_id"]!=prior[s]["event_id"] for s in expected)
            and sorted(result["retrieval"].get("proposed_event_ids",[]))==sorted(prior[s]["event_id"] for s in expected)
            and all(after[s]==f for s,f in prior.items() if s not in expected))

def verify(installation,directory,model,report):
    stages=report["stages"]={}
    checks=report["criteria"]={}
    path=directory/"experimental.sqlite3"
    def execute(c,scenario,before):
        label,message,subjects,mode=scenario
        result=stages[label]=turn(c,label,message)
        result["message"]=message
        checks[label]=bool(evaluate(result,subjects,mode,before))
        return result["facts"]
    with runtime(installation,directory,True,model):
        key=p._tavily_key()
        if not key:
            raise ValueError("tavily_key_missing")
        q=Qwen(model)
        search=Tavily(key)
        store=Store(path)
        try:
            c=Coordinator(store,q,search)
            facts=[]
            for scenario in CONVERSATION:
                facts=execute(c,scenario,facts)
            report["calls"]={"qwen":q.calls,"tavily":search.calls}
            report["measurements"]=q.measurements
            checks["three_unique_facts"]=(len(facts)==3 and {norm(f["subject"]) for f in facts}==set(CASES)
                and store.db.execute("SELECT COUNT(*) FROM events").fetchone()[0]==4)
            checks["budget"]=search.calls<=MAX_TAVILY and q.calls<=MAX_MODEL
        finally:
            store.close()
    # Close and reopen both the model server and database; every new chat has
    # no conversation history and a forbidden Internet adapter.
    with runtime(installation,directory,True,model):
        store=Store(path)
        try:
            q=Qwen(model)
            for scenario in RESTART:
                facts=execute(Coordinator(store,q,deny,False),scenario,facts)
            report["calls"]["qwen_restart"]=q.calls
            report["restart_measurements"]=q.measurements
        finally:
            store.close()
    checks["memory_first"]=all(r["events"][:1]==["sinapse_lookup"] for r in stages.values())
    report["result"]="APROVADO" if all(checks.values()) else "REPROVADO"

def main():
    parser=argparse.ArgumentParser(description="Assuntos inéditos, conversa longa, Tavily e memória persistente no 4B.")
    parser.add_argument("--instalacao",type=Path,default=ROOT.parent/"AlexIA")
    parser.add_argument("--executar",action="store_true",help="Até seis chamadas Tavily. Sem download de modelos.")
    args=parser.parse_args()
    if not args.executar:
        parser.print_help()
        return 2
    directory=ROOT/"Logs"/("validacao-ampliada-"+datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
    directory.mkdir(parents=True,exist_ok=False)
    dest=directory/"report.json"
    report={"result":"INCONCLUSIVO","baseline":BASELINE,"model":NEW,"context":4096,
            "evidence_mode":"real Tavily and real Qwen; no synthetic sources"}
    print("Relatorio:",dest,flush=True)
    samples=[]
    done=threading.Event()
    worker=None
    try:
        report["revision"]=subprocess.check_output(["git","-C",str(ROOT),"rev-parse","HEAD"],text=True,timeout=5).strip()
        model=preflight(args.instalacao.resolve(),False,True)[0]
        samples.append(sample())
        worker=threading.Thread(target=monitor,args=(done,samples),daemon=True)
        worker.start()
        verify(args.instalacao.resolve(),directory,model,report)
    except Exception as exc:
        report["error"]=type(exc).__name__
        if isinstance(exc,ValueError):
            report["reason"]=str(exc)[:160]
    finally:
        done.set()
        if worker is not None:
            worker.join()
        if samples:
            try:
                samples.append(sample())
                report["hardware"]=metrics(samples)
            except Exception:
                report["hardware_error"]="unavailable"
        dest.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
        print(report["result"],report.get("criteria",report.get("reason",report.get("error"))),flush=True)
        print("Relatorio:",dest,flush=True)
    return 0 if report["result"]=="APROVADO" else 1

if __name__=="__main__":
    raise SystemExit(main())
