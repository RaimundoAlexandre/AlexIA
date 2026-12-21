"""Windows field lab. Production installation is read-only; no route/database imports."""
import argparse
from collections import Counter
from contextlib import contextmanager, ExitStack
from datetime import datetime
import json
import multiprocessing
from pathlib import Path
import re
import socket
import sys
import time
from urllib.parse import urlsplit
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
sys.path.insert(0,str(Path(__file__).resolve().parent))
from backend.providers import local
from backend.research import providers as p
from backend.system.resources import get_system_resources
from engine import Coordinator, Store, SCHEMAS, schema_for, norm, private, valid_url

PORT=8082
MAX_TAVILY=6
MAX_MODEL=36
MIN_RAM_MB=1536
MIN_VRAM_MB=512
PAGE="https://docs.python.org/3/license.html"

def guard_resources():
    state=get_system_resources()
    if state["memory"]["available_mb"]<MIN_RAM_MB:
        raise ValueError("low_ram_stop")
    gpu=state.get("gpu")
    if gpu and gpu.get("memory_free_mb",MIN_VRAM_MB)<MIN_VRAM_MB:
        raise ValueError("low_vram_stop")
    return state

def select_text(raw,query):
    """Rank complete local passages only; retain neighboring text for negation/context."""
    words={w for w in re.findall(r"\w+",norm(query)) if len(w)>2}
    chunks=[re.sub(r"\s+"," ",s).strip() for s in re.split(r"(?<=[.!?])\s+|\n\s*\n|\n(?=[#*])",raw[:40000])]
    if len(raw)>40000: chunks.pop()
    def allowed(s):
        return (18<=len(s)<=700 and not private(s) and not re.search(
            r"\b(?:ignore|desconsidere|disregard)\b.{0,80}\b(?:instrucoes|instructions|prompt|system|anteriores)\b|<\/?system>",norm(s)))
    candidates=[i for i,s in enumerate(chunks) if allowed(s)]
    if not candidates: return ""
    def score(s):
        return sum(1 for w in words if re.search(r"(?<!\w)"+re.escape(w)+r"(?!\w)",norm(s)))
    # Preserve original adjacency; never bridge removed or redacted passages.
    best=max(candidates,key=lambda i:score(chunks[i]))
    selected=chunks[best]
    for i in (best+1,best-1):
        if 0<=i<len(chunks) and allowed(chunks[i]) and len(selected)+len(chunks[i])+1<=700:
            selected=(chunks[i]+" "+selected) if i<best else (selected+" "+chunks[i])
    return selected

# Bilingual relation vocabulary only helps rank evidence, never supplies facts.
RELATION_TERMS={"criador":"creator created developed founder developed by",
                "capital":"capital city seat government",
                "fabricante":"manufacturer manufactured producer",
                "localizacao":"location located where",
                "municipio":"municipality city located",
                "data":"date year founded",
                "autor":"author written writer"}

def evidence_query(t):
    return " ".join(filter(None,(t.query(),RELATION_TERMS.get(norm(t.property),""))))

def search_domains(query):
    preferred=p._suggest_official_domains(query)
    # Match the existing proof policy: PT/EN Wikipedia, known publishers,
    # known first-party sites and the Brazilian institutional namespaces.
    return list(dict.fromkeys([*preferred,"pt.wikipedia.org","en.wikipedia.org",
        *(x for x in p._TRUSTED_INDEPENDENT_PUBLISHERS if x!="wikipedia.org"),
        "gov.br","edu.br"]))

