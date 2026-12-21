"""Conservative one-way import of the former SINAPSE projection.

The archived legacy facts/events are never deleted or modified by this module.
Only the old verifiers' accepted, intact public records enter v7. A dirty flag
avoids scanning unchanged legacy data on every message.
"""
from datetime import date, datetime, time, timedelta, timezone
import json

from backend.memory import knowledge_general as general, knowledge_learning as foundation
from backend.memory import knowledge_municipal as municipal, knowledge_universal as universal
from backend.memory.knowledge_taxonomy import require_location
from backend.analysis.research_intent import BRAZILIAN_STATES
from backend.research import providers
from .engine import Target, norm, private, safe, valid_url, relation_name

# Schema compatibility only: not a topic-specific interpretation rule.
TYPED = {k: v[0] for k,v in universal._LEGACY_PROPERTIES.items()}
TYPED["public_type"] = "tipo"


def identity(row):
    category, child = require_location(row["category"], row["subcategory"])
    subject, relation = row["subject"], row["relation"]
    scope, volatility = "", "stable"
    if relation.startswith("universal:"):
        payload = json.loads(row["value"])
        prop = payload["property"]
        if universal.relation_key(prop) != universal.relation_key(relation.removeprefix("universal:")):
            raise ValueError("legacy_relation")
        prop = universal.relation_key(prop).removeprefix("universal:")
        if " | " in subject:
            subject,scope=subject.split(" | ",1)
        volatility=payload["volatility"]
    elif relation in TYPED:
        prop=TYPED[relation]
    elif relation=="foundation_year":
        aliases=foundation._PUBLIC_ENTITIES.get(subject)
        if not aliases or (category,child)!=foundation._CATEGORY:
            raise ValueError("legacy_foundation")
        subject,prop=aliases[0],"ano de fundação"
    elif relation in municipal._RELATIONS:
        if (category,child)!=municipal._CATEGORY:
            raise ValueError("legacy_municipal")
        subject,uf=subject.rsplit(", ",1)
        scope=uf.upper()
        if uf.lower() not in BRAZILIAN_STATES:
            raise ValueError("legacy_state")
        prop="estado" if relation=="municipal_state" else "capital de estado"
    else:
        raise ValueError("unsupported_legacy_relation")
    if (not all(safe(v,n,allow) for v,n,allow in ((subject,100,False),(scope,100,True),(prop,70,False)))
            or volatility not in {"stable","variable"}):
        raise ValueError("unsafe_legacy_identity")
    return Target(subject,relation_name(prop),scope,category,child,volatility,"",False,"",None)


def validated(db,row,t,today):
    if row["state"]!="verified" or row["verified_on"]!=row["observed_on"]:
        return None
    verified=date.fromisoformat(row["verified_on"])
    ttl=365 if t.volatility=="stable" else 30
    if not today-timedelta(days=ttl)<verified<=today:
        return None
    # Exact accepted provenance, including the original verification date.
    if not db.execute("""SELECT 1 FROM sinapse_learned_events WHERE category=? AND subcategory=?
        AND subject=? AND relation=? AND value=? AND source=? AND observed_on=? AND decision='accepted'""",
        tuple(row[k] for k in ("category","subcategory","subject","relation","value","source","verified_on"))).fetchone():
        return None
    rel=row["relation"]
    if rel.startswith("universal:"):
        payload=json.loads(row["value"])
        plan=universal.Plan(t.subject,payload["property"],t.category,t.subcategory,"question",
                            volatility=t.volatility,scope=t.scope or None)
        facts=universal.lookup(db,plan,today=today,private=private)
        value=payload["value"]
        if not any(f.value==value for f in facts):
            return None
        sources=[dict(url=s["url"], official=bool(s.get("official") and
                       providers._official_entity_domain_match({"url":s["url"]},t.scope or t.subject)),
                       text=s["quote"]) for s in json.loads(row["source"])]
    elif rel in TYPED:
        fact=general.lookup_verified(db,general.Question(rel,t.subject),today=today,private=private)
        if fact is None:
            return None
        value=fact.value
        sources=[dict(url=u,official=False) for u in json.loads(row["source"])]
    elif rel=="foundation_year":
        fact=foundation.lookup_foundation(db,"Em que ano "+t.subject+" foi fundada?",today=today)
        if fact is None:
            return None
        value=str(fact.value)
        sources=[dict(url=row["source"],official=True)]
    else:
        uf=t.scope.lower()
        target=(t.subject,uf)
        if (json.loads(row["value"])!=t.scope or municipal.page_target(row["source"])!=target
                or not providers.place_overview_source({"url":row["source"]},"cidade de "+t.subject+" "+uf)):
            return None
        value=BRAZILIAN_STATES[uf].title()
        sources=[dict(url=row["source"],official=True)]
    if not safe(value,160) or not sources or any(not valid_url(s["url"]) or
            ("text" in s and private(s["text"])) for s in sources):
        return None
    # Old typed records store source URLs, not passages. Do not fabricate a quote.
    for s in sources:
        s.update(origin="legacy",publisher=providers._publisher_key(s["url"]))
    return t,value,sources,datetime.combine(verified,time.min,timezone.utc).isoformat()


