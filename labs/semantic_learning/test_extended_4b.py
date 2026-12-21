"""Offline regression of the long-conversation field runner, real SQLite."""
from contextlib import nullcontext, redirect_stdout
from io import StringIO
from pathlib import Path
from copy import deepcopy
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import extended_4b
from test_engine import item, semantic_plan, classification, envelope, proposal, review
from test_cycle_regression import ScriptedModel


class ExtendedRunnerTest(unittest.TestCase):
    def test_isolated_cli_help(self):
        r=subprocess.run([sys.executable,"-I","-B",str(Path(extended_4b.__file__).resolve()),"--help"],
                         capture_output=True,text=True,timeout=30)
        self.assertEqual(r.returncode,0,r.stderr)
        self.assertIn("--executar",r.stdout)

    def test_whole_conversation_and_persistence(self):
        painting=dict(item("Guernica"),property="pintor",category="artes_cultura",subcategory="pintura")
        book=dict(item("Dom Casmurro"),property="autor",category="educacao",subcategory="literatura")
        moon=dict(item("Saturno"),property="maior satélite",category="ciencias",subcategory="astronomia")
        chat='{"action":"chat","reply":"Claro!"}'
        read='{"mode":"read","ids":[1]}'
        both='{"mode":"read","ids":[1,2]}'
        recheck='{"mode":"review","ids":[1]}'
        def proof(value):
            return [("extract",envelope(proposal(value=value,ids=("S1",)))),
                    ("review",envelope(review(ids=("S1",))))]
        first=ScriptedModel([
            ("interpret",chat),
            # Reproduce two failure classes seen in the field report:
            # invalid structured plan and subject replaced by its answer.
            ("interpret_facts","invalid json"),
            ("interpret_facts",semantic_plan(dict(painting,scope="Guernica"))),
            ("interpret_facts",semantic_plan(book)),
            ("extract",envelope(proposal(value="Pablo Picasso",ids=("S1",)),
                                proposal(2,value="Machado de Assis",ids=("S1",)))),
            ("review",envelope(review(ids=("S1",)),review(2,ids=("S1",)))),
            ("classify",envelope(classification(1,"artes_cultura/pintura","Guernica foi pintada"),
                                 classification(2,"educacao/literatura","Machado de Assis escreveu Dom Casmurro"))),
            ("interpret",chat),
            ("select_memory",read),
            ("interpret_facts",semantic_plan(dict(moon,subject="Titã"))),
            ("interpret_facts",semantic_plan(moon)),
            ("extract",envelope(proposal(value="Titã",ids=("S1","S2","S3")))),
            ("review",envelope(review(ids=("S1","S2")))),
            ("classify",envelope(classification(1,"ciencias/astronomia","invented anchor"))),
            ("classify",envelope(classification(1,"ciencias/astronomia","O maior satélite natural de Saturno"))),
            ("select_memory",read),
            ("interpret",chat),
            ("select_memory",recheck),
            *proof("Pablo Picasso"),
            ("select_memory",read),
            ("select_memory",read),
            ("interpret",chat),
            ("select_memory",read),
            ("select_memory",both),
            ("interpret",chat)
        ])
        second=ScriptedModel([("select_memory",read),("select_memory",read),("select_memory",both)])
        class Search:
            calls=0
            def __call__(self,t):
                self.calls+=1
                snippets={"Guernica":"Guernica foi pintada por Pablo Picasso.",
                          "Dom Casmurro":"Machado de Assis escreveu Dom Casmurro.",
                          "Saturno":"O maior satélite natural de Saturno é Titã."}
                if t.subject=="Saturno":
                    return {"S1":dict(url="https://example.org/reference",publisher="example.org",official=False,text=snippets[t.subject]),
                        "S2":dict(url="https://example.net/reference",publisher="example.net",official=False,
                                  text="Titã é a maior lua do planeta Saturno, no Sistema Solar."),
                        "S3":dict(url="https://example.edu/other",publisher="example.edu",official=False,
                                  text="Existem outros corpos celestes no Sistema Solar.")}
                return {"S1":dict(url="https://example.org/reference",publisher="example.org",
                    official=True,text=snippets[t.subject])}
        with tempfile.TemporaryDirectory() as tmp, patch("extended_4b.runtime",return_value=nullcontext()), \
                patch("extended_4b.p._tavily_key",return_value="test"),patch("extended_4b.Tavily",return_value=Search()), \
                patch("extended_4b.Qwen",side_effect=[first,second]), \
                patch("run_controlled.guard_resources",return_value={}),redirect_stdout(StringIO()):
            report={}
            extended_4b.verify(Path(tmp),Path(tmp),{},report)
        self.assertEqual(report["result"],"APROVADO",report["criteria"])
        self.assertEqual(len(report["stages"]),17)
        self.assertEqual(report["calls"]["tavily"],4)
        self.assertIn("clause_plan",report["stages"]["batch"]["events"])
        self.assertIn("plan_rejected:ungrounded_subject",report["stages"]["new_topic"]["events"])
        self.assertEqual(report["stages"]["new_topic"]["events"].count("classify"),2)
        self.assertEqual(report["stages"]["new_topic"]["items"][0]["accepted_source_ids"],["S1","S2"])
        self.assertEqual(report["stages"]["batch"]["items"][0]["scope"],"")
        self.assertEqual(len(report["criteria"]),20)
        self.assertEqual(report["stages"]["restart_mixed"]["search_calls"],0)
        self.assertEqual(sorted(report["stages"]["restart_mixed"]["retrieval"]["used_event_ids"]),[2,4])
        # The scorer must catch a generated correct answer not read from memory.
        stage=deepcopy(report["stages"]["restart_art"])
        stage["retrieval"]["used_event_ids"]=[]
        self.assertFalse(extended_4b.evaluate(stage,("guernica",),"local",stage["facts"]))
        # A wrong category cannot pass on a correct answer.
        stage=deepcopy(report["stages"]["new_topic"])
        stage["items"][0]["category"]="geografia"
        self.assertFalse(extended_4b.evaluate(stage,("saturno",),"learn",report["stages"]["book_recall"]["facts"]))

if __name__=="__main__":
    unittest.main()