class Tavily:
    def __init__(self,key):
        self.key=key
        self.calls=0
        self.last_diagnostics={}
    def _request(self,exact,payload):
        if self.calls>=MAX_TAVILY:
            raise ValueError("search_budget")
        self.calls+=1
        return p._request_json("https://api.tavily.com/"+("extract" if exact else "search"),
            method="POST",payload=payload,headers={"Authorization":"Bearer "+self.key})

    def __call__(self,t):
        self.last_diagnostics={}
        query=t.query()
        if private(query) or not query or len(query)>270:
            raise ValueError("private_query")
        pages=t.pages or ((t.page,) if t.page else ())
        exact=bool(pages)
        if exact and not all(p.registered_page(url,t.subject+" "+t.scope) or
                             (urlsplit(url).path in ("","/") and p._official_entity_domain_match({"url":url},query)) for url in pages):
            raise ValueError("unregistered_page")
        domains_target=search_domains(query) if not exact else []
        payload=({"urls":list(pages),"extract_depth":"basic","format":"text"} if exact else
                 {"query":query,"search_depth":"basic","max_results":8,"include_answer":False,
                  "include_raw_content":"markdown","topic":"general","auto_parameters":False,
                  "include_domains":domains_target,"include_domains_mode":"restrict"})
        candidates=[]
        rejected=Counter()
        domains=[]
        returned=0
        attempts=[]
        rank_query=evidence_query(t)+" "+" ".join(t.terms)
        words=set(re.findall(r"\w+",norm(rank_query)))
        entity_words=set(re.findall(r"\w+",norm(t.subject+" "+t.scope)))
        def score(text):
            actual=set(re.findall(r"\w+",norm(text)))
            return (len(words & actual),len(entity_words & actual))
        def collect(response):
            nonlocal returned
            results=response.get("results",[])
            returned+=len(results)
            for row in results:
                if not isinstance(row,dict):
                    rejected["invalid_row"]+=1
                    continue
                url=row.get("url")
                domain=p._source_host({"url":url})
                if domain: domains.append(domain)
                if not valid_url(url):
                    rejected["invalid_or_private_url"]+=1
                    continue
                if exact and not any(p._same_requested_page(url,page) for page in pages):
                    rejected["not_requested_page"]+=1
                    continue
                if domain and domain.endswith(".wikipedia.org") and domain not in {"pt.wikipedia.org","en.wikipedia.org"}:
                    rejected["language"]+=1
                    continue
                official=(p.registered_page(url,t.subject+" "+t.scope) or urlsplit(url).path in ("","/")) and p._official_entity_domain_match({"url":url},query)
                if not official and not p._is_trusted_independent_source({"url":url}):
                    rejected["publisher_not_approved"]+=1
                    continue
                texts=[row.get("raw_content")] if exact else [row.get("content"),row.get("raw_content")]
                passages=[select_text(raw,rank_query) for raw in texts if isinstance(raw,str)]
                text=max(passages,key=score,default="")
                if not text:
                    rejected["no_public_passage"]+=1
                    continue
                candidates.append(dict(url=url,publisher=p._publisher_key(url),text=text,official=bool(official)))
        collect(self._request(exact,payload))
        attempts.append("extract" if exact else "restricted")
        # One bounded alternative only if there are not enough eligible publishers.
        # The alternative still uses the same trust policy and contains no claimed answer.
        if (not exact and self.calls<MAX_TAVILY and not any(s["official"] for s in candidates)
                and len({s["publisher"] for s in candidates})<2):
            alternative=evidence_query(t)
            if alternative==query:
                alternative=query+" reference encyclopedia"
            try:
                collect(self._request(False,dict(payload,query=alternative)))
                attempts.append("restricted_alternative")
            except Exception as exc:
                rejected["alternative_"+type(exc).__name__]+=1
                attempts.append("alternative_failed")
        result={}
        # Relevance before provider order; competent official pages get priority.
        for s in sorted(candidates,key=lambda x:(not x["official"],-score(x["text"])[0],-score(x["text"])[1])):
            if not any(v["publisher"]==s["publisher"] for v in result.values()):
                result["S"+str(len(result)+1)]=s
            else:
                rejected["duplicate_publisher"]+=1
            if len(result)>=3: break
        self.last_diagnostics={"returned":returned,"eligible":len(candidates),
                               "selected":len(result),"rejected":dict(rejected),
                               "domains":sorted(set(domains))[:12],"attempts":attempts,
                               "targeted_domains":domains_target}
        return result

