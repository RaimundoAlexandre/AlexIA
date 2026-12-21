"""Run the field validator offline through real chat, proof, SQLite and FTS.

The two services are scripted. This checks the contract of the 12 criteria,
not the accuracy of the local model or search provider.
"""
import io
import json
from contextlib import redirect_stdout
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from backend.api import routes
from backend.memory.semantic_v7 import integration, transport
from backend.memory.semantic_v7.engine import CHECK_SPELLING, norm
from backend.providers import local
from backend.research import providers
from scripts import validate_semantic_integration as validator
from test_semantic_v7_engine import item, semantic_plan, envelope, proposal, review, attribute


def results(endpoint,*,payload,**kwargs):
    if "urls" in payload:
        return {"results":[{"url":payload["urls"][0],
            "raw_content":"Python was created by Guido van Rossum in the early 1990s."}]}
    query=norm(payload["query"])
    if "australia" in query:
        return {"results":[
            {"url":"https://en.wikipedia.org/wiki/Capital_of_Australia",
             "content":"Canberra serves as the national capital of Australia."},
            {"url":"https://www.gov.br/example/australia",
             "content":"O relatório de comércio destaca Camberra, capital da Austrália."}]}
    if "python" in query:
        return {"results":[{"url":"https://docs.python.org/3/license.html",
                           "content":"Python was created by Guido van Rossum in the early 1990s."}]}
    return {"results":[
        {"url":"https://en.wikipedia.org/wiki/Example","title":"Cyberpunk: Edgerunners",
         "content":"Rebecca appears in Cyberpunk: Edgerunners.",
         "raw_content":"Rebecca appears in Cyberpunk: Edgerunners. Her companions consider her loyal."},
        {"url":"https://www.ign.com/example","title":"Cyberpunk: Edgerunners",
         "content":"In the series Cyberpunk: Edgerunners, Rebecca remains faithful to her friends."}]}


def model_output(stage,data,prompt):
    scope="Cyberpunk: Mercenários (Cyberpunk: Edgerunners)"
    if stage in ("interpret","interpret_facts"):
        text=norm(data["message"])
        if "python" in text:
            return semantic_plan(item("Python"),dict(item("Austrália"),property="capital"))
        if "conhece o anime" in text:
            return semantic_plan(dict(item(scope),property="descrição"))
        if "obrigado" in text:
            return json.dumps(dict(action="chat",reply="Por nada!"))
        prop="personalidade" if "personalidade" in text else "descrição"
        return semantic_plan(dict(item("Rebecca"),scope=scope,property=prop))
    if stage=="select_memory":
        check="errou" in norm(data["message"]) or data["supplied_sources"]
        return json.dumps(dict(mode="review" if check else "read",ids=[x["id"] for x in data["memory"]]))
    if stage=="extract":
        return envelope(*[proposal(r["slot"],"Canberra") if r["subject"]=="Austrália"
                          else proposal(r["slot"],"Guido van Rossum",("S1",))
                          for r in data if r["subject"] in ("Austrália","Python")])
    if stage=="attribute":
        return envelope(*[attribute("leal","loyal","faithful",slot=r["slot"])
                          for r in data if norm(r["property"])=="personalidade"])
    if stage=="review":
        rows=[]
        for r in data:
            ids=r["proposal"]["sources"]
            grounded=["S2"] if prompt==CHECK_SPELLING else ids if r["scope"] else []
            rows.append(dict(review(r["slot"],ids),grounded=grounded))
        return envelope(*rows)
    if stage=="classify":
        paths={"Austrália":"geografia/paises","Python":"tecnologia/programacao",
               "Rebecca":"entretenimento/animes_mangas"}
        return envelope(*[dict(slot=x["slot"],path=paths[x["subject"]],source="S1") for x in data])
    raise AssertionError(stage)


def completion(port,endpoint,payload):
    messages=payload["messages"]
    stage=payload["response_format"]["json_schema"]["name"]
    content=model_output(stage,json.loads(messages[1]["content"]),messages[0]["content"])
    return {"choices":[{"finish_reason":"stop","message":{"content":content}}]}


class FieldValidatorRegression(unittest.TestCase):
    def test_all_criteria_in_one_disposable_database(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            args=["validate_semantic_integration.py","--instalacao",folder,"--modelo",
                  str(root/integration.MODEL),"--executar","--contexto"]
            with (patch.object(validator,"ROOT",root), patch.object(sys,"argv",args),
                  patch.object(local,"_inspect_model_file",return_value={"looks_complete":True}),
                  patch.object(local,"get_local_status",return_value={"server_running":False}),
                  patch.object(local,"load_local_config",return_value={}),
                  patch.object(local,"_process",None), patch.object(local,"ensure_local_server"),
                  patch.object(local,"_post_server_json",side_effect=completion),
                  patch.object(local,"_count_prompt_tokens",return_value=1200),
                  patch.object(transport,"guard_resources"), patch.object(integration,"guard_resources"),
                  patch.object(providers,"_tavily_key",return_value="offline-test"),
                  patch.object(providers,"_request_json",side_effect=results),
                  patch.object(routes,"generate_local_reply",return_value="Por nada!"),
                  patch.object(routes,"execute_research",side_effect=AssertionError("legacy search")),
                  redirect_stdout(io.StringIO())):
                status=validator.main()
            report=json.loads(next(root.glob("Logs/*/report.json")).read_text(encoding="utf-8"))
            self.assertEqual(status,0,(report.get("error"),report["criteria"],
                [(t["label"],t["answer"]) for t in report["turns"]]))
            self.assertEqual(len(report["criteria"]),12)
            self.assertTrue(all(report["criteria"].values()))
            self.assertEqual(report["contestacao_resultado"],"revalidada")
            self.assertEqual(report["context_attribute_checks"],{"meaningful":True,"persisted":True})
            turns={t["label"]:t["trace"] for t in report["turns"]}
            self.assertEqual(turns["lote"]["search_requests"],2)
            self.assertEqual(turns["lote"]["items"][1]["spelling_check"]["result"],"verified")
            self.assertEqual(turns["contexto_reinicio"]["search_requests"],0)
            self.assertEqual(turns["contexto_reinicio"]["items"][0]["event_id"],
                             turns["contexto_atributo"]["items"][0]["event_id"])