def migrate(store):
    db=store.db
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='sinapse_learned_facts'").fetchone():
        return {"status":"no_legacy"}
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='sinapse_v7_import_state'").fetchone():
        state=db.execute("SELECT dirty FROM sinapse_v7_import_state WHERE id=1").fetchone()
        if state is not None and not state[0]:
            return {"status":"unchanged"}
    db.execute("CREATE TABLE IF NOT EXISTS sinapse_v7_import_state(id INTEGER PRIMARY KEY CHECK(id=1), dirty INTEGER NOT NULL)")
    db.execute("INSERT OR IGNORE INTO sinapse_v7_import_state VALUES(1,1)")
    for action in ("INSERT","UPDATE","DELETE"):
        db.execute(f"""CREATE TRIGGER IF NOT EXISTS sinapse_v7_legacy_dirty_{action.lower()}
            AFTER {action} ON sinapse_learned_facts BEGIN
                UPDATE sinapse_v7_import_state SET dirty=1 WHERE id=1;
            END""")
        # Integrity changes in the journal must also force reconsideration.
        db.execute(f"""CREATE TRIGGER IF NOT EXISTS sinapse_v7_events_dirty_{action.lower()}
            AFTER {action} ON sinapse_learned_events BEGIN
                UPDATE sinapse_v7_import_state SET dirty=1 WHERE id=1;
            END""")
    db.commit()
    if not db.execute("SELECT dirty FROM sinapse_v7_import_state WHERE id=1").fetchone()[0]:
        return {"status":"unchanged"}
    stats=dict(status="processed", imported=0, preserved=0, blocked=0, archived=0)
    with db:
        db.execute("BEGIN IMMEDIATE")
        if not db.execute("SELECT dirty FROM sinapse_v7_import_state WHERE id=1").fetchone()[0]:
            return {"status":"unchanged"}
        groups={}
        today=date.today()
        for row in db.execute("SELECT * FROM sinapse_learned_facts"):
            try:
                t=identity(row)
            except (ValueError,TypeError,KeyError,AttributeError):
                stats["archived"]+=1
                continue
            try:
                result=validated(db,row,t,today)
            except (ValueError,TypeError,KeyError,AttributeError):
                result=None
            groups.setdefault(t.identity(),[]).append((t,result))
        for group in groups.values():
            t=group[0][0]
            try:
                old=store.find(t)
            except (ValueError,TypeError,KeyError):
                stats["blocked"]+=1
                continue
            candidates=[v for _,v in group if v is not None]
            conflict=len(candidates)!=len(group) or len({norm(v[1]) for v in candidates})!=1
            if old:
                # Native v7 is the authority after cutover. Imported records
                # never overwrite it and a previously suspended fact stays so.
                imported=any(s.get("origin")=="legacy" for s in json.loads(old["proof"]))
                if imported and (conflict or norm(old["value"])!=norm(candidates[0][1])):
                    db.execute("INSERT OR IGNORE INTO sinapse_v7_contested(key) VALUES(?)",(old["key"],))
                    stats["blocked"]+=1
                else:
                    stats["preserved"]+=1
                continue
            if conflict or store.is_contested(t):
                stats["archived"]+=len(group)
                continue
            chosen=max(candidates,key=lambda v:v[3])
            store.write_verified(*chosen)
            stats["imported"]+=1
        for key,proof in db.execute("SELECT key,proof FROM sinapse_v7_facts"):
            try:
                imported=any(s.get("origin")=="legacy" for s in json.loads(proof))
                if imported and tuple(json.loads(key)) not in groups:
                    db.execute("INSERT OR IGNORE INTO sinapse_v7_contested(key) VALUES(?)",(key,))
                    stats["blocked"]+=1
            except (ValueError,TypeError,AttributeError):
                continue
        db.execute("UPDATE sinapse_v7_import_state SET dirty=0 WHERE id=1")
    return stats
