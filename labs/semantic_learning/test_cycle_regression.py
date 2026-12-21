"""Reproduce the failed decisions observed in the real reports, with a scripted
model and real SQLite. The separate process recall is also covered in test_recall.
No expected values or special subjects enter the production coordinator.
"""
from contextlib import nullcontext, redirect_stdout
from io import StringIO
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from compare import probes
from engine import Coordinator, Store
from run_controlled import deny, name, turn, validate, MAX_MODEL
from test_engine import item, model_plan, semantic_plan, classification, envelope, proposal, review


class ScriptedModel:
    def __init__(self, script):
        self.script=iter(script)
        self.calls=0
        self.measurements=[]

    def __call__(self,stage,prompt,data):
        expected,response=next(self.script)
        if stage!=expected:
            raise AssertionError(f"expected {expected}; got {stage}")
        self.calls+=1
        self.measurements.append({"stage":stage,"finish":"stop"})
        return response


class CycleRegressionTest(unittest.TestCase):
    def test_report_failure_replay_full_cycle(self):
        spec=dict(zip(("software","city","old","new","capital"),[name() for _ in range(5)]))
        a,b=spec["software"],spec["city"]
        old,new,capital=spec["old"],spec["new"],spec["capital"]
        cat=dict(category="geografia",subcategory="paises",property="capital")
        chat='{"action":"chat","reply":"Claro!"}'
        clarify='{"action":"clarify","reply":"Esse nome existe?"}'
        read='{"mode":"read","ids":[1]}'
        check='{"mode":"review","ids":[1]}'
        # Replay actual classes of errors: unnecessary clarification, inverted
        # assertion, missing extraction, inaccurate review and social routing.
        model=ScriptedModel([
            ("interpret_facts",clarify),
            ("interpret_facts",model_plan(item(a))),
            ("interpret",clarify),
            ("interpret_facts",model_plan(item("Uma Pessoa"),dict(item(b),**cat))),
            ("interpret_facts",semantic_plan(dict(item("A linguagem "+a),property="criada por"),
                                         dict(item("a capital do país "+b),**dict(cat,property="é")))),
            ("extract",envelope(proposal(value=old,ids=("S1",)))),
            ("extract",envelope(proposal(2,value=capital))),
            ("review",envelope(review(ids=("S1",)),review(2))),
            ("classify",envelope(classification(1,"tecnologia/programacao","A linguagem de programação "+a),
                                 classification(2,"geografia/paises","O país "+b))),
            ("select_memory",read),
            ("extract",envelope(proposal(value=new,ids=("S1",)))),
            ("review",envelope(review(ids=("S1",)))),
            ("select_memory",check),
            ("select_memory",check),
            ("extract",envelope(proposal(value=new,ids=("S1",)))),
            ("review",envelope(review(ids=("S1",)))),
            ("interpret",chat),
            ("interpret",chat),("interpret",chat),
            ("interpret_facts",chat),
            ("interpret_facts",model_plan(dict(item("Rebecca"),scope="anime",property="identidade",
                                               category="entretenimento",subcategory="animes_mangas"))),
            ("interpret_facts",model_plan(dict(item("Python",review=True),property="verificação"))),
            ("interpret_facts",model_plan(item("Python",review=True),item("Linux",review=True))),
            ("interpret_facts",chat),
            ("interpret_facts",model_plan(dict(item("Canadá"),**cat))),
            ("interpret_facts",model_plan(dict(item("Linux"),property="creator"),dict(item("Austrália"),**cat))),
            ("interpret_facts",chat),
            ("interpret_facts",model_plan(dict(item("Canoa Quebrada"),property="município",
                                              category="geografia",subcategory="cidades"))),
        ])
        def reopen(installation,directory,spec,model):
            store=Store(directory/"experimental.sqlite3")
            try:
                q=ScriptedModel([("select_memory",'{"mode":"read","ids":[1,2]}')])
                c=Coordinator(store,q,deny,False)
                result=turn(c,"restart",f"Quem desenvolveu a linguagem {a} e como se chama a capital de {b}?")
                return {"stage":result,"measurements":q.measurements}
            finally:
                store.close()
        with tempfile.TemporaryDirectory() as folder, patch("run_controlled.runtime",return_value=nullcontext()), \
                patch("run_controlled.guard_resources",return_value={}),patch("run_controlled.Qwen",return_value=model), \
                patch("run_controlled.restart",side_effect=reopen),redirect_stdout(StringIO()):
            report={}
            validate(Path(folder),Path(folder),report,spec=spec,probes=probes)
        self.assertEqual(report["result"],"APROVADO",report["criteria"])
        self.assertTrue(all(x["ok"] for x in report["semantics"].values()),report["semantics"])
        self.assertLess(model.calls,MAX_MODEL)
        self.assertEqual(report["restart"]["stage"]["search_calls"],0)
        self.assertEqual(report["restart"]["stage"]["model_calls"],1)
        self.assertEqual(sorted(report["restart"]["stage"]["retrieval"]["used_event_ids"]),[2,4])
