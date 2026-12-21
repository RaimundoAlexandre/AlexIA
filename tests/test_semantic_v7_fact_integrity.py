"""Reject nonanswers and recover explicit scope without weakening evidence."""
import json
import sqlite3
import unittest
from dataclasses import replace
from datetime import datetime, timezone
from unittest.mock import Mock, patch

from backend.memory.semantic_v7.engine import (
    Coordinator, Store, Target, informative_value, proof, restore_explicit_scope, schema_for, SCHEMAS,
)
from backend.memory.semantic_v7.transport import Tavily
from scripts.validate_semantic_integration import attribute_fixture_passes
from test_semantic_v7_engine import numbered_mock
from test_semantic_v7_engine import attribute, item, semantic_plan, proposal, review, envelope


class FactIntegrityTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:");self.addCleanup(self.db.close)
        self.store=Store(self.db)
        self.t=replace(Target(**item("Nimbo")),scope="Horizonte Azul (Horizonte Blue)",
                       property="personalidade",category="entretenimento",subcategory="filmes_series")
        self.sources={
            "S1":dict(url="https://example.org/nimbo",publisher="example.org",official=False,
                      text="Nimbo in Horizonte Blue is curious and courageous."),
            "S2":dict(url="https://example.net/nimbo",publisher="example.net",official=False,
                      text="The novel Horizonte Azul portrays Nimbo as a courageous, curious character.")}
        self.question="Qual a personalidade de Nimbo em Horizonte Blue?"
        self.full_question="Qual a personalidade de Nimbo em Horizonte Azul (Horizonte Blue)?"

    def plan(self,scope=None):
        return semantic_plan(dict(item("Nimbo"),property="personalidade",
                                  scope=self.t.scope if scope is None else scope))

    def test_noninformative_value_rejected_even_with_unanimous_review(self):
        for value in ("Nimbo","Nimbo.","PERSONALIDADE","A personalidade de Nimbo"):
            self.assertFalse(informative_value(self.t.subject,self.t.property,value),value)
            self.assertEqual(proof(self.t,proposal(value=value),review(),self.sources)[1],
                             "non_informative_value")
        official={"S1":dict(self.sources["S1"],official=True)}
        self.assertEqual(proof(self.t,proposal(value="Nimbo",ids=("S1",)),review(ids=("S1",)),official)[1],
                         "non_informative_value")
        self.assertTrue(informative_value("Nimbo","personalidade","Nimbo é curioso."))
        self.assertTrue(informative_value("Nimbo","obra","Horizonte Azul"))
        self.assertTrue(informative_value("Example","nota","A"))

    def test_invalid_extraction_repaired_once_then_verified_and_saved(self):
        q=numbered_mock(side_effect=[self.plan(),envelope(attribute("Nimbo","Nimbo","Nimbo")),envelope(review()),
                            json.dumps(dict(S1="courageous",S2="courageous",value="corajoso")),
                            envelope(dict(review(),grounded=["S1","S2"])),
                            envelope(dict(slot=1,kind="tipo de entidade",path="entretenimento/filmes_series",source="S1"))])
        search=Mock(return_value=self.sources)
        r=Coordinator(self.store,q,search).turn(self.full_question)
        self.assertEqual(r["items"][0]["status"],"learned",r)
        self.assertEqual(r["items"][0]["value"],"corajoso")
        self.assertEqual(r["items"][0]["attribute_focus"]["initial_reason"],"non_informative_value")
        self.assertEqual(r["items"][0]["attribute_focus"]["result"],"verified")
        search.assert_called_once()
        self.assertNotIn("rejected_value",q.call_args_list[3].args[2])
        self.assertEqual(q.call_args_list[3].args[0],"attribute_focus")
        self.assertEqual(self.db.execute("SELECT count(*) FROM sinapse_v7_events").fetchone()[0],1)

    def test_same_rejected_value_never_persisted_or_reviewed_again(self):
        q=numbered_mock(side_effect=[self.plan(),envelope(attribute("Nimbo","Nimbo","Nimbo")),envelope(review()),
                            json.dumps(dict(S1="Nimbo",S2="Nimbo",value="Nimbo"))])
        r=Coordinator(self.store,q,Mock(return_value=self.sources)).turn(self.full_question)
        self.assertEqual(r["items"][0]["status"],"unverified")
        self.assertEqual(q.call_count,4)
        self.assertEqual(self.db.execute("SELECT count(*) FROM sinapse_v7_facts").fetchone()[0],0)

    def test_review_must_confirm_the_relation_per_source(self):
        wrong=proposal(value="Nimbo is a character")
        self.assertEqual(proof(self.t,wrong,review(ids=()),self.sources)[1],"no_supported_source")
        self.assertEqual(proof(self.t,wrong,review(ids=("S1",)),self.sources)[1],"value_absent_from_evidence")
        incomplete=review(); incomplete.pop("supports")
        self.assertEqual(proof(self.t,wrong,incomplete,self.sources)[1],"review_shape")

    def test_existing_bad_projection_not_reused_or_erased(self):
        with self.db:
            self.store.write_verified(self.t,"Nimbo",list(self.sources.values()),
                                      datetime.now(timezone.utc).isoformat())
        self.assertFalse(self.store.retrieve(self.question,[])[0])
        q=Mock(return_value=self.plan())
        search=Mock(side_effect=AssertionError("offline"))
        r=Coordinator(self.store,q,search,False).turn(self.full_question)
        self.assertEqual(r["items"][0]["status"],"offline")
        self.assertIn("prior_non_informative_ignored",r["events"])
        search.assert_not_called()
        self.assertEqual(self.store.find(self.t)["value"],"Nimbo")
        with self.assertRaisesRegex(ValueError,"non_informative_value"):
            self.store.save(self.t,"Nimbo",list(self.sources.values()))

    def test_lost_scope_restored_from_literal_alias_and_exact_relation(self):
        self.store.save(self.t,"curioso e corajoso",list(self.sources.values()))
        event=self.store.find(self.t)["event_id"]
        # Qwen declines memory selection and then omits the explicitly named scope.
        q=Mock(side_effect=['{"mode":"other","ids":[]}',self.plan(scope="")])
        search=Mock(side_effect=AssertionError("offline"))
        r=Coordinator(Store(self.db),q,search,False).turn(self.question)
        self.assertEqual(r["items"][0]["status"],"local",r)
        self.assertEqual(r["items"][0]["event_id"],event)
        self.assertEqual(r["items"][0]["scope"],self.t.scope)
        self.assertIn("literal_scope_restored",r["events"])
        self.assertEqual(q.call_count,2)
        search.assert_not_called()

    def test_scope_restoration_does_not_guess_different_subject_property_or_homonym(self):
        records=[(self.t,"curioso",1)]
        empty=replace(self.t,scope="")
        for target,message in ((empty,"Qual a personalidade de Nimbo?"),
                               (empty,"Qual a personalidade de Nimbo em Horizonte Verde?"),
                               (replace(empty,property="material"),self.question),
                               (replace(empty,subject="Outro"),self.question),
                               (replace(empty,scope="Horizonte Verde"),self.question)):
            self.assertEqual(restore_explicit_scope(target,records,message),target)
        other=replace(self.t,scope="Horizonte Verde")
        self.assertEqual(restore_explicit_scope(empty,records+[(other,"calmo",2)],
            "Compare personalidade de Nimbo em Horizonte Blue e Horizonte Verde"),empty)

    def test_review_schema_has_one_relation_verdict_per_source(self):
        entry=dict(slot=1,sources=self.sources)
        for schema in (SCHEMAS["review"],schema_for("review",[entry])):
            fields=schema["properties"]["items"]["items"]["properties"]
            self.assertEqual(set(fields),{"slot","supports","grounded","conflict","copied"})

    def test_new_evidence_after_search_fallback_can_learn_and_recall(self):
        # Initial relevant sources do not establish the specific attribute.
        first={k:dict(v,text="Nimbo appears in Horizonte Blue, a novel.") for k,v in self.sources.items()}
        novel={
            "S1":dict(url="https://example.com/new",publisher="example.com",official=False,
                      text="Nimbo from Horizonte Blue acts courageously."),
            "S2":dict(url="https://example.edu/new",publisher="example.edu",official=False,
                      text="In Horizonte Blue, the character Nimbo is described as courageous.")}
        class Search:
            last_diagnostics={"attempts":["restricted","restricted_alternative"]}
            def __call__(self,t): return first
            def retry(self,t):
                self.last_diagnostics={"attempts":["evidence_alternative"]}
                return novel
        q=numbered_mock(side_effect=[self.plan(),envelope(attribute("corajoso","a novel","a novel")),envelope(review(ids=())),
                            envelope(attribute("corajoso","courageously","courageous")),
                            envelope(dict(review(),grounded=["S1","S2"])),
                            envelope(dict(slot=1,kind="tipo de entidade",path="entretenimento/filmes_series",source="S1"))])
        r=Coordinator(self.store,q,Search()).turn(self.full_question)
        self.assertEqual(r["items"][0]["status"],"learned",r)
        self.assertEqual(r["search_calls"],2)
        self.assertEqual(r["items"][0]["accepted_source_ids"],["S1","S2"])
        self.assertEqual([x["url"] for x in r["items"][0]["sources"][:2]],
                         [v["url"] for v in novel.values()])
        eid=r["items"][0]["event_id"]
        offline=Mock(side_effect=AssertionError("offline"))
        q2=Mock(side_effect=['{"mode":"other","ids":[]}',self.plan(scope="Horizonte Blue")])
        recalled=Coordinator(Store(self.db),q2,offline,False).turn(self.question)
        self.assertEqual(recalled["items"][0]["event_id"],eid)
        self.assertEqual(recalled["items"][0]["value"],"corajoso")
        offline.assert_not_called()

    def test_tavily_never_repeats_initial_fallback_query(self):
        tavily=Tavily("fake-test")
        # First result only has one publisher, which triggers fallback.
        response={"results":[{"url":"https://en.wikipedia.org/wiki/Nimbo",
              "content":"Nimbo from Horizonte Blue is courageous."}]}
        with patch("backend.memory.semantic_v7.transport.p._request_json",return_value=response) as req:
            tavily(self.t)
            self.assertEqual(tavily.calls,2)
            tavily.retry(self.t)
            queries=[c.kwargs["payload"]["query"] for c in req.call_args_list]
            self.assertEqual(len(queries),3)
            self.assertEqual(len(set(queries)),3)
            self.assertTrue(all("Nimbo" in x for x in queries))

    def test_fixture_requires_expected_attribute_not_name_or_wrong_relation(self):
        for value in ("Nimbo","Nimbo é uma personagem","não é corajoso","personalidade"):
            self.assertFalse(attribute_fixture_passes(value,"Nimbo","personalidade",("corajoso","curioso")))
        self.assertTrue(attribute_fixture_passes("Curioso e corajoso","Nimbo","personalidade",
                                                 ("corajoso","curioso")))

if __name__=="__main__":
    unittest.main()