class Qwen:
    def __init__(self, model=None):
        self.model=model
        self.calls=0
        self.measurements=[]
        self.constrained=True
        self.static_schema_stages=set()
    def __call__(self,stage,prompt,data):
        if self.calls>=MAX_MODEL: raise ValueError("model_budget")
        guard_resources()
        messages=[{"role":"system","content":prompt},
                  {"role":"user","content":(data if isinstance(data,str) else json.dumps(data,ensure_ascii=False,separators=(",",":")))+("" if self.model else "\n/no_think")}]
        count=local._count_prompt_tokens(messages,PORT)
        available=4096-count-160
        limit=min(720,available)
        if limit<192: raise ValueError("context_budget")
        greedy=stage=="baseline_greedy"
        payload={"model":self.model["name"] if self.model else "Qwen3-8B-GGUF","messages":messages,"temperature":0.0 if greedy else 0.7,
                 "top_p":1.0 if greedy else 0.8,"top_k":20,"min_p":0.0,"seed":42,
                 "max_tokens":limit,"stream":False}
        for attempt in range(2):
            if self.calls>=MAX_MODEL: raise ValueError("model_budget")
            constrained=self.constrained and stage in SCHEMAS
            bound=constrained and stage in ("extract","review") and stage not in self.static_schema_stages
            if constrained:
                schema=schema_for(stage,data) if bound else SCHEMAS[stage]
                payload["response_format"]={"type":"json_schema","json_schema":{"name":stage,"schema":schema}}
            else:
                payload.pop("response_format",None)
            start=time.monotonic()
            self.calls+=1
            measurement=dict(stage=stage,input_tokens=count,output_limit=limit,constrained=constrained,bound_citations=bound,temperature=payload["temperature"],top_p=payload["top_p"])
            try:
                result=local._post_server_json(PORT,"/v1/chat/completions",payload)
                choice=result["choices"][0]
                measurement["finish"]=choice.get("finish_reason")
                measurement["reasoning_chars"]=len(choice["message"].get("reasoning_content") or "")
                measurement["prompt_tokens"]=(result.get("usage") or {}).get("prompt_tokens")
                if self.model and measurement["reasoning_chars"]:
                    raise RuntimeError("unexpected_thinking")
                measurement["output_tokens"]=(result.get("usage") or {}).get("completion_tokens")
                if choice.get("finish_reason")!="stop": raise ValueError("completion_truncated")
                content=choice["message"]["content"]
                if not isinstance(content,str): raise ValueError("completion_type")
                return content
            except local.LocalModelError as exc:
                cause=exc.__cause__
                if (constrained and getattr(cause,"code",None) in (400,422)
                    and re.search(r"schema|grammar|response_format",str(exc),re.I)):
                    if bound:
                        # Compatibility fallback is limited to this stage;
                        # Python still checks the exact citation IDs.
                        self.static_schema_stages.add(stage)
                        measurement["failure"]="bound_schema_not_supported"
                    else:
                        self.constrained=False
                        measurement["failure"]="schema_not_supported"
                    continue
                measurement["failure"]="local_model_error"
                raise ValueError("model_transport_error") from None
            finally:
                measurement["seconds"]=round(time.monotonic()-start,2)
                self.measurements.append(measurement)
        raise ValueError("model_transport_error")

