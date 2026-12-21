"""Small, deterministic SQLite shortlist. No conversations, proofs or values in FTS."""
from heapq import nsmallest
import re
import sqlite3
import unicodedata

STOP=set("""a o as os de do da das dos e ou em no na nos nas um uma uns umas ao aos
que quem qual quais quanto como onde quando para por com sobre me te eu voce vc
ele ela seu sua esse essa isso este esta isto dele dela foi ser sao as um mesmo""".split())
REFERENCE=re.compile(r"\b(ele|ela|eles|elas|dele|dela|deles|delas|seu|sua|seus|suas|"
                     r"isso|disso|isto|esse|essa|esses|essas|este|esta|nesse|nessa|desse|dessa|anterior|errou|errado|errada|certeza)\b")


# Explicitly neutral requests for continuation without a new named topic.
# Shared by retrieval and planning so intent does not diverge between stages.
NEUTRAL_CONTINUATION=re.compile(
    r"^(?:(?:e|entao|agora|por favor|vc|voce|pode|poderia|consegue|conseguiria)\s+)*"
    r"(?:(?:me\s+)?(?:fale|falar|conte|contar|diga|dizer|explique|explicar|informe|informar)|"
    r"(?:quero|queria|gostaria de|gostaria)\s+saber)"
    r"\s+(?:um pouco\s+)?(?:mais|melhor)"
    r"(?:\s+(?:sobre|a respeito de)\s+(?:ele|ela|eles|elas|isso|isto|este|esta|esse|essa)"
    r"|\s+a respeito disso)?(?:\s+(?:por favor|pf))?[?!. ]*$")


def normalized(text):
    return "".join(c for c in unicodedata.normalize("NFKD",text.casefold())
                   if not unicodedata.combining(c))


def tokens(text):
    return set(re.findall(r"[^\W_]+",normalized(text)))-STOP


def phrase(text,part):
    return bool(part and re.search(r"(?<![\w+#])"+re.escape(normalized(part))+
                                   r"(?![\w+#])",normalized(text)))


def name_key(text):
    # Punctuation in a literal title need not be identical in every publisher.
    return " ".join(re.sub(r"[:;,()–—-]", " ", normalized(text)).split())


def alias_parts(name):
    """Only a literal parenthesized alternate title, never a generic qualifier."""
    full=name_key(name)
    match=re.fullmatch(r"([^()]+)\s*\(([^()]+)\)", name.strip())
    if not match:
        return {full}
    left,right=map(name_key,match.groups())
    # Require shared title vocabulary and exclude differing numbered titles.
    if (len(tokens(left))>=2 and len(tokens(right))>=2 and tokens(left)&tokens(right)
            and re.findall(r"\d+",left)==re.findall(r"\d+",right)):
        return {full,left,right}
    return {full}


def literal_name_in(text,name):
    return bool(name and any(phrase(name_key(text),part) for part in alias_parts(name)))


def compatible_scope(a,b):
    if not a or not b:
        return a==b
    return (name_key(a)==name_key(b) or
            name_key(a) in alias_parts(b) or name_key(b) in alias_parts(a))



def explicit_dispute_topic(text,previous):
    """An explicit topic after 'sobre' cannot inherit an unrelated prior fact.
    A demonstrative or the prior property alone may still be contextual."""
    if not re.search(r"\b(?:errou|errad[oa]|incorret[oa]|corrij[ae]|verifique|confira)\b",normalized(text)):
        return False
    match=re.search(r"\bsobre\s+([^.!?,;]+)",normalized(text))
    if not match:
        return False
    named=tokens(match.group(1))
    known=set().union(*(tokens(x["subject"]+" "+x["property"]+" "+x["scope"]) for x in previous))
    return bool(named-known)


