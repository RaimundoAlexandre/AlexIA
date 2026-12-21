"""Check the field runner's wiring without consuming Tavily requests."""
from contextlib import nullcontext, redirect_stdout
from io import StringIO
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import live_4b
from test_engine import item, semantic_plan, classification, envelope, proposal, review
from test_cycle_regression import ScriptedModel

class LiveRunnerTest(unittest.TestCase):
    def test_help_isolated(self):
        r=subprocess.run([sys.executable,"-I","-B",str(Path(live_4b.__file__).resolve()),"--help"],
                         capture_output=True,text=True,timeout=30)
        self.assertEqual(r.returncode,0,r.stderr)
        self.assertIn("--executar",r.stdout)

    def test_field_runner_checks_actual_memory_events(self):
        read='{"mode":"read","ids":[1]}'
        verify='{"mode":"review","ids":[1]}'
        chat='{"action":"chat","reply":"Claro!"}'
        au=dict(item("Austrália"),property="capital",category="geografia",subcategory="paises")
        def evidence(value):
            return [("extract",envelope(proposal(value=value,ids=("S1",)))),
                    ("review",envelope(review(ids=("S1",))))]
        first=ScriptedModel([("interpret",chat),("interpret_facts",semantic_plan(item("Python"))),
              *evidence("Guido van Rossum"),("classify",envelope(classification(1,"tecnologia/programacao","Python foi criado por Guido van Rossum"))),
              ("select_memory",verify),*evidence("Guido van Rossum"),
              ("select_memory",read),("interpret",chat),("interpret_facts",semantic_plan(au)),
              *evidence("Camberra"),("classify",envelope(classification(1,"geografia/paises","A capital da Austrália"))),
              ("select_memory",verify),*evidence("Camberra")])
        second=ScriptedModel([("select_memory",read),("select_memory",read)])
        class Search:
            calls=0
            def __call__(self,t):
                self.calls+=1
                py=t.subject=="Python"
                return {"S1":dict(url=live_4b.PAGE if py else "https://example.org/capital",
                    publisher="docs.python.org" if py else "example.org",official=True,
                    text="Python foi criado por Guido van Rossum." if py else "A capital da Austrália é Camberra.")}
        sample=dict(ram_mb=1,vram_mb=1,cpu=0,gpu=0,ram_reserve=True,vram_reserve=True)
        with tempfile.TemporaryDirectory() as tmp, patch("live_4b.runtime",return_value=nullcontext()), \
                patch("live_4b.p._tavily_key",return_value="test"),patch("live_4b.Tavily",return_value=Search()), \
                patch("live_4b.Qwen",side_effect=[first,second]),patch("live_4b.sample",return_value=sample), \
                patch("run_controlled.guard_resources",return_value={}),redirect_stdout(StringIO()):
            report={}
            live_4b.verify_cycle(Path(tmp),Path(tmp),{},report)
        self.assertEqual(report["result"],"APROVADO",report["criteria"])
        self.assertEqual(report["calls"]["tavily"],4)
        self.assertEqual(report["stages"]["new_chat_python"]["retrieval"]["used_event_ids"],[2])
        self.assertEqual(report["stages"]["new_chat_australia"]["retrieval"]["used_event_ids"],[4])

if __name__=="__main__":
    unittest.main()
