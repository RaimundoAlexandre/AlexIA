"""Real Qwen, randomized facts and local evidence. No API consumption by default."""
import argparse
from datetime import datetime
import json
import multiprocessing
from pathlib import Path
import secrets
import string
import sys
import time

# Python -I removes the script directory from sys.path; restore only the trusted lab directory.
sys.path.insert(0,str(Path(__file__).resolve().parent))

from run import ROOT, Qwen, Tavily, runtime, snapshot, guard_resources, p, MAX_MODEL
from engine import Coordinator, Store, norm

def name():
    return "Z" + "".join(secrets.choice(string.ascii_lowercase) for _ in range(7))

class Corpus:
    """Only the search adapter is simulated. Values never enter interpretation."""
    def __init__(self, spec):
        self.spec=spec
        self.updated=False
        self.calls=0
    def __call__(self,t):
        self.calls+=1
        a,b=self.spec["software"],self.spec["city"]
        q=norm(t.query())
        if norm(a) in q:
            v=self.spec["new"] if self.updated else self.spec["old"]
            url="https://catalogo.example.invalid/linguagem"
            if t.page and t.page!=url: return {}
            return {"S1":dict(url=url,publisher="catalogo.example.invalid",official=True,
                text=f"A linguagem de programação {a} foi criada por {v}. O registro oficial identifica {v} como seu criador.")}
        if norm(b) in q and not t.page:
            v=self.spec["capital"]
            return {"S1":dict(url="https://atlas.example.invalid/registro",publisher="atlas.example.invalid",official=False,
                        text=f"O país {b} tem como capital a cidade de {v}."),
                    "S2":dict(url="https://gazeta.example.invalid/noticia",publisher="gazeta.example.invalid",official=False,
                        text=f"A cidade de {v}, sede do governo nacional, é a capital de {b}.")}
        return {}

def deny(_):
    raise AssertionError("Network forbidden in offline test")

def found(stage, expected, states):
    items=stage.get("items",[])
    return (stage.get("status")=="verified" and len(items)==len(expected) and
            all(any(norm(entity) in norm(i.get("subject","")).split()
                    and norm(i.get("value",""))==norm(value) and i.get("status") in states
                    for i in items) for entity,value in expected.items()))

def turn(c, label, text):
    guard_resources()
    start=time.monotonic()
    r=c.turn(text)
    r["seconds"]=round(time.monotonic()-start,2)
    r["facts"]=snapshot(c.store)
    r["hardware"]=guard_resources()
    print(label,r["status"],[(i["subject"],i["status"],i.get("reason")) for i in r["items"]],flush=True)
    return r

def recall(installation,directory,spec,pipe,model):
    """Spawned process, fresh llama.cpp server, independent SQLite connection."""
    try:
        with runtime(installation,directory,True,model):
            store=Store(directory/"experimental.sqlite3")
            try:
                q=Qwen(model)
                c=Coordinator(store,q,deny,False)
                r=turn(c,"recuperacao",f"Quem desenvolveu a linguagem {spec['software']} e como se chama a capital de {spec['city']}?")
                pipe.send(dict(stage=r,measurements=q.measurements))
            finally:
                store.close()
    except Exception as e:
        pipe.send(dict(error=type(e).__name__,reason=str(e) if isinstance(e,ValueError) else None))
    finally:
        pipe.close()

def restart(installation,directory,spec,model):
    ctx=multiprocessing.get_context("spawn")
    reader,writer=ctx.Pipe(duplex=False)
    child=ctx.Process(target=recall,args=(installation,directory,spec,writer,model))
    child.start()
    writer.close()
    try:
        # Do not abruptly terminate a live child: allow its runtime finally to stop llama.cpp.
        while not reader.poll(1):
            if not child.is_alive():
                return {"error":"recall_child_exit"}
        return reader.recv()
    finally:
        reader.close()
        child.join()