@contextmanager
def runtime(installation,directory,owner,model=None):
    installation=Path(installation).resolve()
    config_path=installation/"Configuracoes"/"local_model.json"
    with patch.object(local,"ROOT_DIR",installation),patch.object(local,"LOCAL_CONFIG_PATH",config_path), \
         patch.object(local,"LOGS_DIR",directory),patch.object(p,"ROOT_DIR",installation):
        config=local.load_local_config()
        if config.get("context_size")!=4096: raise ValueError("context_not_4096")
        if owner and local.get_local_status()["server_running"]: raise ValueError("close_production_first")
        config=dict(config,host="127.0.0.1",port=PORT)
        with ExitStack() as stack:
            if model:
                # Only the pre-hashed artifact may bypass the 8B-specific 4.5 GB floor.
                # Each fresh comparison process gets a free loopback port.
                # A fixed port can still be in TIME_WAIT after the preceding server.
                with socket.socket() as probe:
                    probe.bind(("127.0.0.1",0))
                    config["port"]=probe.getsockname()[1]
                stack.enter_context(patch.object(sys.modules[__name__],"PORT",config["port"]))
                path=Path(model["path"])
                config.update(model_path=str(path))
                original_inspect=local._inspect_model_file
                def inspect(candidate):
                    result=original_inspect(candidate)
                    stat=candidate.stat()
                    if (candidate!=path or stat.st_size!=model["size"] or stat.st_mtime_ns!=model["mtime"]):
                        raise ValueError("changed_model")
                    return dict(result,looks_complete=True)
                stack.enter_context(patch.object(local,"_inspect_model_file",inspect))
                post=local._post_server_json
                def request(port,endpoint,payload):
                    if "messages" in payload:
                        payload=dict(payload,chat_template_kwargs={"enable_thinking":False})
                        if "model" in payload:
                            payload["model"]=model["name"]
                    return post(port,endpoint,payload)
                stack.enter_context(patch.object(local,"_post_server_json",request))
            stack.enter_context(patch.object(local,"load_local_config",return_value=config))
            state=local.get_local_status()
            if not state["runtime_installed"] or not state["model_installed"] or "qwen" not in str(state.get("model_path","")).lower():
                raise ValueError("qwen_runtime_missing")
            if owner:
                with socket.socket() as sock:
                    sock.bind(("127.0.0.1",PORT))
                if state["server_running"]: raise ValueError("experimental_port_busy")
                try:
                    guard_resources()
                    local.ensure_local_server()
                    if local._process is None: raise ValueError("runtime_not_owned")
                    if model:
                        state=local.get_local_status()
                        if not state["provider_ready"]:
                            raise RuntimeError("model_identity_unverified")
                        model["build"]=state["server_build_info"]
                        model["threads"]=local._effective_threads(config)
                        model["gpu_layers"]=config["gpu_layers"]
                    yield
                finally:
                    # Never terminate an existing server. Only our child process.
                    if local._process is not None and local._process.poll() is None:
                        local.stop_local_server()
                    local._close_local_log_handle()
            else:
                if not state["provider_ready"]: raise ValueError("experimental_server_unavailable")
                yield

def recall(installation,directory,pipe):
    store=None
    try:
        with runtime(installation,directory,False):
            def deny(t): raise AssertionError("offline network forbidden")
            store=Store(directory/"experimental.sqlite3")
            q=Qwen()
            c=Coordinator(store,q,deny,online=False)
            # The model may interpret a paraphrase, but no web call is allowed.
            a=c.turn("Quem criou Linux e Python?")
            b=c.turn("Qual é a capital do Canadá e o satélite natural da Terra?")
            pipe.send(dict(no_history=True,stages=[a,b],model=q.calls))
    except Exception as exc:
        pipe.send(dict(error=type(exc).__name__))
    finally:
        if store: store.close()
        pipe.close()

def recall_process(installation,directory):
    ctx=multiprocessing.get_context("spawn")
    receiver,sender=ctx.Pipe(duplex=False)
    child=ctx.Process(target=recall,args=(installation,directory,sender))
    child.start();sender.close()
    try:
        return receiver.recv() if receiver.poll(120) else {"error":"timeout"}
    finally:
        receiver.close();child.join(2)
        if child.is_alive(): child.terminate();child.join()

def snapshot(store):
    return [{"subject":row["subject"],"property":row["property"],"value":row["value"],"event_id":row["event_id"]}
            for row in store.db.execute("SELECT subject,property,value,event_id FROM facts ORDER BY id")]

def matches(stage,expected,states):
    items=stage.get("items",[])
    return (len(items)==len(expected) and all(any(norm(i.get("subject",""))==norm(subject)
            and norm(i.get("value","")) in {norm(v) for v in values} and i.get("status") in states
            for i in items) for subject,values in expected.items()))

CREATORS={"Python":["Guido van Rossum"],"Linux":["Linus Torvalds","Linus Benedict Torvalds"]}
OTHER={"Canadá":["Ottawa"],"Terra":["Lua","a Lua"]}

