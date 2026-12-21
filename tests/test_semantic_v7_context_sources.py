"""Regression for real-report failures, with unrelated synthetic entities."""
import sqlite3
import unittest
from dataclasses import replace
from unittest.mock import Mock, patch

from backend.memory.semantic_v7.engine import Coordinator, Store, Target, proof
from backend.memory.semantic_v7.recall import compatible_scope
from backend.memory.semantic_v7.transport import Tavily
from test_semantic_v7_engine import item, model_plan, envelope, proposal, review, SOURCES


class ContextSourceTest(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.store=Store(self.db)
        self.target=Target(**item("Nimbo"))

    def source(self,subject="Nimbo",scope="",value="Public Author"):
        return {k:dict(v,text=v["text"].replace("Example",subject).replace("Public Author",value)
                       + (" " + scope if scope else "")) for k,v in SOURCES.items()}

    def test_exact_prior_plan_researched_without_model_reinterpretation(self):
        q=Mock(side_effect=[envelope(proposal()),envelope(review()),
                            envelope(dict(slot=1,path="tecnologia/software",source="S1",anchor="Nimbo was designed"))])
        search=Mock(return_value=self.source())
        c=Coordinator(self.store,q,search)
        c.last_targets=[dict(subject="Nimbo",scope="",property="criador")]
        c.history=[dict(user="Quem criou Nimbo?",assistant="Não confirmei.")]
        r=c.turn("Consegue pesquisar?")
        self.assertEqual(r["status"],"verified")
        self.assertEqual(r["items"][0]["subject"],"Nimbo")
        self.assertEqual([call.args[0] for call in q.call_args_list],["extract","review","classify"])
        search.assert_called_once()

    def test_short_attribute_not_old_relation_or_chat(self):
        q=Mock(side_effect=['{"action":"chat","reply":"Me conte mais."}',model_plan(item("Nimbo"))])
        search=Mock(return_value={})
        c=Coordinator(self.store,q,search)
        c.last_targets=[dict(subject="Nimbo",scope="",property="criador")]
        c.history=[dict(user="Conhece Nimbo?",assistant="Sim.")]
        r=c.turn("Material.")
        self.assertEqual(r["items"][0]["property"],"Material")
        self.assertEqual(r["items"][0]["subject"],"Nimbo")
        self.assertEqual([x.args[0] for x in q.call_args_list],["interpret_facts","interpret_facts"])
        search.assert_called_once()

    def test_acknowledgement_does_not_trigger_learning(self):
        q=Mock(return_value='{"action":"chat","reply":"Tudo bem!"}')
        search=Mock()
        c=Coordinator(self.store,q,search)
        c.last_targets=[dict(subject="Nimbo",scope="",property="criador")]
        r=c.turn("Bacana!")
        self.assertEqual(r["status"],"chat")
        search.assert_not_called()

    def test_literal_alias_reuses_same_scope_without_homonym_merge(self):
        original=replace(self.target,scope="Horizonte Azul (Horizonte Blue)")
        self.store.save(original,"Public Author",list(self.source(scope="Horizonte Azul").values()))
        self.assertTrue(compatible_scope(original.scope,"Horizonte Blue"))
        self.assertFalse(compatible_scope("Mercúrio (planeta)","Mercúrio (elemento)"))
        self.assertFalse(compatible_scope("Horizonte 2 (Horizonte 3)","Horizonte 3"))
        model=Mock(side_effect=['{"mode":"other","ids":[]}',
                               model_plan(dict(item("Nimbo"),scope="Horizonte Blue"))])
        search=Mock()
        r=Coordinator(self.store,model,search,False).turn("Quem criou Nimbo de Horizonte Blue?")
        self.assertEqual(r["status"],"verified")
        self.assertEqual(r["items"][0]["event_id"],1)
        self.assertIn("literal_scope_match",r["events"])
        self.assertEqual(self.db.execute("SELECT count(*) FROM sinapse_v7_facts").fetchone()[0],1)
        search.assert_not_called()

    def test_reviewer_cannot_accept_irrelevant_publisher(self):
        candidates=self.source()
        candidates["S2"]=dict(candidates["S2"],text="Public Author edited a completely different project.")
        selected,reason=proof(self.target,proposal(),review(),candidates)
        self.assertIsNone(selected)
        self.assertEqual(reason,"irrelevant_evidence")

    def test_each_independent_source_must_contain_value_or_own_anchor(self):
        candidates=self.source()
        candidates["S2"]=dict(candidates["S2"],text="Nimbo is an old community project with no stated creator.")
        selected,reason=proof(self.target,proposal(),review(),candidates)
        self.assertIsNone(selected)
        self.assertEqual(reason,"value_absent_from_evidence")

    def test_same_name_wrong_scope_is_rejected(self):
        t=replace(self.target,scope="Horizonte Azul")
        candidates=self.source(scope="Horizonte Verde")
        self.assertEqual(proof(t,proposal(),review(),candidates)[1],"irrelevant_evidence")

    def test_coverage_repair_not_union_or_acceptance_without_review(self):
        q=Mock(side_effect=[model_plan(item("Nimbo")),envelope(proposal(ids=("S1",))),
                            envelope(review()),envelope(proposal()),envelope(review())])
        search=Mock(return_value=self.source())
        r=Coordinator(self.store,q,search).turn("Quem criou Nimbo?")
        self.assertEqual(r["status"],"verified")
        self.assertEqual(r["items"][0]["proof_repair"]["initial_reason"],"independence")
        self.assertEqual(r["items"][0]["accepted_source_ids"],["S1","S2"])
        self.assertEqual(r["model_calls"],5)
        search.assert_called_once()

    def test_search_rejects_irrelevant_passage_and_unknown_publisher_on_open_retry(self):
        search=Tavily("fake-test")
        first={"results":[{"url":"https://en.wikipedia.org/wiki/Other",
                            "content":"An unrelated project has a creator named Public Author."},
                          {"url":"https://en.wikipedia.org/wiki/Nimbo",
                           "content":"Nimbo was designed by Public Author in a research project."}]}
        second={"results":[{"url":"https://untrusted.invalid/nimbo",
                            "content":"Nimbo was created by Public Author."},
                           {"url":"https://www.britannica.com/topic/nimbo",
                            "content":"Public Author created Nimbo as part of a community project."}]}
        with patch("backend.memory.semantic_v7.transport.p._request_json",side_effect=[first,second]) as request:
            found=search(self.target)
        self.assertEqual(len(found),2)
        self.assertEqual(search.last_diagnostics["rejected"]["no_relevant_passage"],1)
        self.assertEqual(search.last_diagnostics["rejected"]["publisher_not_approved"],1)
        self.assertEqual(search.last_diagnostics["attempts"],["restricted","open_alternative"])
        self.assertNotIn("include_domains",request.call_args_list[1].kwargs["payload"])
