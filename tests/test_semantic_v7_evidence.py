"""Offline reproduction of the verification boundary. No external requests."""
import json
import sqlite3
import unittest
from dataclasses import replace
from unittest.mock import Mock, patch

from backend.memory.semantic_v7.engine import (
    Coordinator, Store, Target, alternate_spelling, proof, schema_for, CHECK_SPELLING,
)
from backend.memory.semantic_v7.transport import Tavily, select_text
from test_semantic_v7_engine import numbered_mock
from test_semantic_v7_engine import (
    SOURCES, attribute, envelope, item, model_plan, proposal, review,
)


class EvidenceRegression(unittest.TestCase):
    def setUp(self):
        db=sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        self.store=Store(db)
        self.t=replace(Target(**item("Arvoredo")),property="sede")
        self.q="Qual a sede de Arvoredo?"
        self.p=proposal(value="Novaterra")
        self.docs={
            "S1":dict(SOURCES["S1"],text="The headquarters of Arvoredo is located in Novaterra."),
            "S2":dict(SOURCES["S2"],text="A sede de Arvoredo fica em Novaterre.")}

    def test_evidence_variant_requires_a_separate_semantic_check(self):
        self.assertEqual(proof(self.t,self.p,review(),self.docs)[1],"value_absent_from_evidence")
        q=Mock(side_effect=[model_plan(dict(item("Arvoredo"),property="sede")),
                            envelope(self.p),envelope(review()),
                            envelope(dict(review(),grounded=["S2"]))])
        search=Mock(return_value=self.docs)
        r=Coordinator(self.store,q,search).turn(self.q)
        self.assertEqual(r["status"],"verified",r)
        self.assertEqual(r["items"][0]["proof_diagnostics"]["literal_ids"],["S1"])
        self.assertEqual(r["items"][0]["spelling_check"]["result"],"verified")
        self.assertEqual(q.call_args.args[1],CHECK_SPELLING)
        search.assert_called_once()
        proof_saved=json.loads(self.store.find(self.t)["proof"])
        self.assertEqual(proof_saved[1]["anchor"],"Novaterre")
        self.assertEqual(self.store.find(self.t)["value"],"Novaterra")

    def test_similar_name_alone_or_an_unverified_citation_cannot_pass(self):
        for response in [review(),dict(review(ids=("S2",)),grounded=["S2"]),
                         dict(review(conflict=True),grounded=["S2"]),
                         dict(review(copied=True),grounded=["S2"]),
                         dict(review(),grounded=["S3"])]:
            q=Mock(side_effect=[model_plan(dict(item("Arvoredo"),property="sede")),
                                envelope(self.p),envelope(review()),envelope(response)])
            r=Coordinator(self.store,q,Mock(return_value=self.docs)).turn(self.q)
            self.assertEqual(r["items"][0]["status"],"unverified",r)
            self.assertIsNone(self.store.find(self.t))
        for name in ("1990","N9vaterra","Novaterra","Novaterre e Novaterro"):
            other=dict(self.docs["S2"],text=f"A sede de Arvoredo fica em {name}.")
            self.assertIsNone(alternate_spelling(self.t,self.p,review(),dict(self.docs,S2=other)))
        self.assertIsNone(alternate_spelling(self.t,self.p,review(ids=("S1",)),self.docs))
        self.assertIsNone(alternate_spelling(self.t,self.p,review(),
            dict(self.docs,S2=dict(self.docs["S2"],publisher=self.docs["S1"]["publisher"]))))

    def test_indirect_keywords_do_not_displace_direct_relation(self):
        raw=("A sede de Arvoredo fica em Novaterre. "+("Matéria sobre o festival local. "*24)
             +"A sede está em reforma. Publicação nacional. Arvoredo abriga um festival de verão.")
        excerpt=select_text(raw,"Arvoredo sede reforma festival verão",self.t)
        self.assertIn("Novaterre",excerpt)

    def test_equal_ranking_retains_more_informative_evidence(self):
        t=replace(self.t,scope="Horizonte Azul",property="material")
        text="Arvoredo em Horizonte Azul aparece na exposição."
        full=text+" A estrutura é de cerâmica."
        payload={"results":[{"url":"https://en.wikipedia.org/wiki/Arvoredo",
                             "content":text,"raw_content":full}]}
        with patch("backend.memory.semantic_v7.transport.p._request_json",return_value=payload):
            result=Tavily("fake")(t)
        self.assertIn("cerâmica",result["S1"]["text"])
        self.assertEqual(len(result),1)

    def test_distinct_scoped_excerpt_preserved_without_an_extra_publisher(self):
        t=replace(self.t,scope="Horizonte Azul",property="material")
        first="Arvoredo em Horizonte Azul é uma construção antiga. "+"História da região. "*18
        second="Arvoredo foi moldado em cerâmica na primeira exposição."
        text=select_text(first+"\n# Estrutura\n"+second,t.query(),t,"Horizonte Azul")
        self.assertIn("construção antiga",text)
        self.assertIn("cerâmica",text)
        self.assertLessEqual(len(text),1000)
        self.assertNotIn("cerâmica",select_text(first+"\n# Estrutura\n"+second.replace(
            "Arvoredo","Outra entidade"),t.query(),t,"Horizonte Azul"))

    def test_scoped_anchor_requires_text_in_each_independently_reviewed_source(self):
        t=replace(self.t,scope="Horizonte Azul",property="material")
        docs={k:dict(v,text=f"Horizonte Azul. Arvoredo é de cerâmica. {v['text']}")
              for k,v in self.docs.items()}
        p=dict(proposal(value="cerâmica"),anchors=attribute("cerâmica","cerâmica","cerâmica")["anchors"])
        self.assertEqual(proof(t,p,review(),docs)[1],"verified")
        for bad in ("madeira","râmica","Arvoredo","material"):
            altered=dict(p,anchors=attribute("cerâmica","cerâmica",bad)["anchors"])
            self.assertEqual(proof(t,altered,dict(review(),grounded=["S1","S2"]),docs)[1],"invalid_anchor")
        self.assertIsNone(proof(t,p,review(ids=("S1",)),docs)[0])
        self.assertIsNone(proof(t,dict(p,value="clay"),review(),docs)[0])
        self.assertIsNone(proof(t,dict(p,value="clay"),dict(review(),grounded=["S1"]),docs)[0])
        self.assertIsNone(proof(t,p,review(conflict=True),docs)[0])

    def test_mixed_batch_keeps_normal_fact_when_attribute_invalid(self):
        other=dict(item("Nimbo"),scope="Horizonte Azul",property="material")
        q=Mock(side_effect=[model_plan(item(),other),envelope(proposal()),envelope(review()),
                            envelope(dict(slot=2,value="inventado",anchors=[]))])
        r=Coordinator(self.store,q,Mock(return_value=SOURCES)).turn(
            "Quem criou Example e qual o material de Nimbo em Horizonte Azul?")
        self.assertEqual([x["status"] for x in r["items"]],["learned","unverified"],r)
        self.assertEqual([c.args[0] for c in q.call_args_list][1:],["extract","review","attribute"])

    def test_different_secondary_passages_do_not_make_copied_evidence_independent(self):
        repeated="Arvoredo abriu sua sede em Novaterra em uma cerimônia pública."
        docs={k:dict(v,text=repeated+" […] "+v["text"]*4) for k,v in self.docs.items()}
        self.assertEqual(proof(self.t,self.p,review(),docs)[1],"independence")

    def test_scoped_schema_binds_quotes_to_supplied_ids(self):
        schema=schema_for("attribute",[dict(slot=2,sources={"S1":{"passages":{"S1.1":"a"}},"S2":{"passages":{"S2.1":"b"}}})])
        fields=schema["properties"]["items"]["items"]["properties"]
        self.assertEqual(fields["slot"]["const"],2)
        self.assertEqual(fields["picks"]["items"]["enum"],["S1.1","S2.1"])
        self.assertEqual(fields["picks"]["maxItems"],2)