class Lookup:
    def __init__(self,db):
        self.db=db
        self.fts=True
        # The ordinary change queue works even on builds lacking FTS5. No
        # trigger calls an optional virtual-table module, so portability is kept.
        try:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='sinapse_v7_recall_idx'").fetchone():
                with db:
                    db.execute("BEGIN IMMEDIATE")
                    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='sinapse_v7_recall_idx'").fetchone():
                        db.execute("CREATE TABLE IF NOT EXISTS sinapse_v7_index_queue(id INTEGER PRIMARY KEY)")
                        db.execute("""CREATE VIRTUAL TABLE sinapse_v7_recall_idx USING fts5(subject,property,scope)""")
                        for action,ref in (("INSERT","new"),("DELETE","old"),("UPDATE OF subject,property,scope","new")):
                            suffix=action.split()[0].lower()
                            db.execute(f"""CREATE TRIGGER sinapse_v7_index_{suffix} AFTER {action} ON sinapse_v7_facts
                                BEGIN INSERT OR IGNORE INTO sinapse_v7_index_queue(id) VALUES({ref}.id); END""")
                        db.execute("""INSERT OR IGNORE INTO sinapse_v7_index_queue SELECT id FROM sinapse_v7_facts""")
            db.execute("SELECT rowid FROM sinapse_v7_recall_idx LIMIT 0")
        except sqlite3.OperationalError as exc:
            if "no such module" not in str(exc):
                raise
            self.fts=False

    def sync(self):
        if not self.fts or not self.db.execute("SELECT 1 FROM sinapse_v7_index_queue LIMIT 1").fetchone():
            return
        # Update only modified IDs; the queue and index are committed together.
        # A portable build without FTS5 leaves the queue for a later capable build.
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            self.db.execute("DELETE FROM sinapse_v7_recall_idx WHERE rowid IN (SELECT id FROM sinapse_v7_index_queue)")
            self.db.execute("""INSERT INTO sinapse_v7_recall_idx(rowid,subject,property,scope)
                SELECT f.id,f.subject,f.property,f.scope FROM sinapse_v7_facts f
                JOIN sinapse_v7_index_queue q ON f.id=q.id""")
            self.db.execute("DELETE FROM sinapse_v7_index_queue")

    def update(self,row):
        pass  # the database queues modified identities transactionally

    def query(self,text,limit=32):
        terms=sorted(tokens(text),key=lambda w:(-len(w),w))[:48]
        self.mode="fts5" if self.fts else "fallback"
        fields="f.id,f.subject,f.property,f.scope,f.category,f.subcategory,f.volatility"
        if not terms:
            self.db.execute("SELECT 1 FROM sinapse_v7_facts LIMIT 1").fetchone()
            return []
        if self.fts:
            self.sync()
            # Only tokenizer output is allowed into MATCH. Never execute user syntax.
            q=" OR ".join('"'+t+'"' for t in terms)
            try:
                return [dict(r) for r in self.db.execute(f"""SELECT {fields}
                    FROM sinapse_v7_recall_idx JOIN sinapse_v7_facts f ON f.id=sinapse_v7_recall_idx.rowid
                    WHERE sinapse_v7_recall_idx MATCH ? ORDER BY bm25(sinapse_v7_recall_idx,8,1,2), f.id LIMIT ?""",(q,limit))]
            except sqlite3.OperationalError:
                self.mode="fallback"
        # Builds without FTS5 still retrieve by whole words. No vector service needed.
        keys=set(terms)
        def scores():
            for r in self.db.execute(f"SELECT {fields} FROM sinapse_v7_facts f"):
                score=8*len(keys & tokens(r["subject"]))+len(keys & tokens(r["property"]))+2*len(keys & tokens(r["scope"]))
                if score:
                    yield (-score,r["id"],dict(r))
        return [r for _,_,r in nsmallest(limit,scores())]

    def shortlist(self,message,previous):
        current=tokens(message)
        direct=self.query(message)
        mode=self.mode
        # A property alone must not drag another entity into a new question.
        hits=[r for r in direct if phrase(message,r["subject"])]
        contextual=False
        # A new explicit name must not inherit the last topic merely because
        # the message also contains a pronoun or a challenge.
        named=any(w[0].isupper() and tokens(w) for w in re.findall(r"\b\w+\b",message)[1:])
        if (not hits and previous and not named and not explicit_dispute_topic(message,previous)
                and (REFERENCE.search(normalized(message)) or NEUTRAL_CONTINUATION.fullmatch(normalized(message)) or not message.strip())):
            contextual=True
            for prev in previous:
                for r in self.query(prev["subject"]+" "+prev["property"]):
                    if all(normalized(r[k])==normalized(prev[k]) for k in ("subject","property","scope")):
                        hits.append(r)
        if not hits:
            return [],mode,contextual
        # Rank compatible scopes ahead of homonyms. Avoid guessing between different
        # scopes of the same name when neither the message nor the context resolves it.
        prior=" ".join(x["subject"]+" "+x["scope"] for x in previous)
        def specificity(r):
            return (2 if literal_name_in(message,r["scope"]) else 1 if literal_name_in(prior,r["scope"]) else 0)
        selected=[]
        groups={}
        for row in hits:
            groups.setdefault(normalized(row["subject"]),[]).append(row)
        for group in groups.values():
            best=max(map(specificity,group))
            group=[r for r in group if specificity(r)==best]
            if len({normalized(r["scope"]) for r in group})>1:
                continue
            group.sort(key=lambda r:(-len(tokens(r["property"]) & current),r["id"]))
            selected.append(group)
        # Round robin prevents one entity with many properties crowding out the other.
        result=[g[i] for i in range(4) for g in selected if i<len(g)]
        return result[:4],mode,contextual