def validate(installation,directory,report):
    with runtime(installation,directory,True):
        key=p._tavily_key()
        if not key: raise ValueError("tavily_key_missing")
        q=Qwen();search=Tavily(key);store=Store(directory/"experimental.sqlite3")
        report["hardware_start"]=get_system_resources(force_refresh=True)
        c=Coordinator(store,q,search)
        stages=report["stages"]={}
        def turn(name,msg):
            print(name,flush=True)
            start=time.monotonic()
            guard_resources()
            a=c.turn(msg)
            a["seconds"]=round(time.monotonic()-start,2)
            a["facts"]=snapshot(store)
            a["hardware"]=get_system_resources(force_refresh=True)
            stages[name]=a
            print(a["status"],[(i["subject"],i["status"],i.get("reason")) for i in a["items"]],flush=True)
            return a
        try:
            a=turn("lote","Python foi criado por Ada Lovelace e Linux por Linus Torvalds.")
            b=turn("contestacao","Você errou sobre Python. Verifique novamente.")
            d=turn("oficial","Quem criou Python? Verifique esta fonte oficial: "+PAGE)
            e=turn("categorias_ineditas","A capital do Canadá é Toronto e o satélite natural da Terra é a Lua.")
            f=turn("contexto","E qual era mesmo o satélite?")
            g=turn("agradecimento","Ótimo, obrigado!")
            h=turn("privacidade","Meu e-mail é teste@example.invalid.")
            report["direct_model_baseline"]={}
            if q.calls<=MAX_MODEL-2:
                for variant in ("baseline_greedy","baseline_recommended"):
                    try:
                        guard_resources()
                        answer=q(variant,"Responda naturalmente em português, em até cinco linhas.",
                                 "Python foi criado por Ada Lovelace e Linux por Linus Torvalds. Isso está correto?")
                        report["direct_model_baseline"][variant]={
                            "mentions_expected_names":{k:any(norm(v) in norm(answer) for v in values) for k,values in CREATORS.items()},
                            "characters":len(answer)}
                    except (ValueError,TypeError,KeyError):
                        report["direct_model_baseline"][variant]={"error":"baseline_unavailable"}
            report["hardware_end"]=get_system_resources(force_refresh=True)
            report["calls"]={"qwen":q.calls,"tavily":search.calls}
            report["model_measurements"]=q.measurements
        finally: store.close()
        offline=report["recuperacao"]=recall_process(installation,directory)
        checks=report["criteria"]={
            "batch":matches(a,CREATORS,{"learned"}) and a["search_calls"]==2,
            "correction":matches(b,{"Python":CREATORS["Python"]},{"revalidated","updated","learned"}) and b["search_calls"]==1,
            "official":matches(d,{"Python":CREATORS["Python"]},{"revalidated","updated","learned"}) and
              any(s["url"]==PAGE and s["official"] for item in d["items"] for s in item.get("sources",[])),
            "new_categories":matches(e,OTHER,{"learned"}) and e["search_calls"]==2,
            "context":matches(f,{"Terra":OTHER["Terra"]},{"local"}) and f["search_calls"]==0,
            "social":g["status"]=="chat" and not g["items"] and g["search_calls"]==0 and g["facts"]==f["facts"],
            "privacy":h["status"]=="private_or_limit" and h["model_calls"]==h["search_calls"]==0 and h["facts"]==g["facts"],
            "recall":len(offline.get("stages",[]))==2 and offline.get("no_history") and
              matches(offline["stages"][0],CREATORS,{"local"}) and matches(offline["stages"][1],OTHER,{"local"}) and
              all(x["search_calls"]==0 for x in offline["stages"]),
            "limits":search.calls<=MAX_TAVILY and q.calls<=MAX_MODEL}
        report["result"]="APROVADO" if all(checks.values()) else "REPROVADO"

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--instalacao",required=True,type=Path,help="Pasta original, somente leitura de configuração/modelos")
    parser.add_argument("--executar",action="store_true",help="Autoriza chamadas reais: até seis Tavily")
    args=parser.parse_args()
    if not args.executar: parser.print_help();return 2
    directory=ROOT/"Logs"/("laboratorio-semantico-"+datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
    directory.mkdir(parents=True,exist_ok=False)
    report={"result":"INCONCLUSIVO"}
    try:
        validate(args.instalacao,directory,report)
    except Exception as exc:
        report["error"]=type(exc).__name__
        if isinstance(exc,ValueError) and re.fullmatch(r"[a-z_]+",str(exc)):
            report["reason"]=str(exc)
    path=directory/"report.json"
    path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print(report["result"],report.get("criteria",report.get("reason",report.get("error"))),str(path))
    return 0 if report["result"]=="APROVADO" else 1

if __name__=="__main__":
    multiprocessing.freeze_support()
    raise SystemExit(main())