class AttributeFocusTests(unittest.TestCase):
    def setUp(self):
        db=sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        self.store=Store(db)
        self.target=dict(item("Arvoredo"),scope="Horizonte Azul",property="material")
        self.question="Qual o material de Arvoredo em Horizonte Azul?"
        self.docs={
            "S1":dict(SOURCES["S1"],text="Arvoredo em Horizonte Azul é uma obra antiga. […] "
                      "Em Horizonte Azul, Arvoredo foi moldado em cerâmica."),
            "S2":dict(SOURCES["S2"],text="The Horizonte Azul exhibition features Arvoredo, made of ceramic.")}
        self.fixed=dict(S1="cerâmica",S2="ceramic",value="cerâmica")
        self.checked=dict(review(),grounded=["S2"])

    def run_turn(self,*extra,docs=None,initial=None,used=0):
        docs=docs or self.docs
        first=attribute("obra antiga",*("obra antiga","exhibition")[:len(docs)])
        q=numbered_mock(side_effect=[model_plan(self.target),envelope(first),
                            envelope(initial or review(ids=())),*extra])
        q.calls=used
        search=Mock(return_value=docs)
        turn=Coordinator(self.store,q,search).turn(self.question)
        search.assert_called_once()
        return turn,q

    def test_new_quotes_reviewed_against_originals_and_saved(self):
        turn,q=self.run_turn(json.dumps(self.fixed),envelope(self.checked))
        self.assertEqual(turn["items"][0]["status"],"learned",turn)
        self.assertEqual(turn["items"][0]["attribute_focus"]["result"],"verified")
        self.assertEqual(len(q.call_args_list[3].args[2]["sources"]["S1"]["passages"]),2)
        self.assertEqual(q.call_args.args[2][0]["sources"]["S1"]["text"],self.docs["S1"]["text"])
        saved=self.store.find(Target(**self.target))
        self.assertEqual(saved["value"],"cerâmica")
        self.assertEqual([s["anchor"] for s in json.loads(saved["proof"])],[self.docs["S1"]["text"].split(" […] ")[1],self.docs["S2"]["text"]])

    def test_no_repair_for_repeated_evidence_conflict_or_exhausted_budget(self):
        for options in (dict(initial=review(ids=(),conflict=True)),
                        dict(initial=review(ids=(),copied=True)),
                        dict(initial=dict(review(ids=()),grounded=["S1"])),
                        dict(docs={"S1":self.docs["S1"]}),
                        dict(docs=dict(self.docs,S2=dict(self.docs["S2"],text=self.docs["S1"]["text"]))),
                        dict(docs=dict(self.docs,S2=dict(self.docs["S2"],publisher="example.org"))),
                        dict(docs=dict(self.docs,S2=dict(self.docs["S2"],text="Arvoredo em outro escopo."))),
                        dict(used=9)):
            with self.subTest(options=options):
                turn,q=self.run_turn(**options)
                self.assertLessEqual(q.call_count,3)
                self.assertNotIn("attribute_focus",turn["events"])
                self.assertIsNone(self.store.find(Target(**self.target)))

    def test_invalid_or_recycled_output_is_not_reviewed_again(self):
        for bad in (dict(self.fixed,S3="cerâmica"),dict(self.fixed,S1="madeira"),
                    dict(self.fixed,S1="antiga Em Horizonte"),dict(self.fixed,S2=""),
                    dict(self.fixed,value="OBRA ANTIGA."),dict(self.fixed,value="material"),
                    dict(self.fixed,value=""),dict(value="cerâmica"),[]):
            with self.subTest(bad=bad):
                turn,q=self.run_turn(json.dumps(bad))
                self.assertEqual(q.call_count,4)
                self.assertEqual(turn["items"][0]["status"],"unverified")
                self.assertIsNone(self.store.find(Target(**self.target)))

    def test_reused_passage_cannot_prove_wrong_value_without_new_review(self):
        turn,q=self.run_turn(json.dumps(dict(self.fixed,S1="obra antiga",S2="exhibition")),
                             envelope(review(ids=())))
        self.assertEqual(q.call_count,5)
        self.assertEqual(turn["items"][0]["status"],"unverified")
        self.assertIsNone(self.store.find(Target(**self.target)))

    def test_review_still_required_for_translation_and_independence(self):
        for response in (envelope(),envelope(review()),envelope(review(ids=())),
                         envelope(dict(self.checked,conflict=True)),envelope(dict(self.checked,copied=True)),
                         envelope(review(ids=("S1",))),envelope(review(ids=("S1","S3")))):
            with self.subTest(response=response):
                extra=(json.dumps(dict(confirmed=[],conflict=False,copied=False)),) if response==envelope(review()) else ()
                turn,q=self.run_turn(json.dumps(self.fixed),response,*extra)
                self.assertEqual(q.call_count,5+len(extra))
                self.assertEqual(turn["items"][0]["status"],"unverified")
                self.assertIsNone(self.store.find(Target(**self.target)))

    def test_single_official_publisher_still_needs_review(self):
        docs={"S1":dict(self.docs["S1"],official=True)}
        turn,q=self.run_turn(json.dumps(dict(S1="cerâmica",value="cerâmica")),
                             envelope(review(ids=("S1",))),docs=docs)
        self.assertEqual(q.call_count,5)
        self.assertEqual(turn["items"][0]["status"],"learned",turn)

    def test_bad_third_quote_is_discarded_before_review(self):
        docs=dict(self.docs,S3=dict(self.docs["S2"],publisher="third.example",
            url="https://third.example/article",text="Arvoredo appears in the Horizonte Azul collection."))
        q=numbered_mock(side_effect=[model_plan(self.target),
                            envelope(attribute("obra antiga","obra antiga","exhibition")),
                            envelope(review(ids=())),
                            json.dumps(dict(self.fixed,S3="invented quote")),
                            envelope(self.checked)])
        turn=Coordinator(self.store,q,Mock(return_value=docs)).turn(self.question)
        self.assertEqual(turn["items"][0]["status"],"learned",turn)
        self.assertEqual(turn["items"][0]["accepted_source_ids"],["S1","S2"])
        self.assertEqual(q.call_args.args[2][0]["proposal"]["sources"],["S1","S2"])
        self.assertEqual(q.call_count,5)

    def test_malformed_review_keeps_existing_fallback_to_new_evidence(self):
        initial=self.docs
        primary=dict(initial["S1"],publisher="museum.example",official=True,
                     url="https://museum.example/catalog",
                     text="No acervo Horizonte Azul a obra Arvoredo tem como material a cerâmica.")
        class Search:
            last_diagnostics={"attempts":["restricted"]}
            def __call__(self,t): return initial
            def retry(self,t): return {"S1":primary}

        q=numbered_mock(side_effect=[model_plan(self.target),
                            envelope(attribute("obra antiga","obra antiga","exhibition")),
                            envelope(review(ids=())),json.dumps(self.fixed),
                            envelope(review(ids=("S3",))),
                            envelope(attribute("cerâmica","cerâmica")),envelope(review(ids=("S1",)))])
        turn=Coordinator(self.store,q,Search()).turn(self.question)
        self.assertEqual(turn["items"][0]["attribute_focus"]["result"],"unsupported_id")
        self.assertEqual(turn["search_calls"],2)
        saved=self.store.find(Target(**self.target))
        self.assertEqual([s["url"] for s in json.loads(saved["proof"])],[primary["url"]])
