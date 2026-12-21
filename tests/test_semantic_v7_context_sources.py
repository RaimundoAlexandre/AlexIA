"""Regression for real-report failures, with unrelated synthetic entities."""
import sqlite3
import unittest
from dataclasses import replace
from unittest.mock import Mock, patch

from backend.memory.semantic_v7.engine import Coordinator, Store, Target, proof
from backend.memory.semantic_v7.recall import compatible_scope
from backend.memory.semantic_v7.transport import Tavily
from test_semantic_v7_engine import numbered_mock
from test_semantic_v7_engine import attribute, item, model_plan, envelope, proposal, review, SOURCES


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
                            envelope(dict(slot=1,kind="tipo de entidade",path="tecnologia/software",source="S1",anchor="Nimbo was designed"))])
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

    def test_paraphrase_binds_original_passages_without_generated_quote(self):
        candidates=self.source()
        value="The public designer"
        checked=dict(review(),grounded=["S1","S2"])
        accepted,reason=proof(self.target,proposal(value=value),checked,candidates)
        self.assertEqual(reason,"verified")
        self.assertEqual([x["anchor"] for x in accepted],[v["text"] for v in candidates.values()])
        self.assertEqual(proof(self.target,proposal(value=value),dict(checked,grounded=["S9"]),candidates)[1],
                         "unsupported_id")
        self.assertEqual(proof(self.target,proposal(value=value),dict(checked,supports=["S1"]),candidates)[1],
                         "unsupported_id")
        self.assertEqual(proof(self.target,proposal(value=value),dict(checked,grounded=["S1"]),candidates)[1],
                         "value_absent_from_evidence")
        candidates["S2"]=dict(candidates["S2"],text="Another project has a public designer.")
        self.assertEqual(proof(self.target,proposal(value=value),checked,candidates)[1],"irrelevant_evidence")

    def test_classification_id_selection_persists_and_reuses_after_restart(self):
        from test_semantic_v7_engine import semantic_plan
        targets=semantic_plan(item("Nimbo"))
        q=Mock(side_effect=[targets,envelope(proposal()),envelope(review()),
                            envelope(dict(slot=1,kind="tipo de entidade",path="tecnologia/software",source="S2"))])
        c=Coordinator(self.store,q,Mock(return_value=self.source()))
        r=c.turn("Quem criou Nimbo?")
        self.assertEqual(r["items"][0]["status"],"learned")
        eid=r["items"][0]["event_id"]
        offline=Coordinator(Store(self.db),Mock(return_value='{"mode":"read","ids":[1]}'),Mock(),False)
        recovered=offline.turn("Quem criou Nimbo?")
        self.assertEqual(recovered["items"][0]["event_id"],eid)
        offline.search.assert_not_called()

    def test_classification_source_must_be_an_accepted_id(self):
        from test_semantic_v7_engine import semantic_plan
        q=Mock(side_effect=[semantic_plan(item("Nimbo")),envelope(proposal(ids=("S1",))),
                            envelope(review(ids=("S1",))),
                            envelope(dict(slot=1,kind="tipo de entidade",path="tecnologia/software",source="S2")),
                            envelope(dict(slot=1,kind="tipo de entidade",path="inventada/pasta",source="S1"))])
        sources=self.source()
        sources["S1"]["official"]=True
        r=Coordinator(self.store,q,Mock(return_value=sources)).turn("Quem criou Nimbo?")
        self.assertEqual(r["items"][0]["status"],"verified_unclassified")
        self.assertEqual(self.db.execute("SELECT count(*) FROM sinapse_v7_facts").fetchone()[0],0)

    def test_scoped_category_reused_for_new_verified_property_only(self):
        from test_semantic_v7_engine import semantic_plan
        subject=replace(self.target,scope="Horizonte Azul",category="entretenimento",subcategory="filmes_series")
        self.store.save(subject,"Public Author",list(self.source(scope=subject.scope).values()))
        new=replace(subject,property="material",category="",subcategory="")
        self.assertEqual(self.store.scoped_location(new),("entretenimento","filmes_series"))
        self.assertIsNone(self.store.scoped_location(replace(new,scope="Horizonte Verde")))
        self.assertIsNone(self.store.scoped_location(replace(new,scope="")))
        q=numbered_mock(side_effect=['{"mode":"other","ids":[]}',semantic_plan(dict(item("Nimbo"),scope=subject.scope,property="material")),
                            envelope(dict(slot=1,id=None)),envelope(attribute("Madeira","Madeira","Madeira")),envelope(review())])
        sources=self.source(scope=subject.scope,value="Madeira")
        r=Coordinator(self.store,q,Mock(return_value=sources)).turn("Qual o material de Nimbo de Horizonte Azul?")
        self.assertEqual(r["items"][0]["status"],"learned")
        self.assertIn("classification_reused_scope",r["events"])
        self.assertNotIn("classify",r["events"])

    def test_inconclusive_search_uses_one_new_evidence_packet_then_persists(self):
        class Search:
            last_diagnostics={"attempts":["restricted"]}
            def __init__(self,first,second):
                self.first,self.second,self.retries=first,second,0
            def __call__(self,t):
                return self.first
            def retry(self,t):
                self.retries+=1
                self.last_diagnostics={"attempts":["evidence_alternative"]}
                return self.second
        first=self.source()
        new=dict(first["S2"],publisher="new.example",url="https://new.example/nimbo",
                 text="Nimbo was created by Public Author in a different account.")
        search=Search(first,{"S1":new})
        q=Mock(side_effect=[model_plan(item("Nimbo")),
                            envelope(proposal(ids=("S1",))),envelope(review(ids=("S1",))),
                            envelope(proposal()),envelope(review())])
        r=Coordinator(self.store,q,search).turn("Quem criou Nimbo?")
        self.assertEqual(r["items"][0]["status"],"learned")
        self.assertEqual(search.retries,1)
        self.assertEqual(r["search_calls"],2)
        self.assertEqual(r["items"][0]["alternative_research"]["attempts"],["evidence_alternative"])
        self.assertEqual(r["items"][0]["accepted_source_ids"],["S1","S2"])

    def test_alternative_does_not_repeat_same_evidence_or_override_conflict(self):
        class Search:
            last_diagnostics={"attempts":["restricted"]}
            def __init__(self,sources):
                self.sources,self.retries=sources,0
            def __call__(self,t):
                return self.sources
            def retry(self,t):
                self.retries+=1
                return self.sources
        for checked,retries in ((review(ids=("S1",)),1),(review(conflict=True),0)):
            search=Search(self.source())
            q=Mock(side_effect=[model_plan(item("Nimbo")),envelope(proposal()),envelope(checked)])
            r=Coordinator(self.store,q,search).turn("Quem criou Nimbo?")
            self.assertEqual(r["items"][0]["status"],"unverified")
            self.assertEqual(search.retries,retries)
            self.assertEqual(q.call_count,3)
        self.assertEqual(self.db.execute("SELECT count(*) FROM sinapse_v7_facts").fetchone()[0],0)

    def test_alternative_real_transport_is_bounded_and_uses_no_alleged_answer(self):
        search=Tavily("fake-test")
        target=replace(self.target,scope="Horizonte Azul",property="personalidade",claim="Alegação falsa")
        response={"results":[{"url":"https://en.wikipedia.org/wiki/Nimbo",
            "content":"Nimbo from Horizonte Azul has an impulsive personality."},
            {"url":"https://www.britannica.com/topic/nimbo",
            "content":"In Horizonte Azul, the character Nimbo behaves impulsively."}]}
        with patch("backend.memory.semantic_v7.transport.p._request_json",return_value=response) as request:
            found=search.retry(target)
            self.assertEqual(len(found),2)
            self.assertEqual(search.calls,1)
            self.assertEqual(search.last_diagnostics["attempts"],["evidence_alternative"])
            query=request.call_args.kwargs["payload"]["query"]
            self.assertIn("personality",query)
            self.assertIn("Horizonte Azul",query)
            self.assertNotIn("Alegação falsa",query)
            request.assert_called_once()

    def test_ungrounded_value_not_repaired_by_repeating_same_evidence(self):
        q=Mock(side_effect=[model_plan(item("Nimbo")),
                            envelope(proposal(value="Public Author, famous designer",ids=("S1",))),
                            envelope(review()),envelope(proposal()),envelope(review())])
        r=Coordinator(self.store,q,Mock(return_value=self.source())).turn("Quem criou Nimbo?")
        # The over-specific first proposal is not accepted by the literal gate.
        # A genuine new query is required unless both sources were already
        # individually grounding the old value; for this fixture no save.
        self.assertEqual(r["items"][0]["status"],"unverified")
        self.assertEqual(r["items"][0]["reason"],"value_absent_from_evidence")
        self.assertEqual(q.call_count,3)

    def test_repair_can_shorten_value_when_both_publishers_confirm_it(self):
        candidates=self.source()
        candidates["S1"]["text"]="Nimbo was created by Public Author, a public designer."
        candidates["S2"]["text"]="Public Author is the creator of Nimbo and a designer."
        q=Mock(side_effect=[model_plan(item("Nimbo")),
                            envelope(proposal(value="Public Author, a public designer",ids=("S1",))),
                            envelope(dict(review(),grounded=["S2"])),
                            envelope(proposal()),envelope(review())])
        r=Coordinator(self.store,q,Mock(return_value=candidates)).turn("Quem criou Nimbo?")
        self.assertEqual(r["items"][0]["status"],"learned")
        self.assertEqual(r["items"][0]["value"],"Public Author")
        self.assertEqual([c.args[0] for c in q.call_args_list][-2:],["extract","review"])
        self.assertEqual(r["items"][0]["proof_repair"]["final_reason"],"verified")