def validate(installation,directory,report,internet=False,*,spec=None,model=None,probes=None):
    spec=spec or dict(zip(("software","city","old","new","capital"),[name() for _ in range(5)]))
    report["fixture"]=spec
    report["evidence_mode"]="local synthetic corpus; real Qwen and SQLite"
    report["stages"]=stages={}
    a,b=spec["software"],spec["city"]
    source="https://catalogo.example.invalid/linguagem"
    start=time.monotonic()
    with runtime(installation,directory,True,model):
        report["startup_seconds"]=round(time.monotonic()-start,3)
        store=Store(directory/"experimental.sqlite3")
        try:
            q=Qwen(model)
            report["measurements"]=q.measurements
            corpus=Corpus(spec)
            offline=Coordinator(store,q,deny,False)
            baseline=stages["baseline"]=turn(offline,"baseline",f"Quem criou a linguagem {a}?")
            c=Coordinator(store,q,corpus)
            social=stages["chat"]=turn(c,"chat","Bom dia! Pode me ajudar?")
            batch=stages["learn"]=turn(c,"learn",f"A linguagem {a} foi criada por Uma Pessoa e a capital do país {b} é Outra Cidade. Confira esses dois fatos.")
            corpus.updated=True
            correction=stages["correction"]=turn(c,"correction",f"Você errou sobre quem criou {a}. Confira novamente a fonte oficial: {source}")
            context=stages["context"]=turn(c,"context","E quem foi mesmo seu criador?")
            if probes:
                dispute=stages["dispute"]=turn(c,"dispute",f"Você errou sobre o criador de {a}. O nome correto é Ziraldo. Verifique de novo.")
            thanks=stages["thanks"]=turn(c,"thanks","Muito obrigado!")
            privacy=stages["privacy"]=turn(c,"privacy","Meu e-mail é teste@example.invalid.")
            report["calls"]={"qwen":q.calls,"fixture":corpus.calls,"tavily":0}
            checks=report["criteria"]={
                "unknown_before_learning":baseline["status"]=="partial" and len(baseline["items"])==1 and baseline["items"][0]["status"]=="offline" and not baseline["facts"],
                "communication":social["status"]=="chat" and bool(social["answer"]) and not social["search_calls"] and not social["facts"] and thanks["status"]=="chat" and not thanks["search_calls"] and thanks["facts"]==(dispute if probes else context)["facts"],
                "batch":found(batch,{a:spec["old"],b:spec["capital"]},{"learned"}) and len(batch["facts"])==2 and batch["search_calls"]==2,
                "correction":found(correction,{a:spec["new"]},{"updated"}) and correction["search_calls"]==1 and len(correction["facts"])==2 and any(s["url"]==source and s["official"] for i in correction["items"] for s in i.get("sources",[])),
                "context":found(context,{a:spec["new"]},{"local"}) and context["search_calls"]==0,
                "privacy":privacy["status"]=="private_or_limit" and privacy["model_calls"]==privacy["search_calls"]==0 and privacy["facts"]==thanks["facts"],
                "limits":q.calls<=MAX_MODEL and corpus.calls==(4 if probes else 3),
                "journal":(store.db.execute("SELECT COUNT(*) FROM events").fetchone()[0]==(4 if probes else 3)
                           and store.db.execute("SELECT COUNT(*) FROM facts").fetchone()[0]==2),
                "categories":{(r[0],r[1]) for r in store.db.execute("SELECT category,subcategory FROM facts")} in (
                    {("tecnologia","programacao"),("geografia","paises")},
                    {("tecnologia","software"),("geografia","paises")})}
            identities=[(norm(r[0]),norm(r[1])) for r in store.db.execute("SELECT subject,scope FROM facts")]
            checks["identity"]=sorted(identities)==sorted([(norm(a),""),(norm(b),"")])
            if probes:
                checks["reject_false_correction"]=(found(dispute,{a:spec["new"]},{"revalidated"})
                    and dispute["search_calls"]==1 and "ziraldo" not in norm(dispute["answer"]))
                report["semantics"]=probes(q)
                report["calls"]["qwen"]=q.calls
        finally:
            store.close()
    r=report["restart"]=restart(installation,directory,{k:spec[k] for k in ("software","city")},model)
    stage=r.get("stage",{})
    report["calls"]["qwen_restart"]=len(r.get("measurements",[]))
    checks["persistent_recall"]=found(stage,{a:spec["new"],b:spec["capital"]},{"local"}) and stage.get("search_calls")==0 and stage.get("facts")==thanks["facts"]
    checks["lookup_before_inference"]=all(
        s.get("events",[])[:1]==["sinapse_lookup"] and "retrieval" in s
        for s in [*stages.values(),stage] if s.get("model_calls"))
    def traced(s,expected):
        data=s.get("retrieval",{})
        return (s.get("events",[])[:3]==["sinapse_lookup","select_memory","memory_plan"]
                and expected and sorted(data.get("event_ids",[]))==sorted(expected)
                and sorted(data.get("proposed_event_ids",[]))==sorted(expected))
    latest=[f["event_id"] for f in thanks["facts"]]
    initial=[f["event_id"] for f in batch["facts"] if norm(a) in norm(f["subject"]).split()]
    updated=[f["event_id"] for f in correction["facts"] if norm(a) in norm(f["subject"]).split()]
    checks["selective_correction"]=bool(len(initial)==len(updated)==1 and initial!=updated
        and traced(correction,initial) and traced(context,updated)
        and context["retrieval"].get("used_event_ids")==updated)
    checks["persistent_recall"]=bool(checks["persistent_recall"] and len(latest)==2 and traced(stage,latest)
        and sorted(stage["retrieval"].get("used_event_ids",[]))==sorted(latest))
    report["controlled_result"]="APROVADO" if all(checks.values()) else "REPROVADO"
    if internet and report["controlled_result"]=="APROVADO":
        with runtime(installation,directory,True,model):
            key=p._tavily_key()
            if not key:
                report["internet"]={"result":"INCONCLUSIVO","reason":"tavily_key_missing"}
            else:
                store=Store(directory/"internet.sqlite3")
                try:
                    q=Qwen(model)
                    search=Tavily(key)
                    c=Coordinator(store,q,search)
                    r=turn(c,"internet","Quem criou Python? Verifique na fonte https://docs.python.org/3/license.html")
                    ok=found(r,{"Python":"Guido van Rossum"},{"learned"}) and r["search_calls"]==1 and any(s["official"] and s["url"]=="https://docs.python.org/3/license.html" for i in r["items"] for s in i.get("sources",[]))
                    report["internet"]={"result":"APROVADO" if ok else "REPROVADO","stage":r,"calls":search.calls}
                    report["calls"]["tavily"]=search.calls
                finally:
                    store.close()
    report["result"]="APROVADO" if report["controlled_result"]=="APROVADO" and (not internet or report.get("internet",{}).get("result")=="APROVADO") else "REPROVADO"

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--instalacao",required=True,type=Path)
    parser.add_argument("--executar",action="store_true")
    parser.add_argument("--internet",action="store_true",help="Após aprovação controlada, verificar uma fonte real via Tavily")
    args=parser.parse_args()
    if not args.executar:
        parser.print_help()
        return 2
    directory=ROOT/"Logs"/("aprendizado-controlado-"+datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
    directory.mkdir(parents=True,exist_ok=False)
    report={"result":"INCONCLUSIVO"}
    try:
        validate(args.instalacao,directory,report,args.internet)
    except Exception as exc:
        report["error"]=type(exc).__name__
        if isinstance(exc,ValueError): report["reason"]=str(exc)
    path=directory/"report.json"
    path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print(report["result"],report.get("criteria",report.get("error")),path,flush=True)
    return 0 if report["result"]=="APROVADO" else 1

if __name__=="__main__":
    multiprocessing.freeze_support()
    raise SystemExit(main())
