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
        schema=schema_for("attribute",[dict(slot=2,sources={"S1":{},"S2":{}})])
        fields=schema["properties"]["items"]["items"]["properties"]
        self.assertEqual(fields["slot"]["const"],2)
        self.assertEqual(fields["anchors"]["items"]["properties"]["id"]["enum"],["S1","S2"])
        self.assertEqual(fields["anchors"]["maxItems"],2)
