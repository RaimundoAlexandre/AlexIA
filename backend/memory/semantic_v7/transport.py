"""Bounded production transport ported from the validated v7 lab."""
from collections import Counter
import json
import ipaddress
import re
import time
from urllib.parse import urlsplit
from backend.providers import local
from backend.research import providers as p
from backend.system.resources import get_system_resources
from .engine import SCHEMAS, schema_for, norm, private, safe, valid_url, relevant_passage, attribute_coverage, MAX_MODEL
from .recall import alias_parts, literal_name_in, phrase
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

def direct_relation(text,target):
    """Prefer a contiguous sentence naming both sides of the request.
    This is only a ranking hint. Negations still go through semantic review.
    """
    return bool(target and not target.scope and phrase(text,target.property) and any(
        phrase(sentence,target.property) and literal_name_in(sentence,target.subject)
        for sentence in re.split(r"(?<=[.!?])\s+",text)))


def select_text(raw,query,target=None, title=""):
    """Rank complete local passages only; retain neighboring text for negation/context."""
    words={w for w in re.findall(r"\w+",norm(query)) if len(w)>2}
    scoped=bool(target and target.scope)
    # Restore context-4 paragraph boundaries for ordinary facts. Scoped
    # documents also need short headings and line-separated descriptions.
    boundary=r"(?<=[.!?])\s+|\n+" if scoped else r"(?<=[.!?])\s+|\n\s*\n|\n(?=[#*])"
    chunks=[re.sub(r"\s+"," ",s).strip() for s in re.split(boundary,raw[:40000])]
    if len(raw)>40000: chunks.pop()
    def allowed(s):
        return ((3 if scoped else 18)<=len(s)<=700 and not s.startswith(("↑","^ "))
            and not private(s) and not re.search(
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
        for j in range(i+1,min(i+(5 if scoped else 3),len(chunks))):
            if (j not in allowed_indices or re.match(r"^#{1,6}\s",chunks[j])
                    or len(window)+len(chunks[j])+1>700):
                break
            window+=" "+chunks[j]
            windows.append(window)
    windows=[w for w in windows if len(w)>=18]
    if target is not None:
        # A document's actual heading can identify the work or product whose
        # body describes a member. Never infer scope from a URL, or accept a
        # subject that appears only in a heading while the body describes others.
        heading=re.sub(r"\s+"," ",title).strip() if isinstance(title,str) else ""
        heading=heading if allowed(heading) and len(heading)<=180 else ""
        relevant=[]
        for w in windows:
            if relevant_passage(target,w):
                relevant.append(w)
            elif (heading and target.scope and literal_name_in(w,target.subject)
                    and literal_name_in(heading,target.scope) and len(heading)+len(w)+2<=700):
                relevant.append(heading+". "+w)
        windows=relevant
    if not scoped:
        return max(windows,key=lambda w:(direct_relation(w,target),score(w),len(w)),default="")
    # A single long introduction often crowds out the passage answering the
    # question. Preserve one distinct window from this same publisher. Each
    # must match subject/scope on its own and remain visibly separated.
    def rank(w):
        return (score(w),min(len(w),380),-len(w))
    first=max(windows,key=rank,default="")
    if not first:
        return ""
    known=set(norm(first).split())
    def distinct(w):
        if len(first)+len(w)+5>1000:
            return False
        words=set(norm(w).split())
        return len(words-known)>len(words)*0.60
    second=max((w for w in windows if distinct(w)),key=rank,default="")
    return first+" […] "+second if second else first

# Bilingual relation vocabulary only helps rank evidence, never supplies facts.
RELATION_TERMS={"criador":"creator created developed founder developed by",
                "capital":"capital city seat government",
                "fabricante":"manufacturer manufactured producer",
                "localizacao":"location located where",
                "municipio":"municipality city located",
                "data":"date year founded",
                "autor":"author written writer autoria escrito escreveu",
                "desenvolvedor":"developer developed by desenvolvimento",
                "data de lancamento":"release date released lançamento",
                "simbolo quimico":"chemical symbol",
                "descricao":"description overview",
                "personalidade":"personality traits temperament",
                "caracteristicas":"characteristics features traits"}

def relation_terms(t):
    prop=norm(t.property)
    direct=RELATION_TERMS.get(prop)
    if direct is None:
        matching=[v for k,v in RELATION_TERMS.items() if phrase(k,prop) or phrase(prop,k)]
        direct=" ".join(matching) if len(matching)==1 else ""
    return set(re.findall(r"\w+",prop+" "+direct))-{ "de","do","da","by","the","of" }


def relation_hit(text,t):
    return len(relation_terms(t)&set(re.findall(r"\w+",norm(text))))


def evidence_query(t):
    def concise(name):
        aliases=alias_parts(name)
        return min(aliases,key=lambda a:(len(a),a)) if len(aliases)>1 else name
    parts=(concise(t.subject),concise(t.scope),t.property.replace("_"," "),
           RELATION_TERMS.get(norm(t.property)," ".join(sorted(relation_terms(t)))),*t.terms)
    return " ".join(filter(None,parts))

# A commercial listing or syndicated press release may name the entity
# without independently substantiating an encyclopedic attribute.
NON_EDITORIAL=re.compile(r"(?:^|[./_-])(?:shop|store|shopping|product[s]?|press[-_]release[s]?|"
                         r"newsletter|sponsored|advertorial|special:search)(?:[./_-]|$)",re.I)
COMMERCIAL_RELATION=re.compile(r"\b(?:preco|custo|comprar|venda|loja|estoque|disponibilidade|"
                               r"price|cost|buy|sale|stock|availability)\b")
OFFICIAL_LINK=re.compile(r"\[([^\]\n]{3,150})\]\((https://[^\s()<>]{5,300})\)"
                         r"\s*(?:[,–—-]\s*)?(?:by|por|de)\s+([^\n.!;|]{3,100})",re.I)
OFFICIAL_LABEL=re.compile(r"\b(?:official|oficial)\b",re.I)

def public_reference_url(url):
    # Never follow arbitrary redirects, credentials, query strings, IPs,
    # localhost or private/internal names from untrusted page content.
    if not valid_url(url) or ".." in urlsplit(url).path or "%" in urlsplit(url).path:
        return False
    host=urlsplit(url).hostname
    try:
        ipaddress.ip_address(host)
        return False
    except ValueError:
        return (len(host.split("."))>=2 and bool(re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,24}",host))
                and not host.endswith((".local",".localhost",".internal",".test",".invalid",".example")))

def explicit_primary_links(raw,title,t,url):
    """A recognized independent document must explicitly name the exact
    official link AND the issuer. A mere link, similar URL or self-label is
    never enough. Keep reference metadata transient and bounded."""
    if not isinstance(raw,str) or not isinstance(title,str):
        return []
    # Require the source itself to identify the entity, with its exact scope.
    if not relevant_passage(t,title+" "+raw[:40000]):
        return []
    found=[]
    for m in OFFICIAL_LINK.finditer(raw[:100000]):
        label,link,issuer=m.groups()
        issuer=issuer.strip(" *:,-")
        if (not OFFICIAL_LABEL.search(label) or re.search(r"\b(?:not|nao|non|fake|unofficial|fan)\b",norm(label))
                or not public_reference_url(link)
                or private(label) or private(issuer) or not 3<=len(issuer)<=80 or len(issuer.split())>8
                or not re.fullmatch(r"[\wÀ-ÿ .&'’-]+",issuer)
                or not literal_name_in(raw[:m.start()],issuer)
                or p._publisher_key(url)==p._publisher_key(link)
                or NON_EDITORIAL.search(urlsplit(link).path)):
            continue
        # The reference must be scoped by its own article title, not an
        # unrelated official link elsewhere on a long page.
        if not relevant_passage(t,title):
            surrounding=raw[max(0,m.start()-260):m.end()+120]
            if not relevant_passage(t,surrounding):
                continue
        found.append(dict(url=link,issuer=issuer,referrer=url,label=label))
        if len(found)>=2: break
    return found

def scoped_alternative_query(t):
    # Do not include alleged answers. A single alternate title makes the
    # query concrete; use language aliases for the property, not invented facts.
    def concise(name):
        options=alias_parts(name)
        return min(options,key=lambda a:(len(a),a)) if len(options)>1 else name
    names=" ".join('"'+n.replace('"','')+'"' for n in (t.subject,concise(t.scope)) if n)
    relation=RELATION_TERMS.get(norm(t.property),t.property.replace("_"," "))
    return (names+" "+relation+" "+" ".join(t.terms))[:270].strip()

def alternative_query(t):
    if t.scope:
        return scoped_alternative_query(t)
    query=evidence_query(t)
    # A multiword entity should remain a phrase when broad retrieval failed.
    if len(t.subject.split())>1 and query.startswith(t.subject):
        query='"'+t.subject.replace('"','')+'"'+query[len(t.subject):]
    return query[:270].strip()


EDITORIAL_REFERENCES=("time.com","npr.org","pbs.org","theatlantic.com","thetimes.com",
                       "newscientist.com","space.com","scientificamerican.com",
                       "technologyreview.com","pcgamer.com","polygon.com","gamesradar.com",
                       "artnews.com","smithsonianmag.com","nationalgeographic.com")
def trusted_reference(url):
    host=p._source_host({"url":url})
    return p._is_trusted_independent_source({"url":url}) or any(
        host==domain or host.endswith("."+domain) for domain in EDITORIAL_REFERENCES)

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
        self.references={}
        self.queries={}
    def _request(self,exact,payload):
        if self.calls>=MAX_TAVILY:
            raise ValueError("search_budget")
        self.calls+=1
        return p._request_json("https://api.tavily.com/"+("extract" if exact else "search"),
            method="POST",payload=payload,headers={"Authorization":"Bearer "+self.key})

    def from_memory(self,t,proofs):
        """Read-only evidence reuse; the coordinator performs a fresh semantic review."""
        candidates=[]
        for source in proofs:
            if (not valid_url(source.get("url")) or not relevant_passage(t,source["text"])
                    or not relation_hit(source["text"],t)):
                continue
            if not any(v["publisher"]==source["publisher"] for v in candidates):
                candidates.append({k:v for k,v in source.items() if k!="anchor"})
        candidates=sorted(candidates,key=lambda s:(not s["official"],-relation_hit(s["text"],t)))[:3]
        if not attribute_coverage(candidates):
            return {}
        self.last_diagnostics=dict(attempts=["related_memory"],selected=len(candidates),
                                   returned=0,eligible=len(candidates),rejected={},
                                   domains=sorted({p._source_host(v) for v in candidates}))
        return {"S"+str(i):v for i,v in enumerate(candidates,1)}

    def retry(self,t):
        """One alternate query after inconclusive evidence, not a retry of a verdict."""
        refs=self.references.get(t.identity(),[])
        if refs and not t.page and not t.pages and self.calls<MAX_TAVILY:
            # Use only exact URLs attributed by a recognized external article.
            # The extracted page must itself name the attributed issuer; a
            # redirect or unsupported identity cannot gain official status.
            found={}
            try:
                response=self._request(True,{"urls":[r["url"] for r in refs[:2]],
                                             "extract_depth":"basic","format":"text"})
                for row in response.get("results",[]):
                    if not isinstance(row,dict): continue
                    ref=next((r for r in refs if row.get("url")==r["url"]),None)
                    raw=row.get("raw_content")
                    if not ref or not isinstance(raw,str) or not literal_name_in(raw[:100000],ref["issuer"]):
                        continue
                    # Capture the literal issuer attribution from the fetched
                    # document as well as the independent referrer's link.
                    issuer_line=next((line.strip() for line in raw[:100000].splitlines()
                        if 3<=len(line.strip())<=300 and not private(line)
                        and literal_name_in(line,ref["issuer"])),None)
                    if not issuer_line: continue
                    text=select_text(raw,evidence_query(t),t,row.get("title",""))
                    if not text: continue
                    publisher=p._publisher_key(ref["url"])
                    if any(x["publisher"]==publisher for x in found.values()): continue
                    found["S"+str(len(found)+1)]=dict(url=ref["url"],publisher=publisher,text=text,
                        official=True,authority=dict(ref,issuer_evidence=issuer_line))
                if found:
                    self.last_diagnostics={"returned":len(response.get("results",[])),"eligible":len(found),
                        "selected":len(found),"attempts":["attributed_primary_extract"],
                        "rejected":{},"domains":sorted({p._source_host(v) for v in found.values()}),
                        "authorities":[{k:v["authority"][k] for k in ("url","issuer","referrer")} for v in found.values()]}
                    return found
            except (ValueError,TypeError,KeyError,RuntimeError):
                pass
        return self(t,alternative_only=True)

    def retry_missing(self,t,confirmed,previous):
        """Seek new evidence from a different publisher, not a repeated verdict."""
        publishers={s["publisher"] for s in confirmed}
        fingerprints={(s["url"],norm(s["text"])) for s in previous}
        return self(t,alternative_only=True,complementary_publishers=publishers,
                    previous_evidence=fingerprints)

    def __call__(self,t,*,alternative_only=False,complementary_publishers=(),previous_evidence=()):
        self.last_diagnostics={}
        query=t.query()
        if not alternative_only:
            self.references.pop(t.identity(),None)
            self.queries[t.identity()]=set()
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
            alternative=alternative_query(t)
            payload["query"]=alternative if alternative!=query else query+" reference encyclopedia"
            if complementary_publishers:
                # Search within the existing trusted catalog for what is missing.
                # Never query with the proposed/claimed value, or repeat an
                # already confirmed publisher (including Wikipedia languages).
                remaining=[d for d in domains_target
                           if p._publisher_key("https://"+d) not in complementary_publishers]
                payload["include_domains"]=remaining
                payload["max_results"]=12
            elif t.scope:
                # The previous open fallback returned no eligible sources.
                # Search the extended editorial catalog with a focused query.
                payload["include_domains"]=list(dict.fromkeys([*domains_target,*EDITORIAL_REFERENCES]))
                payload["max_results"]=12
            elif not p._suggest_official_domains(query):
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
                if p._publisher_key(url) in complementary_publishers:
                    rejected["already_supported_publisher"]+=1
                    continue
                if exact and not any(p._same_requested_page(url,page) for page in pages):
                    rejected["not_requested_page"]+=1
                    continue
                if domain and domain.endswith(".wikipedia.org") and domain not in {"pt.wikipedia.org","en.wikipedia.org"}:
                    rejected["language"]+=1
                    continue
                official=(p.registered_page(url,t.subject+" "+t.scope) or urlsplit(url).path in ("","/")) and p._official_entity_domain_match({"url":url},query)
                if not official and not (trusted_reference(url) if t.scope else p._is_trusted_independent_source({"url":url})):
                    rejected["publisher_not_approved"]+=1
                    continue
                if (not official and not exact and not COMMERCIAL_RELATION.search(norm(t.property))
                        and NON_EDITORIAL.search(domain+urlsplit(url).path)):
                    rejected["non_editorial"]+=1
                    continue
                texts=[row.get("raw_content")] if exact else [row.get("content"),row.get("raw_content")]
                title=row.get("title","")
                passages=[select_text(raw,rank_query,t,title) for raw in texts if isinstance(raw,str)]
                # When summary and raw document tie, do not accidentally
                # discard a richer passage merely because it arrived last.
                text=max(passages,key=lambda w:(direct_relation(w,t),score(w),len(w)),default="")
                if not text:
                    rejected["no_relevant_passage"]+=1
                    continue
                if (url,norm(text)) in previous_evidence:
                    rejected["repeated_evidence"]+=1
                    continue
                candidate=dict(url=url,publisher=p._publisher_key(url),text=text,official=bool(official))
                if isinstance(title,str):
                    title=" ".join(title.split())[:160].strip()
                    if safe(title,160):
                        candidate["title"]=title
                candidates.append(candidate)
                if not exact and not official and t.scope:
                    refs=self.references.setdefault(t.identity(),[])
                    for ref in explicit_primary_links(row.get("raw_content"),title,t,url):
                        if len(refs)<2 and not any(x["url"]==ref["url"] for x in refs):
                            refs.append(ref)
        if not exact:
            used=self.queries.setdefault(t.identity(),set())
            if alternative_only and payload["query"] in used:
                # A retrieval fallback already ran. Use the relation-focused
                # bilingual query, not the same search with a new label.
                focused=evidence_query(t)[:270].strip()
                payload["query"]=focused if focused not in used else (focused+" independent reference")[:270].strip()
            if payload["query"] in used:
                return {}
            used.add(payload["query"])
        collect(self._request(exact,payload))
        attempts.append("extract" if exact else ("evidence_alternative" if alternative_only else "restricted"))
        # One bounded alternative only if there are not enough eligible publishers.
        # The alternative still uses the same trust policy and contains no claimed answer.
        if (not exact and not alternative_only and self.calls<MAX_TAVILY and not any(s["official"] for s in candidates)
                and len({s["publisher"] for s in candidates})<2 and not self.references.get(t.identity())):
            alternative=alternative_query(t)
            if alternative==query:
                alternative=query+" reference encyclopedia"
            try:
                retry=dict(payload,query=alternative)
                if t.scope:
                    retry["include_domains"]=list(dict.fromkeys([*domains_target,*EDITORIAL_REFERENCES]))
                    retry["max_results"]=12
                    attempts.append("restricted_alternative")
                elif not p._suggest_official_domains(query):
                    # Discover outside the initial rank restriction; accepted
                    # publishers and actual relevant evidence are still required.
                    retry.pop("include_domains",None)
                    retry.pop("include_domains_mode",None)
                    attempts.append("open_alternative")
                else:
                    attempts.append("restricted_alternative")
                self.queries[t.identity()].add(retry["query"])
                collect(self._request(False,retry))
            except Exception as exc:
                rejected["alternative_"+type(exc).__name__]+=1
                attempts.append("alternative_failed")
        result={}
        # Relevance before provider order; competent official pages get priority.
        def rank_source(source):
            heading=source.get("title","")
            title_exact=bool(heading and norm(heading.split(" - ")[0].split(" | ")[0])==norm(t.subject))
            # Wiki result title may be a generated label rather than the real article.
            # Penalize inconsistent URLs rather than rejecting legitimate redirects.
            from urllib.parse import unquote
            slug=unquote(urlsplit(source["url"]).path.rsplit("/",1)[-1]).replace("_"," ")
            wiki_mismatch=(p._source_host(source).endswith(".wikipedia.org") and title_exact
                           and not literal_name_in(slug,t.subject))
            # v22's validated ordering: a title is a type-disambiguation
            # signal only when the user supplied a type. For ordinary facts,
            # direct passage relevance outranks the superficial title match.
            typed_title=bool(t.terms and title_exact)
            return (not source["official"],wiki_mismatch,not typed_title,
                    -score(source["text"])[0],-score(source["text"])[1])
        for s in sorted(candidates,key=rank_source):
            if not any(v["publisher"]==s["publisher"] for v in result.values()):
                result["S"+str(len(result)+1)]=s
            else:
                rejected["duplicate_publisher"]+=1
            if len(result)>=3: break
        self.last_diagnostics={"returned":returned,"eligible":len(candidates),
                               "selected":len(result),"rejected":dict(rejected),
                               "domains":sorted(set(domains))[:12],"attempts":attempts,
                               "targeted_domains":payload.get("include_domains",domains_target),
                               "complementary_publishers":sorted(complementary_publishers),
                               "attributed_primary_candidates":len(self.references.get(t.identity(),[]))}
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
        factual=stage in ("extract","attribute","attribute_focus","attribute_equivalence","attribute_corroboration","review","classify")
        payload={"model":self.model["name"] if self.model else "Qwen3-8B-GGUF","messages":messages,"temperature":0.0 if greedy else 0.2 if factual else 0.7,
                 "top_p":1.0 if greedy else 0.8,"top_k":20,"min_p":0.0,"seed":42,
                 "max_tokens":limit,"stream":False,"chat_template_kwargs":{"enable_thinking":False}}
        for attempt in range(2):
            if self.calls>=MAX_MODEL: raise ValueError("model_budget")
            constrained=self.constrained and stage in SCHEMAS
            bound=constrained and factual and stage not in self.static_schema_stages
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
