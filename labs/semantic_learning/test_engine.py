"""Small offline safety suite; does not substitute real Qwen/Tavily validation."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

from engine import Coordinator, Store, proof, Target, decode
from run import select_text

def item(subject="Example",claim="",review=False,ref=None):
    return dict(subject=subject,property="criador",scope="",category="tecnologia",
                subcategory="software",volatility="stable",claim=claim,review=review,page="",ref=ref)

def model_plan(*items):
    return json.dumps(dict(action="facts",reply="",items=items))

def proposal(slot=1,value="Public Author",ids=("S1","S2")):
    return dict(slot=slot,value=value,sources=list(ids))

def review(slot=1,ids=("S1","S2"),conflict=False,copied=False):
    return dict(slot=slot,supports=list(ids),conflict=conflict,copied=copied)

def envelope(*items):
    return json.dumps({"items":items})

SOURCES={
    "S1":dict(url="https://example.org/a",publisher="example.org",official=False,
              text="Example was designed by Public Author in a public research project."),
    "S2":dict(url="https://example.net/b",publisher="example.net",official=False,
              text="Public Author is the creator of Example, released to the community.")}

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
        self.assertEqual(self.store.db.execute("SELECT COUNT(*) FROM events").fetchone()[0],1)
        new=Store(self.path);self.addCleanup(new.close)
        offline=Coordinator(new,Mock(return_value=model_plan(item(ref=1))),Mock(side_effect=AssertionError()),False)
        b=offline.turn("Quem desenvolveu Example?")
        self.assertEqual(b["items"][0]["status"],"local")
        self.assertEqual(b["search_calls"],0)
        self.assertEqual(b["model_calls"],1)
    def test_correction_fresh_failed_proof_preserves_record(self):
        t=Target(**item())
        self.store.save(t,"Public Author",list(SOURCES.values()))
        q=Mock(side_effect=[model_plan(item(review=True,ref=1)),envelope(proposal()),envelope(review(conflict=True))])
        search=Mock(return_value=SOURCES)
        a=Coordinator(self.store,q,search).turn("Você errou, verifique.")
        search.assert_called_once()
        self.assertEqual(a["items"][0]["reason"],"conflict_or_copy")
        self.assertNotIn("Public Author",a["answer"])
        self.assertEqual(self.store.find(t)["value"],"Public Author")
        self.assertEqual(self.store.db.execute("SELECT COUNT(*) FROM events").fetchone()[0],1)
    def test_proof_rejects_copied_same_publisher_and_invented_id(self):
        t=Target(**item())
        self.assertEqual(proof(t,proposal(ids=("S1","S9")),review(ids=("S1","S9")),SOURCES)[1],"unsupported_id")
        dup=dict(SOURCES,S2=dict(SOURCES["S1"],url="https://example.net/b",publisher="example.net"))
        self.assertEqual(proof(t,proposal(),review(),dup)[1],"independence")
        same=dict(SOURCES,S2=dict(SOURCES["S2"],publisher="example.org"))
        self.assertEqual(proof(t,proposal(),review(),same)[1],"independence")
        self.assertEqual(proof(t,proposal(value="Imaginary"),review(),SOURCES)[1],"value_absent_from_evidence")
    def test_privacy_and_unbound_url_no_search(self):
        model=Mock(return_value=model_plan(item()))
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
        self.assertEqual(self.store.db.execute("SELECT COUNT(*) FROM facts").fetchone()[0],1)
    def test_excerpts_do_not_bridge_private_passage(self):
        text=select_text("Example was created by Public Author. Meu e-mail é x@example.invalid. It is software.","Example criador")
        self.assertNotIn("example.invalid",text)
        self.assertNotIn("It is software",text)

if __name__=="__main__":
    unittest.main()
