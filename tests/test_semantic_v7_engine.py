"""Small offline safety suite; does not substitute real Qwen/Tavily validation."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from backend.memory.semantic_v7.engine import Coordinator, Store as SQLiteStore, proof, Target, decode, SCHEMAS
from backend.memory.semantic_v7.transport import select_text, Tavily, Qwen, guard_resources

import sqlite3

class Store(SQLiteStore):
    def __init__(self, path):
        super().__init__(sqlite3.connect(path))

def item(subject="Example",claim="",review=False,ref=None):
    return dict(subject=subject,property="criador",scope="",category="tecnologia",
                subcategory="software",volatility="stable",claim=claim,review=review,page="",ref=ref)

def model_plan(*items):
    return json.dumps(dict(action="facts",items=[{k:v for k,v in i.items() if k not in {"page","ref"}} for i in items]))

def semantic_plan(*items):
    return model_plan(*[{k:v for k,v in i.items() if k not in {"category","subcategory"}} for i in items])

def classification(slot,path,anchor,source="S1"):
    return dict(slot=slot,kind="tipo de entidade",path=path,source=source,anchor=anchor)

def proposal(slot=1,value="Public Author",ids=("S1","S2")):
    return dict(slot=slot,value=value,sources=list(ids))

def attribute(value,*spans,slot=1):
    return dict(slot=slot,value=value,anchors=[dict(id=f"S{i}",text=span)
                for i,span in enumerate(spans,1)])


def numbered_id(source,span):
    """Translate fixture quote hints to a real numbered passage in that packet."""
    from backend.memory.semantic_v7.recall import phrase
    return next((pid for pid,text in source.get("passages",{}).items() if phrase(text,span)), "UNKNOWN")


def numbered_fixture(stage,data,output):
    # Test fixtures express the intended evidence; the mock emits only IDs,
    # as the production contract requires. Unknown hints exercise rejection.
    if stage not in ("attribute","attribute_focus"):
        return output
    payload=json.loads(output)
    if stage=="attribute":
        entries={row["slot"]:row for row in data}
        for row in payload["items"]:
            if "anchors" not in row:
                continue
            row["picks"]=[numbered_id(entries[row["slot"]]["sources"].get(a["id"],{}),a["text"])
                          for a in row.pop("anchors")]
    elif isinstance(payload,dict):
        for key in set(payload)&set(data["sources"]):
            if payload[key]:
                payload[key]=numbered_id(data["sources"][key],payload[key])
    return json.dumps(payload)


def numbered_mock(*,side_effect):
    outputs=iter(side_effect)
    return Mock(side_effect=lambda stage,prompt,data:numbered_fixture(stage,data,next(outputs)))


def review(slot=1,ids=("S1","S2"),conflict=False,copied=False):
    return dict(slot=slot,supports=list(ids),conflict=conflict,copied=copied)

def envelope(*items):
    return json.dumps({"items":items})

SOURCES={
    "S1":dict(url="https://example.org/a",publisher="example.org",official=False,
              text="Example was designed by Public Author in a public research project."),
    "S2":dict(url="https://example.net/b",publisher="example.net",official=False,
              text="Public Author is the creator of Example, released to the community.")}

def sources_for(target):
    return {k:dict(v,text=v["text"].replace("Example",target.subject)) for k,v in SOURCES.items()}


class EngineTest(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/"lab.sqlite3";self.store=Store(self.path)
        self.addCleanup(self.store.close)
    def test_real_pipeline_persists_and_recovers_without_search(self):
        q=Mock(side_effect=[model_plan(item(claim="Wrong")),envelope(proposal()),envelope(review())])
        search=Mock(return_value=SOURCES)
        c=Coordinator(self.store,q,search)
        a=c.turn("Example foi criado por Wrong.")
        self.assertEqual(a["items"][0]["status"],"learned")
        self.assertEqual(a["items"][0]["value"],"Public Author")
        self.assertEqual(q.call_count,3)
        self.assertEqual(self.store.db.execute("SELECT COUNT(*) FROM sinapse_v7_events").fetchone()[0],1)
        new=Store(self.path);self.addCleanup(new.close)
        offline=Coordinator(new,Mock(side_effect=['{"mode":"read","ids":[1]}']),Mock(side_effect=AssertionError()),False)
        b=offline.turn("Quem desenvolveu Example?")
        self.assertEqual(b["items"][0]["status"],"local")
        self.assertEqual(b["search_calls"],0)
        self.assertEqual(b["model_calls"],1)
    def test_correction_fresh_failed_proof_preserves_record(self):
        t=Target(**item())
        self.store.save(t,"Public Author",list(SOURCES.values()))
        q=Mock(side_effect=['{"mode":"review","ids":[1]}',envelope(proposal()),envelope(review(conflict=True))])
        search=Mock(return_value=SOURCES)
        c=Coordinator(self.store,q,search)
        c.last_targets=[{"subject":"Example","scope":"","property":"criador"}]
        c.history=[{"user":"Quem criou Example?","assistant":"Public Author"}]
        a=c.turn("Você errou, verifique.")
        search.assert_called_once()
        self.assertEqual(a["items"][0]["reason"],"conflict_or_copy")
        self.assertIn("último conhecimento validado",a["answer"])
        self.assertEqual(a["items"][0]["status"],"retained")
        self.assertFalse(self.store.is_contested(t))
        self.assertEqual(self.store.find(t)["value"],"Public Author")
        self.assertEqual(self.store.db.execute("SELECT COUNT(*) FROM sinapse_v7_events").fetchone()[0],1)
    def test_partial_reviewer_approval_uses_only_verified_independent_sources(self):
        candidates=dict(SOURCES,S3=dict(url="https://example.edu/other",publisher="example.edu",
                            official=False,text="Unrelated information about another subject."))
        proposed=proposal(ids=("S1","S2","S3"))
        checked=review(ids=("S1","S2"))
        selected,reason=proof(Target(**item()),proposed,checked,candidates)
        self.assertEqual(reason,"verified")
        self.assertEqual([s["url"] for s in selected],[SOURCES["S1"]["url"],SOURCES["S2"]["url"]])
        q=Mock(side_effect=[model_plan(item()),envelope(proposed),envelope(checked)])
        r=Coordinator(self.store,q,Mock(return_value=candidates)).turn("Quem criou Example?")
        self.assertEqual(r["status"],"verified")
        self.assertEqual(r["items"][0]["accepted_source_ids"],["S1","S2"])
        self.assertEqual(r["items"][0]["proof_diagnostics"]["overlap"],2)
        self.assertEqual(r["model_calls"],3)
        self.assertEqual(len(json.loads(self.store.find(Target(**item()))["proof"])),2)

    def test_inadequate_subset_and_real_conflict_never_retry(self):
        for checked,reason in ((review(ids=("S1",)),"independence"),
                               (review(ids=("S1","S9"),conflict=True),"conflict_or_copy"),
                               (review(ids=()),"no_supported_source")):
            q=Mock(side_effect=[model_plan(item()),envelope(proposal()),envelope(checked)])
            search=Mock(return_value=SOURCES)
            r=Coordinator(self.store,q,search).turn("Quem criou Example?")
            self.assertEqual(r["items"][0]["reason"],reason)
            self.assertEqual(r["model_calls"],3)
            search.assert_called_once()
        self.assertEqual(self.store.db.execute("SELECT COUNT(*) FROM sinapse_v7_facts").fetchone()[0],0)

    def test_invalid_review_id_one_repair_without_research(self):
        q=Mock(side_effect=[model_plan(item()),envelope(proposal()),
                            envelope(review(ids=("S1","S9"))),envelope(review())])
        search=Mock(return_value=SOURCES)
        r=Coordinator(self.store,q,search).turn("Quem criou Example?")
        self.assertEqual(r["status"],"verified")
        self.assertEqual(r["items"][0]["proof_repair"]["initial"]["review_issue"],"unknown")
        self.assertEqual(r["items"][0]["proof_repair"]["final_reason"],"verified")
        self.assertEqual([x.args[0] for x in q.call_args_list],["interpret_facts","extract","review","review"])
        self.assertEqual(q.call_args_list[2].args[2],q.call_args_list[3].args[2])
        search.assert_called_once()

    def test_invalid_proposal_id_requires_new_extraction_and_review(self):
        q=Mock(side_effect=[model_plan(item()),envelope(proposal(ids=("S1","S9"))),
                            envelope(review(ids=("S1",))),envelope(proposal()),envelope(review())])
        search=Mock(return_value=SOURCES)
        r=Coordinator(self.store,q,search).turn("Quem criou Example?")
        self.assertEqual(r["status"],"verified")
        self.assertEqual(r["items"][0]["proof_repair"]["initial"]["proposal_issue"],"unknown")
        self.assertEqual([x.args[0] for x in q.call_args_list],["interpret_facts","extract","review","extract","review"])
        search.assert_called_once()

    def test_persistently_invalid_reference_not_saved(self):
        q=Mock(side_effect=[model_plan(item()),envelope(proposal()),
                            envelope(review(ids=("S1","S9"))),envelope(review(ids=("S1","S9")))])
        r=Coordinator(self.store,q,Mock(return_value=SOURCES)).turn("Quem criou Example?")
        self.assertEqual(r["items"][0]["reason"],"unsupported_id")
        self.assertEqual(r["model_calls"],4)
        self.assertEqual(self.store.db.execute("SELECT COUNT(*) FROM sinapse_v7_events").fetchone()[0],0)

    def test_source_schema_is_bounded_per_slot(self):
        from backend.memory.semantic_v7.engine import schema_for
        packets=[dict(slot=1,sources={"S1":{},"S2":{}}),dict(slot=2,sources={"S1":{}})]
        for stage,key in (("extract","sources"),("review","supports")):
            schema=schema_for(stage,packets)
            alternatives=schema["properties"]["items"]["items"]["anyOf"]
            self.assertEqual([v["properties"]["slot"]["const"] for v in alternatives],[1,2])
            self.assertEqual([v["properties"][key]["items"]["enum"] for v in alternatives],[["S1","S2"],["S1"]])
        with patch("backend.memory.semantic_v7.transport.guard_resources"),patch("backend.memory.semantic_v7.transport.local._count_prompt_tokens",return_value=800),patch(
                "backend.memory.semantic_v7.transport.local._post_server_json",return_value={"choices":[{"finish_reason":"stop","message":{"content":"{}"}}]}) as post:
            Qwen({"port":8081})("review","review",packets)
        self.assertEqual(post.call_args.args[2]["response_format"]["json_schema"]["schema"],schema_for("review",packets))

    def test_bound_schema_incompatible_runtime_retains_static_constraints(self):
        from backend.memory.semantic_v7.transport import local
        from copy import deepcopy
        cause=ValueError("schema")
        cause.code=400
        error=local.LocalModelError("schema unsupported")
        error.__cause__=cause
        sent=[]
        def post(port,endpoint,data):
            sent.append(deepcopy(data))
            if len(sent)==1:
                raise error
            return {"choices":[{"finish_reason":"stop","message":{"content":"{}"}}]}
        q=Qwen({"port":8081})
        packets=[dict(slot=1,sources={"S1":{}})]
        with patch("backend.memory.semantic_v7.transport.guard_resources"),patch("backend.memory.semantic_v7.transport.local._count_prompt_tokens",return_value=800),patch("backend.memory.semantic_v7.transport.local._post_server_json",side_effect=post):
            q("review","review",packets)
        self.assertNotEqual(sent[0]["response_format"]["json_schema"]["schema"],SCHEMAS["review"])
        self.assertEqual(sent[1]["response_format"]["json_schema"]["schema"],SCHEMAS["review"])
        self.assertTrue(q.constrained)
        self.assertEqual(q.static_schema_stages,{"review"})

    def test_proof_rejects_copied_same_publisher_and_invented_id(self):
        t=Target(**item())
        self.assertEqual(proof(t,proposal(ids=("S1","S9")),review(ids=("S1","S9")),SOURCES)[1],"unsupported_id")
        dup=dict(SOURCES,S2=dict(SOURCES["S1"],url="https://example.net/b",publisher="example.net"))
        self.assertEqual(proof(t,proposal(),review(),dup)[1],"independence")
        same=dict(SOURCES,S2=dict(SOURCES["S2"],publisher="example.org"))
        self.assertEqual(proof(t,proposal(),review(),same)[1],"independence")
        self.assertEqual(proof(t,proposal(value="Imaginary"),review(),SOURCES)[1],"value_absent_from_evidence")
    def test_privacy_and_unbound_url_no_search(self):
        model=Mock(return_value=json.dumps({"action":"facts","items":[dict(item(),page="https://invented.example/")]}))
        search=Mock()
        c=Coordinator(self.store,model,search)
        self.assertEqual(c.turn("Meu e-mail é x@example.invalid")["status"],"private_or_limit")
        model.assert_not_called()
        self.assertEqual(c.turn("Confira https://example.org/page")["status"],"interpretation_failed")
        search.assert_not_called()
        self.assertEqual(self.store.index(),{})
    def test_unknown_category_and_malformed_json(self):
        bad=dict(item(),category="inventada")
        search=Mock()
        c=Coordinator(self.store,Mock(return_value=model_plan(bad)),search)
        self.assertEqual(c.turn("Algo público?")["status"],"interpretation_failed")
        search.assert_not_called()
        with self.assertRaises(ValueError):
            decode('{"action":"facts","action":"chat"}')
    def test_two_items_independent_one_unverified(self):
        q=Mock(side_effect=[model_plan(item(),item("Other")),envelope(proposal(),proposal(2)),envelope(review(),review(2,conflict=True))])
        a=Coordinator(self.store,q,Mock(return_value=SOURCES)).turn("Example e Other, quem criou?")
        self.assertEqual([i["status"] for i in a["items"]],["learned","unverified"])
        self.assertEqual(self.store.db.execute("SELECT COUNT(*) FROM sinapse_v7_facts").fetchone()[0],1)
    def test_missing_batch_fact_gets_one_isolated_extraction_without_new_research(self):
        q=Mock(side_effect=[model_plan(item(),item("Other")),envelope(proposal()),
                            envelope(proposal(2)),envelope(review(),review(2))])
        search=Mock(side_effect=sources_for)
        c=Coordinator(self.store,q,search)
        r=c.turn("Example e Other, quem criou?")
        self.assertEqual(r["status"],"verified")
        self.assertEqual(search.call_count,2)
        self.assertEqual([x["slot"] for x in q.call_args_list[2].args[2]],[2])
        self.assertIn("extract_missing_slot",r["events"])

    def test_courtesy_does_not_receive_old_topics(self):
        q=Mock(return_value='{"action":"chat","reply":"De nada!"}')
        c=Coordinator(self.store,q,Mock())
        c.history=[{"user":"Quem criou Example?","assistant":"Public Author"}]
        r=c.turn("Muito obrigado!")
        self.assertEqual(r["status"],"chat")
        self.assertEqual(q.call_args.args[2]["history"],[])
        self.assertEqual(r["search_calls"],0)

    def test_typed_introduction_then_elliptical_attribute_and_pronominal_correction(self):
        # Generalized counterpart of the manual game transcript. No stored
        # answer, source or entity-specific production rule is injected.
        stages=[]
        def model(stage,prompt,data):
            stages.append(stage)
            if stage in ("interpret","interpret_facts"):
                message=data["message"]
                if "conhece" in message:
                    return semantic_plan(dict(item("Nimbo"),property="descisão"))
                if "lançado" in message or "lançamento" in message:
                    return semantic_plan(dict(item("jogo"),property="data de lançamento"))
                if "desenvolvido" in message:
                    self.assertEqual(data["asserted_roles"][0]["entity_span"],"Nimbo")
                    self.assertEqual(data["asserted_roles"][0]["asserted_value"],"Empresa Errada")
                    return semantic_plan(dict(item("Nimbo"),property="desenvolvedor"))
            if stage=="match":
                # Try to match a newly requested attribute to the generic
                # overview; the coordinator must refuse the substitution.
                overview=next((x for x in data[0]["candidates"] if x["property"]=="descrição"),None)
                return envelope(dict(slot=data[0]["slot"],id=overview["id"] if overview else None))
            if stage=="extract":
                entry=data[0];prop=entry["property"]
                if prop=="descrição":
                    self.assertEqual(entry["entity_type_hint"],"jogo")
                return envelope(proposal(value={"descrição":"jogo de aventura",
                    "data de lançamento":"2020","desenvolvedor":"Estúdio Certo"}[prop]))
            if stage=="review":
                return envelope(review())
            if stage=="classify":
                return envelope(dict(slot=data[0]["slot"],source="S1",kind="jogo eletrônico",path="entretenimento/jogos_eletronicos"))
            raise AssertionError(stage)
        def search(t):
            if t.property=="descrição":
                self.assertIn("jogo",t.query())
                texts=("Nimbo é um jogo de aventura publicado em 2020.","O jogo de aventura Nimbo explora mundos.")
            elif t.property=="data de lançamento":
                texts=("Nimbo foi lançado em 2020.","O jogo Nimbo chegou ao público em 2020.")
            else:
                self.assertEqual(t.subject,"Nimbo")
                self.assertEqual(t.claim,"Empresa Errada")
                texts=("Nimbo foi desenvolvido pelo Estúdio Certo.","O Estúdio Certo desenvolveu Nimbo.")
            return {key:dict(SOURCES[key],text=text,title="Fonte sobre Nimbo") for key,text in zip(SOURCES,texts)}
        c=Coordinator(self.store,Mock(side_effect=model),Mock(side_effect=search))
        first=c.turn("Você conhece o jogo Nimbo?")
        self.assertEqual(first["items"][0]["property"],"descrição")
        self.assertEqual(first["items"][0]["status"],"learned")
        self.assertNotIn("https://",first["answer"])
        self.assertEqual(first["items"][0]["sources"][0]["title"],"Fonte sobre Nimbo")
        second=c.turn("E quando foi lançado?")
        self.assertEqual(second["items"][0]["subject"],"Nimbo")
        self.assertEqual(second["items"][0]["property"],"data de lançamento")
        self.assertEqual(second["items"][0]["value"],"2020")
        self.assertIn("elliptical_subject_bound",second["events"])
        self.assertIn("unrelated_overview_match_rejected",second["events"])
        third=c.turn("Acredito que ele foi desenvolvido pela Empresa Errada.")
        self.assertEqual(third["items"][0]["subject"],"Nimbo")
        self.assertEqual(third["items"][0]["value"],"Estúdio Certo")
        self.assertNotIn("Empresa Errada",third["answer"])
        self.assertEqual(c.search.call_count,3)

    def test_typed_search_alternative_preserves_entity_phrase_type_and_excludes_claim(self):
        from backend.memory.semantic_v7.transport import alternative_query
        t=Target(**dict(item("Vento Azul",claim="Resposta falsa"),property="autor"),terms=("romance",))
        self.assertIn("romance",t.query())
        query=alternative_query(t)
        self.assertIn('"Vento Azul"',query)
        self.assertIn("romance",query)
        self.assertIn("author",query)
        self.assertNotIn("Resposta falsa",query)

    def test_presentation_cards_keep_accepted_sources_for_each_fact(self):
        from backend.memory.semantic_v7.integration import metadata
        def source(i,official=False):
            return dict(id=f"S{i}",url=f"https://example.com/{i}",title=f"Fonte {i}",official=official)
        result=dict(status="verified",search_requests=2,items=[
            dict(status="learned",accepted_source_ids=["S1","S2","S3"],sources=[source(1),source(2,True),source(3),source(4)]),
            dict(status="learned",accepted_source_ids=["S5","S6"],sources=[source(5),source(6)])])
        report=metadata(result)
        self.assertEqual([s["title"] for s in report["sources"]],["Fonte 2","Fonte 1","Fonte 5","Fonte 6"])
        self.assertEqual(report["sources"][0]["source_role"],"official_entity_domain")
        self.assertEqual(report["semantic_v7"]["items"][0]["accepted_source_ids"],["S1","S2","S3"])

    def test_typed_overview_does_not_accept_alternate_entity_title(self):
        from backend.memory.semantic_v7.engine import usable_value, literal_type_hint, definite_followup
        t=Target(**dict(item("Vento"),property="descrição"),terms=("cidade",))
        self.assertEqual(literal_type_hint("Você conhece a cidade de Vento?","Vento"),"cidade")
        self.assertFalse(usable_value(t,"Protocolo de Vento"))
        self.assertTrue(usable_value(t,"cidade localizada no litoral"))
        prior=[dict(subject="Vento",scope="",property="descrição")]
        history=[{"user":"Você conhece a cidade de Vento?","assistant":"cidade localizada no litoral"}]
        self.assertTrue(definite_followup("qual a população da cidade?",prior,history))
        self.assertFalse(definite_followup("E quando foi lançado novo jogo?",prior,history))

    def test_literal_alternate_title_restores_single_identity_and_recovers_after_restart(self):
        title="Vento Azul (Vento Blue)"
        search=Mock(return_value={k:dict(v,text=text) for (k,v),text in zip(SOURCES.items(),[
            "Vento Azul is an adventure game set in a mountain village.",
            "O jogo Vento Blue é um jogo de aventura em uma vila."])})
        q=Mock(side_effect=[model_plan(dict(item("Vento Azul"),scope="Vento Blue",property="descrição")),
            envelope(proposal(value="jogo de aventura")),envelope(dict(review(),grounded=["S1","S2"]))])
        c=Coordinator(self.store,q,search)
        r=c.turn("Você conhece o jogo "+title+"?")
        self.assertEqual(r["items"][0]["status"],"learned")
        self.assertEqual(r["items"][0]["subject"],title)
        self.assertEqual(r["items"][0]["scope"],"")
        self.assertEqual(q.call_args_list[1].args[0],"extract")
        self.assertNotIn("entity_type_hint",q.call_args_list[1].args[2][0])
        event=r["items"][0]["event_id"]
        newer=Store(self.path);self.addCleanup(newer.close)
        offline=Coordinator(newer,Mock(side_effect=AssertionError("no inference")),
                            Mock(side_effect=AssertionError("no search")),False)
        r=offline.turn("Fale sobre o jogo "+title+".")
        self.assertEqual(r["items"][0]["event_id"],event)
        self.assertEqual(r["items"][0]["status"],"local")
        self.assertIn("literal_title_read",r["events"])
        self.assertEqual(r["model_calls"],0)
        self.assertEqual(newer.db.execute("SELECT count(*) FROM sinapse_v7_events").fetchone()[0],1)

    def test_intro_does_not_merge_numbered_versions_or_distinct_scopes(self):
        from backend.memory.semantic_v7.engine import normalize_intro_alias
        t=Target(**dict(item("Vento Azul 2"),scope="Vento Azul 3",property="descrição"))
        self.assertEqual(normalize_intro_alias(t,"Fale sobre o jogo Vento Azul 2 (Vento Azul 3)."),t)
        t=Target(**dict(item("Vento Azul"),scope="Estúdio Norte",property="descrição"))
        self.assertEqual(normalize_intro_alias(t,"Fale sobre o jogo Vento Azul (Vento Blue)."),t)

    def test_typed_fale_sobre_cannot_escape_to_unverified_chat(self):
        q=Mock(return_value=json.dumps(dict(action="chat",reply="Autor inventado.")))
        search=Mock()
        r=Coordinator(self.store,q,search,False).turn("Fale sobre o romance Vento Azul.")
        self.assertEqual(r["status"],"interpretation_failed")
        self.assertNotIn("Autor inventado",r["answer"])
        self.assertTrue(all(c.args[0]=="interpret_facts" for c in q.call_args_list))
        search.assert_not_called()

    def test_assertion_value_cannot_be_interpreted_as_entity(self):
        wrong=model_plan(item("Uma Empresa"),dict(item("Vento"),category="geografia",
                         subcategory="paises",property="sede"))
        right=model_plan(dict(item("Nimbo"),property="fabricante"),
                         dict(item("Vento"),category="geografia",subcategory="paises",property="sede"))
        q=Mock(side_effect=[wrong,right])
        search=Mock()
        r=Coordinator(self.store,q,search,False).turn(
            "O dispositivo Nimbo foi fabricado por Uma Empresa e a sede do grupo Vento é Outra Cidade. Confira esses fatos.")
        self.assertEqual([x["subject"] for x in r["items"]],["Nimbo","Vento"])
        self.assertIn("plan_rejected:asserted_entity_missing",r["events"])
        self.assertEqual(q.call_args_list[0].args[0],"interpret_facts")
        self.assertEqual(q.call_args_list[0].args[2]["asserted_roles"],
                         [{"entity_span":"O dispositivo Nimbo","asserted_value":"Uma Empresa","predicate":"fabricado"},
                          {"entity_span":"a sede do grupo Vento","asserted_value":"Outra Cidade","predicate":"é"}])
        search.assert_not_called()

    def test_fact_question_cannot_escape_as_chat_with_history(self):
        q=Mock(side_effect=['{"action":"chat","reply":"Conversa não pertinente."}',
                            model_plan(dict(item("Horizonte"),property="capital"))])
        c=Coordinator(self.store,q,Mock(),False)
        c.history=[{"user":"Estamos falando de Neblina.","assistant":"Certo!"}]
        r=c.turn("Agora quero saber qual é a capital de Horizonte.")
        self.assertEqual(r["status"],"partial")
        self.assertEqual(r["items"][0]["subject"],"Horizonte")
        self.assertEqual([x.args[0] for x in q.call_args_list],["interpret_facts","interpret_facts"])

    def test_named_correction_without_memory_does_not_inherit_other_subject(self):
        q=Mock(return_value=model_plan(item("Nimbo",review=True),item("Vento",review=True)))
        c=Coordinator(self.store,q,Mock(),False)
        c.history=[{"user":"Quem criou Nimbo e Vento?","assistant":"[resposta factual]"}]
        r=c.turn("Você errou sobre Nimbo. O nome correto é Outra Pessoa. Verifique novamente.")
        self.assertEqual([x["subject"] for x in r["items"]],["Nimbo"])
        self.assertTrue(r["items"][0]["review"])
        self.assertEqual(q.call_args.args[2]["history"],[{"user":"Quem criou Nimbo e Vento?","assistant":"[resposta anterior omitida]"}])
        self.assertNotIn("asserted_roles",q.call_args.args[2])

    def test_generic_review_reuses_prior_relation_without_other_subject(self):
        q=Mock(return_value=model_plan(dict(item("Nimbo",review=True),property="verificação")))
        c=Coordinator(self.store,q,Mock(),False)
        c.last_targets=[{"subject":"Nimbo","scope":"","property":"fabricante"},
                        {"subject":"Vento","scope":"","property":"capital"}]
        r=c.turn("Você errou sobre Nimbo. Confira novamente.")
        self.assertEqual([(x["subject"],x["property"]) for x in r["items"]],[("Nimbo","fabricante")])
        self.assertEqual(r["model_calls"],1)

    def test_identity_does_not_strip_proper_names_or_change_attribute(self):
        q=Mock(side_effect=[model_plan(dict(item("Rio de Janeiro"),property="descrição")),
                            model_plan(dict(item("São Paulo"),property="descrição"))])
        c=Coordinator(self.store,q,Mock(),False)
        r=c.turn("O Rio de Janeiro é bonito.")
        self.assertEqual(r["items"][0]["subject"],"Rio de Janeiro")
        r=c.turn("A cidade de São Paulo é bonita.")
        self.assertEqual((r["items"][0]["subject"],r["items"][0]["property"]),("São Paulo","descrição"))

    def test_assertion_does_not_overwrite_wrong_relation_selected_from_memory(self):
        self.store.save(Target(**dict(item("Vento"),property="população")),"Valor anterior",list(SOURCES.values()))
        q=Mock(side_effect=['{"mode":"review","ids":[1]}',
            model_plan(dict(item("Vento"),property="capital")),
            '{"items":[{"slot":1,"id":null}]}'])
        c=Coordinator(self.store,q,Mock(),False)
        r=c.turn("A capital do país Vento é Outra Cidade.")
        self.assertIn("selection_rejected",r["events"])
        self.assertEqual(r["items"][0]["property"],"capital")
        self.assertEqual(self.store.db.execute("SELECT property,value FROM sinapse_v7_facts").fetchone()[:],("população","Valor anterior"))

    def test_referenced_question_uses_fact_schema_and_context(self):
        q=Mock(return_value=model_plan(dict(item("Praia Nimbo"),property="município")))
        c=Coordinator(self.store,q,Mock(),False)
        c.history=[{"user":"Quero conhecer a Praia Nimbo.","assistant":"Claro!"}]
        r=c.turn("Ela fica em qual município?")
        self.assertEqual(r["items"][0]["subject"],"Praia Nimbo")
        self.assertEqual(q.call_args.args[0],"interpret_facts")

    def test_bare_correction_uses_last_subject_not_generic_name(self):
        q=Mock(return_value=model_plan(item("Nimbo",review=True)))
        c=Coordinator(self.store,q,Mock(),False)
        c.history=[{"user":"Quem criou Nimbo?","assistant":"[resposta factual]"}]
        c.last_targets=[{"subject":"Nimbo","property":"criador","scope":""}]
        r=c.turn("Você errou. O nome correto é Outra Pessoa.")
        self.assertEqual(r["items"][0]["subject"],"Nimbo")
        self.assertTrue(r["items"][0]["review"])
        self.assertNotIn("asserted_roles",q.call_args.args[2])

    def test_conversational_request_not_forced_into_facts(self):
        q=Mock(return_value='{"action":"chat","reply":"Claro! Qual é sua cidade?"}')
        c=Coordinator(self.store,q,Mock())
        for s in ("Quero passear, mas não sei onde. Pode me ajudar?",
                  "Meu projeto é Atlas.", "Qual praia você recomenda?"):
            r=c.turn(s)
            self.assertEqual(r["status"],"chat")
            self.assertEqual(q.call_args.args[0],"interpret")
            self.assertEqual(r["search_calls"],0)

    def test_excerpts_do_not_bridge_private_passage(self):
        text=select_text("Example was created by Public Author. Meu e-mail é x@example.invalid. It is software.","Example criador")
        self.assertNotIn("example.invalid",text)
        self.assertNotIn("It is software",text)

    def test_empty_factual_plan_recovers_with_bounded_retry(self):
        search=Mock(side_effect=sources_for)
        q=Mock(side_effect=['{"action":"facts","items":[]}',
            model_plan(item(),item("Other")),envelope(proposal(),proposal(2)),
            envelope(review(),review(2))])
        a=Coordinator(self.store,q,search).turn("Quem criou Example e Other?")
        self.assertIn("plan_rejected:fact_items_count",a["events"])
        self.assertEqual(a["interpretations"][0]["item_count"],0)
        self.assertEqual(search.call_count,2)
        self.assertEqual([i["status"] for i in a["items"]],["learned","learned"])

    def test_omission_detected_before_any_search(self):
        q=Mock(side_effect=[model_plan(item()),
            model_plan(item(),item("Other")),envelope(proposal(),proposal(2)),envelope(review(),review(2))])
        a=Coordinator(self.store,q,Mock(return_value=SOURCES)).turn("Quem criou Example e Other?")
        self.assertIn("plan_rejected:missing_named_target",a["events"])
        self.assertEqual(len(a["items"]),2)
        self.assertEqual(a["model_calls"],4)

    def test_persistent_partial_coverage_never_claims_success(self):
        t=Target(**item())
        self.store.save(t,"Public Author",list(SOURCES.values()))
        q=Mock(side_effect=['{"mode":"read","ids":[1]}',
                            model_plan(item(ref=1)),model_plan(item(ref=1))])
        search=Mock()
        a=Coordinator(self.store,q,search,False).turn("Quem criou Example e Other?")
        self.assertEqual(a["status"],"interpretation_failed")
        search.assert_not_called()
        self.assertEqual(a["model_calls"],3)

    def test_social_variant_no_research_no_write(self):
        s=Mock()
        c=Coordinator(self.store,Mock(return_value='{"action":"chat","reply":"De nada!"}'),s)
        a=c.turn("Obrigado!")
        self.assertEqual(a["status"],"chat")
        self.assertEqual(a["answer"],"De nada!")
        self.assertEqual(self.store.index(),{})
        s.assert_not_called()

    def test_gratitude_with_request_keeps_fact_route(self):
        from backend.memory.semantic_v7.engine import gratitude_only
        for text in ("Obrigado pela ajuda!","Muito obrigada pelas informações.",
                     "Valeu pela explicação!", "Agradeço pela sua atenção."):
            self.assertTrue(gratitude_only(text),text)
        for text in ("Obrigado pela ajuda! Quem criou Example?",
                     "Valeu, agora pesquise sobre Example.","Obrigado pela ajuda, mas você errou."):
            self.assertFalse(gratitude_only(text),text)
        q=Mock(side_effect=[model_plan(item()),envelope(proposal()),envelope(review())])
        search=Mock(return_value=SOURCES)
        r=Coordinator(self.store,q,search).turn("Obrigado pela ajuda! Quem criou Example?")
        self.assertEqual(r["items"][0]["status"],"learned")
        search.assert_called_once()

    def test_article_scope_plain_article_vs_explicit_identifier(self):
        from backend.memory.semantic_v7.engine import article_scope_grounded
        for scope,text in (("A","A capital de Nimbo é Aurora."),
                           ("o","O autor de Nimbo é Autor Público."),
                           ("uma","Uma invenção foi feita por Autor Público.")):
            self.assertFalse(article_scope_grounded(scope,text))
        for scope,text in (("A","Qual a ordem de Nimbo no grupo A?"),
                           ("a","Nimbo na versão (a) foi criado por Autor Público."),
                           ("O","Quem escreveu Nimbo da série O?")):
            self.assertTrue(article_scope_grounded(scope,text))
        t=Target(**dict(item(),scope="A"))
        self.store.save(t,"Public Author",list(SOURCES.values()))
        # Do not conflate a bad historical key with an unscoped identity;
        # no migration or deletion, and no output that claims a false match.
        q=Mock(return_value=model_plan(dict(item(),scope="A")))
        offline=Coordinator(self.store,q,Mock(side_effect=AssertionError("no web")),False)
        r=offline.turn("Quem criou Example?")
        self.assertEqual(r["items"][0]["scope"],"")
        self.assertEqual(r["items"][0]["status"],"offline")
        self.assertIn("article_scope_record_ignored",r["events"])
        self.assertEqual(self.store.find(t)["value"],"Public Author")
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM sinapse_v7_events").fetchone()[0],1)
        # Explicit identification remains usable, with the same stored event.
        q=Mock(return_value='{"mode":"read","ids":[1]}')
        r=Coordinator(self.store,q,Mock(),False).turn("Quem criou Example no grupo A?")
        self.assertEqual(r["items"][0]["scope"],"A")
        self.assertEqual(r["items"][0]["status"],"local")
        self.assertEqual(r["items"][0]["event_id"],1)

    def test_discourse_prefix_keeps_fact_route_and_discards_old_subject(self):
        q=Mock(side_effect=['{"action":"clarify","reply":"A capital é Canberra."}',
                            model_plan(dict(item("Austrália"),property="capital",
                                            category="geografia",subcategory="paises"))])
        c=Coordinator(self.store,q,Mock(),False)
        c.history=[{"user":"Quem criou Python?","assistant":"[resposta factual]"}]
        c.last_targets=[{"subject":"Python","scope":"","property":"criador"}]
        r=c.turn("Mudando de assunto, qual é a capital da Austrália?")
        self.assertEqual(r["items"][0]["subject"],"Austrália")
        self.assertEqual([x.args[0] for x in q.call_args_list],["interpret_facts","interpret_facts"])
        self.assertEqual(q.call_args_list[0].args[2]["history"],[])
        self.assertEqual(q.call_args_list[0].args[2]["last_targets"],[])

    def test_verified_evidence_repairs_classification(self):
        wrong=dict(item("Nimbo"),category="educacao",subcategory="gramatica")
        sources={"S1":dict(SOURCES["S1"],official=True,
            text="Nimbo is a programming language created by Public Author.")}
        checked=dict(review(ids=("S1",)),classification=dict(category="tecnologia",
            subcategory="programacao",source="S1",anchor="Nimbo is a programming language"))
        q=Mock(side_effect=[model_plan(wrong),envelope(proposal(ids=("S1",))),envelope(checked)])
        r=Coordinator(self.store,q,Mock(return_value=sources)).turn("Quem criou a linguagem Nimbo?")
        self.assertIn("classification_corrected",r["events"])
        self.assertEqual((r["items"][0]["category"],r["items"][0]["subcategory"]),("tecnologia","programacao"))
        self.assertEqual(self.store.db.execute("SELECT category,subcategory FROM sinapse_v7_facts").fetchone()[:],
                         ("tecnologia","programacao"))

    def test_classification_prefers_proven_context_and_keeps_only_accepted_sources(self):
        from backend.memory.semantic_v7.engine import classification_sources, classify_result, schema_for
        t=Target(**dict(item("Horizonte"),scope="romance",property="autor"))
        proven="O romance Horizonte é de Public Author."
        full=proven+" A adaptação para televisão recebeu vários prêmios."
        sources={"S1":dict(SOURCES["S1"],text=full),
                 "S2":dict(SOURCES["S2"],text="O romance Horizonte foi escrito por Public Author."),
                 "S3":dict(SOURCES["S2"],url="https://example.net/rejected",text="Horizonte é um filme.")}
        verified=[dict(sources["S1"],anchor=proven),dict(sources["S2"],anchor="Public Author")]
        packet=classification_sources(t,sources,verified)
        self.assertEqual(packet,{"S1":{"text":proven},"S2":{"text":sources["S2"]["text"]}})
        schema=schema_for("classify",[dict(slot=2,sources=packet)])
        props=schema["properties"]["items"]["items"]["properties"]
        self.assertEqual(list(props),["slot","source","kind","path"])
        self.assertEqual(props["source"]["enum"],["S1","S2",""])
        valid=dict(slot=2,source="S1",kind="obra literária",path="educacao/literatura")
        self.assertEqual(classify_result(valid,packet),("educacao","literatura"))
        self.assertIsNone(classify_result(dict(valid,kind=""),packet))
        self.assertIsNone(classify_result(dict(valid,source="S3"),packet))
        self.assertIsNone(classify_result(dict(valid,kind="Literatura",path="entretenimento/filmes_series"),packet))
        self.assertIsNone(classify_result(dict(valid,kind="país",path="geografia/cidades"),packet))
        self.assertEqual(classify_result(dict(valid,kind="país",path="geografia/paises"),packet),
                         ("geografia","paises"))

    def test_isolated_classification_rejects_other_slot_and_retries_only_failure(self):
        targets=[item("Nimbo"),item("Orbe")]
        packets=[]
        def model(stage,prompt,data):
            if stage in ("interpret","interpret_facts"):
                return semantic_plan(*targets)
            if stage=="extract":
                return envelope(proposal(1),proposal(2))
            if stage=="review":
                return envelope(review(1),review(2))
            if stage=="classify":
                self.assertEqual(len(data),1)
                entry=data[0]
                slot=entry["slot"]
                packets.append(slot)
                self.assertIn(entry["subject"],entry["sources"]["S1"]["text"])
                other=targets[1 if slot==1 else 0]["subject"]
                self.assertNotIn(other,json.dumps(data))
                if packets==[1]:
                    # The first response points at the other fact: reject it,
                    # without preventing that fact's own classification.
                    return envelope(dict(slot=2,kind="tipo de entidade",path="educacao/literatura",source="S1"))
                return envelope(dict(slot=slot,kind="tipo de entidade",path="tecnologia/software" if slot==1
                                     else "educacao/literatura",source="S1"))
            raise AssertionError(stage)
        r=Coordinator(self.store,Mock(side_effect=model),Mock(side_effect=sources_for)).turn(
            "Quem criou Nimbo e Orbe?")
        self.assertEqual(packets,[1,2,1])
        self.assertIn("classification_output_rejected",r["events"])
        self.assertEqual(r["status"],"verified")
        self.assertEqual([(i["category"],i["subcategory"]) for i in r["items"]],
                         [("tecnologia","software"),("educacao","literatura")])
        self.assertEqual(r["search_calls"],2)
        self.assertEqual(r["model_calls"],6)

    def test_unclassifiable_verified_fact_not_saved_in_wrong_category(self):
        q=Mock(side_effect=[semantic_plan(item("Nimbo")),envelope(proposal()),
            envelope(review()),
            envelope(classification(1,"inventada/pasta","Nimbo was designed")),
            envelope(classification(1,"tecnologia/software","trecho inventado"))])
        c=Coordinator(self.store,q,Mock(side_effect=sources_for))
        r=c.turn("Quem criou Nimbo?")
        self.assertEqual(r["items"][0]["status"],"verified_unclassified")
        self.assertIn("Public Author",r["answer"])
        self.assertEqual(self.store.db.execute("SELECT COUNT(*) FROM sinapse_v7_facts").fetchone()[0],0)
        self.assertEqual(r["search_calls"],1)
        self.assertEqual(r["events"].count("classify"),2)

    def test_inconsistent_legacy_category_does_not_block_semantic_plan(self):
        wrong=dict(item("Nimbo"),category="geografia",subcategory="programacao")
        q=Mock(side_effect=[model_plan(wrong),envelope(proposal()),envelope(review()),
            envelope(classification(1,"tecnologia/software","Nimbo was designed"))])
        r=Coordinator(self.store,q,Mock(side_effect=sources_for)).turn("Quem criou Nimbo?")
        self.assertEqual(r["status"],"verified")
        self.assertEqual(r["items"][0]["category"],"tecnologia")
        self.assertEqual(r["events"].count("classify"),1)

    def test_store_refuses_uncategorized_fact(self):
        with self.assertRaises(ValueError):
            self.store.save(Target(**dict(item(),category="",subcategory="")),"Public Author",list(SOURCES.values()))
        self.assertEqual(self.store.db.execute("SELECT COUNT(*) FROM sinapse_v7_events").fetchone()[0],0)

    def test_classification_cannot_be_based_on_invented_anchor_or_invalid_category(self):
        from backend.memory.semantic_v7.engine import verified_location
        t=Target(**item("Nimbo"))
        selected=[SOURCES["S1"]]
        for anchor,cat in (("invented text","educacao"),("Example was designed","inventada")):
            checked=dict(review(ids=("S1",)),classification=dict(category=cat,
                subcategory="gramatica",source="S1",anchor=anchor))
            self.assertEqual(verified_location(t,checked,selected,SOURCES,None),("tecnologia","software"))

    def test_restricted_research_fallback_and_budget(self):
        t=Target(**item("Python"))
        rejected={"results":[{"url":"https://awari.com.br/pagina","content":"Python was created by someone."}]}
        accepted={"results":[{"url":"https://docs.python.org/3/license.html",
                              "content":"Python was created by Guido van Rossum."}]}
        search=Tavily("fake-test")
        with patch("backend.memory.semantic_v7.transport.p._request_json",side_effect=[rejected,accepted]) as request:
            sources=search(t)
        self.assertEqual(search.calls,2)
        self.assertTrue(sources["S1"]["official"])
        self.assertEqual(search.last_diagnostics["attempts"],["restricted","restricted_alternative"])
        for call in request.call_args_list:
            payload=call.kwargs["payload"]
            self.assertIn("python.org",payload["include_domains"])
            self.assertIn("pt.wikipedia.org",payload["include_domains"])
            self.assertIn("en.wikipedia.org",payload["include_domains"])
            self.assertNotIn("awari.com.br",payload["include_domains"])
            self.assertEqual(payload["search_depth"],"basic")
            self.assertNotIn("Guido",payload["query"])
        search.calls=6
        with patch("backend.memory.semantic_v7.transport.p._request_json") as request:
            with self.assertRaisesRegex(ValueError,"search_budget"):
                search(t)
            request.assert_not_called()

    def test_normalized_property_and_search_diagnostics(self):
        t=Target(**dict(item(),property="public_creator"))
        self.assertEqual(t.query(),"Example public creator")
        payload={"results":[
            {"url":"https://untrusted.invalid/article","content":"Example was created by Public Author."},
            {"url":"https://www.britannica.com/topic/example","content":"",
             "raw_content":"Example was created by Public Author. Its history is recorded in public sources."},
            {"url":"https://pt.wikipedia.org/wiki/Example","content":"Public Author founded Example in a public project."},
            {"url":"https://pt.wikipedia.org/wiki/Other?bad=1","content":"invalid link"}]}
        search=Tavily("fake-test")
        with patch("backend.memory.semantic_v7.transport.p._request_json",return_value=payload) as request:
            sources=search(t)
        self.assertEqual(len(sources),2)
        self.assertEqual(search.last_diagnostics["returned"],4)
        self.assertEqual(search.last_diagnostics["rejected"]["publisher_not_approved"],1)
        self.assertEqual(search.last_diagnostics["rejected"]["invalid_or_private_url"],1)
        self.assertIn("britannica.com",request.call_args.kwargs["payload"]["include_domains"])
        self.assertEqual(request.call_args.kwargs["payload"]["include_raw_content"],"markdown")

    def test_constrained_transport_and_token_budget(self):
        q=Qwen({"port":8081})
        with patch("backend.memory.semantic_v7.transport.guard_resources"), patch("backend.memory.semantic_v7.transport.local._count_prompt_tokens",return_value=800), patch(
              "backend.memory.semantic_v7.transport.local._post_server_json",return_value={"choices":[{"finish_reason":"stop",
              "message":{"content":'{"action":"chat","reply":"Olá!"}'}}]}) as post:
            q("interpret","prompt",{"message":"Olá"})
        payload=post.call_args.args[2]
        self.assertEqual(payload["response_format"]["json_schema"]["schema"],SCHEMAS["interpret"])
        self.assertEqual(SCHEMAS["interpret"]["anyOf"][0]["properties"]["items"]["minItems"],1)
        self.assertLessEqual(payload["max_tokens"]+800+160,4096)

    def test_translated_value_requires_literal_anchors_and_review(self):
        t=Target(**item())
        translated=dict(SOURCES,S1=dict(SOURCES["S1"],text="Example was created by The Public Writer."),
            S2=dict(SOURCES["S2"],text="The Public Writer designed Example in a community project."))
        candidate=dict(proposal(value="O Escritor Público"),anchors=[
            {"id":"S1","text":"The Public Writer"},{"id":"S2","text":"The Public Writer"}])
        self.assertEqual(proof(t,candidate,review(),translated)[1],"verified")
        self.assertEqual(proof(t,dict(candidate,anchors=candidate["anchors"][:1]),review(),translated)[1],"value_absent_from_evidence")
        self.assertEqual(proof(t,dict(candidate,anchors=[{"id":"S1","text":"Invented"}]),review(),translated)[1],"invalid_anchor")
        self.assertEqual(proof(t,candidate,review(conflict=True),translated)[1],"conflict_or_copy")

    def test_source_binding_and_no_previous_urls(self):
        official={"S1":dict(SOURCES["S1"],official=True)}
        q=Mock(side_effect=[model_plan(item()),envelope(proposal(ids=("S1",))),envelope(review(ids=("S1",))),
                            model_plan(item("Other")),envelope(proposal(ids=("S1",))),envelope(review(ids=("S1",)))])
        search=Mock(return_value=official)
        c=Coordinator(self.store,q,search)
        a=c.turn("Quem criou Example? [fonte](https://example.org/a)")
        self.assertEqual(a["status"],"verified")
        self.assertEqual(search.call_args.args[0].page,"https://example.org/a")
        c.turn("Quem criou Other?")
        self.assertEqual(search.call_args.args[0].page,"")
        self.assertNotIn("https://",json.dumps(q.call_args_list[3].args[2]))
        self.assertNotIn("index",q.call_args_list[3].args[2])
    def test_paraphrase_uses_canonical_record_and_no_search(self):
        original=Target(**item())
        self.store.save(original,"Public Author",list(SOURCES.values()))
        q=Mock(side_effect=['{"mode":"other","ids":[]}',model_plan(dict(item(),property="desenvolvedor")),
                            envelope({"slot":1,"id":1})])
        s=Mock()
        a=Coordinator(self.store,q,s,False).turn("Quem desenvolveu Example?")
        self.assertEqual(a["status"],"verified")
        self.assertEqual(a["items"][0]["property"],"criador")
        self.assertEqual(a["items"][0]["value"],"Public Author")
        s.assert_not_called()
        self.assertEqual(len(self.store.index()),1)
    def test_inconclusive_correction_keeps_previous_verified_event(self):
        original=Target(**item())
        self.store.save(original,"Public Author",list(SOURCES.values()))
        q=Mock(side_effect=['{"mode":"review","ids":[1]}'])
        c=Coordinator(self.store,q,Mock(return_value={}))
        a=c.turn("Verifique novamente Example")
        self.assertEqual(a["status"],"partial")
        self.assertFalse(self.store.is_contested(original))
        self.assertEqual(a["items"][0]["status"],"retained")
        self.assertEqual(a["items"][0]["event_id"],1)
        c=Coordinator(self.store,Mock(return_value='{"mode":"read","ids":[1]}'),Mock(),False)
        self.assertEqual(c.turn("Quem criou Example?")["items"][0]["status"],"local")
        self.assertEqual(self.store.find(original)["value"],"Public Author")
    def test_partial_independence_review_keeps_verified_event_and_does_not_refresh(self):
        original=Target(**item())
        self.store.save(original,"Public Author",list(SOURCES.values()))
        before=self.store.find(original)
        q=Mock(side_effect=['{"mode":"review","ids":[1]}',envelope(proposal()),
                            envelope(review(ids=("S1",)))])
        search=Mock(return_value=SOURCES)
        a=Coordinator(self.store,q,search).turn("Você errou sobre Example. Verifique novamente.")
        result=a["items"][0]
        self.assertEqual((result["status"],result["reason"]),("retained","independence"))
        self.assertEqual(a["status"],"partial")
        self.assertEqual(result["event_id"],before["event_id"])
        self.assertEqual(self.store.find(original),before)
        self.assertFalse(self.store.is_contested(original))
        self.assertEqual(q.call_count,3)
        search.assert_called_once()
        other=Store(self.path)
        self.addCleanup(other.close)
        deny=Mock(side_effect=AssertionError("no web"))
        recalled=Coordinator(other,Mock(return_value='{"mode":"read","ids":[1]}'),deny,False).turn("Quem criou Example?")
        self.assertEqual(recalled["items"][0]["value"],"Public Author")
        self.assertEqual(recalled["retrieval"]["used_event_ids"],[before["event_id"]])
        deny.assert_not_called()

    def test_inconclusive_review_does_not_return_expired_or_previously_contested_fact(self):
        original=Target(**item())
        self.store.save(original,"Public Author",list(SOURCES.values()))
        for expired in (True,False):
            if not expired:
                self.store.contest(original)
            q=Mock(return_value=model_plan(item(review=True)))
            with patch("backend.memory.semantic_v7.engine.fresh",return_value=not expired):
                a=Coordinator(self.store,q,Mock(return_value={})).turn("Verifique Example")
            self.assertNotEqual(a["items"][0]["status"],"retained")
            self.assertNotIn("Public Author",a["answer"])

    def test_offline_contestation_does_not_poison_valid_record(self):
        original=Target(**item())
        self.store.save(original,"Public Author",list(SOURCES.values()))
        deny=Mock(side_effect=AssertionError("no web"))
        a=Coordinator(self.store,Mock(return_value='{"mode":"review","ids":[1]}'),deny,False).turn("Verifique Example")
        self.assertEqual(a["items"][0]["status"],"retained")
        self.assertFalse(self.store.is_contested(original))
        self.assertEqual(a["search_calls"],0)
        deny.assert_not_called()

    def test_extra_target_rejected_before_search(self):
        q=Mock(side_effect=[model_plan(item(),item("Other")),
                            model_plan(item()),envelope(proposal()),envelope(review())])
        s=Mock(return_value=SOURCES)
        a=Coordinator(self.store,q,s).turn("Quem criou Example?")
        self.assertEqual(a["status"],"verified")
        self.assertEqual(len(a["items"]),1)
        s.assert_called_once()
    def test_multiple_explicit_sources_bound_to_single_target(self):
        q=Mock(side_effect=[model_plan(item()),envelope(proposal()),envelope(review())])
        s=Mock(return_value=SOURCES)
        a=Coordinator(self.store,q,s).turn("Confirme Example em https://example.org/a e https://example.net/b")
        self.assertEqual(a["status"],"verified")
        self.assertEqual(s.call_args.args[0].pages,("https://example.org/a","https://example.net/b"))
    def test_correction_updates_record_and_unblocks(self):
        original=Target(**item())
        self.store.save(original,"Public Author",list(SOURCES.values()))
        sources={k:dict(v,text=v["text"].replace("Public Author","New Author")) for k,v in SOURCES.items()}
        q=Mock(side_effect=['{"mode":"review","ids":[1]}',envelope(proposal(value="New Author")),envelope(review())])
        a=Coordinator(self.store,q,Mock(return_value=sources)).turn("Você errou, reveja Example.")
        self.assertEqual(a["items"][0]["status"],"updated")
        self.assertEqual(self.store.find(original)["value"],"New Author")
        self.assertFalse(self.store.is_contested(original))
        self.assertEqual(self.store.db.execute("SELECT COUNT(*) FROM sinapse_v7_events").fetchone()[0],2)

    def test_hardware_guard_does_not_continue_under_hard_floor(self):
        with patch("backend.memory.semantic_v7.transport.get_system_resources",return_value={"memory":{"available_mb":1000},"gpu":None}):
            with self.assertRaisesRegex(ValueError,"low_ram_stop"):
                guard_resources()
        with patch("backend.memory.semantic_v7.transport.get_system_resources",return_value={"memory":{"available_mb":4000},"gpu":{"memory_free_mb":200}}):
            with self.assertRaisesRegex(ValueError,"low_vram_stop"):
                guard_resources()

if __name__=="__main__":
    unittest.main()
