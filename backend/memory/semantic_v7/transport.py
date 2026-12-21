"""Bounded production transport ported from the validated v7 lab."""
from collections import Counter
import json
import re
import time
from urllib.parse import urlsplit
from backend.providers import local
from backend.research import providers as p
from backend.system.resources import get_system_resources
from .engine import SCHEMAS, schema_for, norm, private, valid_url, relevant_passage, MAX_MODEL
from .recall import alias_parts
MAX_TAVILY=6
MIN_RAM_MB=1536
MIN_VRAM_MB=512

def guard_resources():
    state=get_system_resources()
    if state["memory"]["available_mb"]<MIN_RAM_MB:
        raise ValueError("low_ram_stop")
    gpu=state.get("gpu")
    if gpu and gpu.get("memory_free_mb",MIN_VRAM_MB)<MIN_VRAM_MB:
        raise ValueError("low_vram_stop")
    return state

def select_text(raw,query,target=None):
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
    # Rank adjacent windows rather than individual keyword-heavy sentences.
    # Require the subject and scope in the actual passage, not merely in the URL.
    windows=[]
    allowed_indices=set(candidates)
    for i in candidates:
        window=chunks[i]
        windows.append(window)
        for j in range(i+1,min(i+3,len(chunks))):
            if j not in allowed_indices or len(window)+len(chunks[j])+1>700:
                break
            window+=" "+chunks[j]
            windows.append(window)
    if target is not None:
        windows=[w for w in windows if relevant_passage(target,w)]
    return max(windows,key=lambda w:(score(w),len(w)),default="")

# Bilingual relation vocabulary only helps rank evidence, never supplies facts.
RELATION_TERMS={"criador":"creator created developed founder developed by",
                "capital":"capital city seat government",
                "fabricante":"manufacturer manufactured producer",
                "localizacao":"location located where",
                "municipio":"municipality city located",
                "data":"date year founded",
                "autor":"author written writer",
                "descricao":"description overview",
                "personalidade":"personality traits temperament",
                "caracteristicas":"characteristics features traits"}

def evidence_query(t):
    def concise(name):
        aliases=alias_parts(name)
        return min(aliases,key=lambda a:(len(a),a)) if len(aliases)>1 else name
    parts=(concise(t.subject),concise(t.scope),t.property.replace("_"," "),
           RELATION_TERMS.get(norm(t.property),""))
    return " ".join(filter(None,parts))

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

    def retry(self,t):
        """One alternate query after inconclusive evidence, not a retry of a verdict."""
        return self(t,alternative_only=True)

    def __call__(self,t,*,alternative_only=False):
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
        if alternative_only:
            if exact:
                return {}
            alternative=evidence_query(t)
            payload["query"]=alternative if alternative!=query else query+" reference encyclopedia"
            if not p._suggest_official_domains(query):
                payload.pop("include_domains",None)
                payload.pop("include_domains_mode",None)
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
                passages=[select_text(raw,rank_query,t) for raw in texts if isinstance(raw,str)]
                text=max(passages,key=score,default="")
                if not text:
                    rejected["no_relevant_passage"]+=1
                    continue
                candidates.append(dict(url=url,publisher=p._publisher_key(url),text=text,official=bool(official)))
        collect(self._request(exact,payload))
        attempts.append("extract" if exact else ("evidence_alternative" if alternative_only else "restricted"))
        # One bounded alternative only if there are not enough eligible publishers.
        # The alternative still uses the same trust policy and contains no claimed answer.
        if (not exact and not alternative_only and self.calls<MAX_TAVILY and not any(s["official"] for s in candidates)
                and len({s["publisher"] for s in candidates})<2):
            alternative=evidence_query(t)
            if alternative==query:
                alternative=query+" reference encyclopedia"
            try:
                retry=dict(payload,query=alternative)
                if not p._suggest_official_domains(query):
                    # Discover outside the initial rank restriction; accepted
                    # publishers and actual relevant evidence are still required.
                    retry.pop("include_domains",None)
                    retry.pop("include_domains_mode",None)
                    attempts.append("open_alternative")
                else:
                    attempts.append("restricted_alternative")
                collect(self._request(False,retry))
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
    def __init__(self, config):
        self.model={"name":"Qwen3.5-4B-Q4_K_M"}
        self.port=int(config["port"])
        self.calls=0
        self.measurements=[]
        self.constrained=True
        self.static_schema_stages=set()
    def __call__(self,stage,prompt,data):
        if self.calls>=MAX_MODEL: raise ValueError("model_budget")
        guard_resources()
        messages=[{"role":"system","content":prompt},
                  {"role":"user","content":(data if isinstance(data,str) else json.dumps(data,ensure_ascii=False,separators=(",",":")))+("" if self.model else "\n/no_think")}]
        count=local._count_prompt_tokens(messages,self.port)
        # The actual tokenizer decides whether the bounded recent history fits.
        # Never shrink the user's current request or evidence packets.
        if stage in ("interpret","interpret_facts","select_memory") and isinstance(data,dict):
            history=list(data.get("history",[]))
            while count>4096-160-192 and history:
                history.pop(0)
                reduced=dict(data,history=history)
                messages[1]["content"]=json.dumps(reduced,ensure_ascii=False,separators=(",",":"))
                count=local._count_prompt_tokens(messages,self.port)
        available=4096-count-160
        limit=min(720,available)
        if limit<192: raise ValueError("context_budget")
        greedy=stage=="baseline_greedy"
        factual=stage in ("extract","review","classify")
        payload={"model":self.model["name"] if self.model else "Qwen3-8B-GGUF","messages":messages,"temperature":0.0 if greedy else 0.2 if factual else 0.7,
                 "top_p":1.0 if greedy else 0.8,"top_k":20,"min_p":0.0,"seed":42,
                 "max_tokens":limit,"stream":False,"chat_template_kwargs":{"enable_thinking":False}}
        for attempt in range(2):
            if self.calls>=MAX_MODEL: raise ValueError("model_budget")
            constrained=self.constrained and stage in SCHEMAS
            bound=constrained and stage in ("extract","review","classify") and stage not in self.static_schema_stages
            if constrained:
                schema=schema_for(stage,data) if bound else SCHEMAS[stage]
                payload["response_format"]={"type":"json_schema","json_schema":{"name":stage,"schema":schema}}
            else:
                payload.pop("response_format",None)
            start=time.monotonic()
            self.calls+=1
            measurement=dict(stage=stage,input_tokens=count,output_limit=limit,constrained=constrained,bound_citations=bound,temperature=payload["temperature"],top_p=payload["top_p"])
            try:
                result=local._post_server_json(self.port,"/v1/chat/completions",payload)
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
