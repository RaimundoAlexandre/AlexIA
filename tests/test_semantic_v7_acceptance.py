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
from test_semantic_v7_engine import numbered_fixture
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
    if "cyberpunk" in query and "rebecca" not in query:
        return {"results":[
            {"url":"https://en.wikipedia.org/wiki/ExampleWork","title":"Cyberpunk: Edgerunners",
             "content":"Cyberpunk: Edgerunners is an animated series set in Night City. The neighborhood of Silver Hill is mentioned."},
            {"url":"https://www.ign.com/example-work","title":"Cyberpunk: Edgerunners",
             "content":"Cyberpunk: Edgerunners se passa em Night City, uma metrópole fictícia. A série acompanha um jovem."}]}
    return {"results":[
        {"url":"https://en.wikipedia.org/wiki/Example","title":"Cyberpunk: Edgerunners",
         "content":"Rebecca is a character in Cyberpunk: Edgerunners.",
         "raw_content":"Rebecca is a character in Cyberpunk: Edgerunners. Her companions consider her loyal."},
        {"url":"https://www.ign.com/example","title":"Cyberpunk: Edgerunners",
         "content":"In the series Cyberpunk: Edgerunners, Rebecca is a fictional character who remains faithful to her friends."}]}


def model_output(stage,data,prompt):
    scope="Cyberpunk: Mercenários (Cyberpunk: Edgerunners)"
    if stage in ("interpret","interpret_facts"):
        text=norm(data["message"])
        if "python" in text:
            return semantic_plan(item("Python"),dict(item("Austrália"),property="capital"))
        if "conhece o anime" in text or "fale sobre o anime" in text:
            return semantic_plan(dict(item(scope),property="descrição"))
        if "obrigado" in text:
            return json.dumps(dict(action="chat",reply="Por nada!"))
        prop="personalidade" if "personalidade" in text else "descrição"
        return semantic_plan(dict(item("Rebecca"),scope=scope,property=prop))
    if stage=="select_memory":
        text=norm(data["message"])
        check="errou" in text or data["supplied_sources"]
        memory=data["memory"]
        if "personalidade" in text:
            memory=[x for x in memory if norm(x["property"])=="personalidade"]
            if not memory:
                return json.dumps(dict(mode="other",ids=[]))
        return json.dumps(dict(mode="review" if check else "read",ids=[x["id"] for x in memory]))
    if stage=="match":
        return envelope(*[dict(slot=x["slot"],id=None) for x in data])
    if stage=="extract":
        return envelope(*[proposal(r["slot"],"Canberra") if r["subject"]=="Austrália"
                          else proposal(r["slot"],"Guido van Rossum",("S1",)) if r["subject"]=="Python"
                          else proposal(r["slot"],"Ambientado em Night City")
                          for r in data if r["subject"] in ("Austrália","Python",scope)])
    if stage=="attribute":
        return envelope(*[attribute("leal","loyal","faithful",slot=r["slot"])
                          if norm(r["property"])=="personalidade" else
                          attribute("Personagem de Cyberpunk: Edgerunners",
                                    "character in Cyberpunk: Edgerunners",
                                    "fictional character",slot=r["slot"])
                          for r in data])
    if stage=="review":
        rows=[]
        for r in data:
            ids=r["proposal"]["sources"]
            grounded=["S2"] if prompt==CHECK_SPELLING else ids if r["scope"] or r["subject"]==scope else []
            rows.append(dict(review(r["slot"],ids),grounded=grounded))
        return envelope(*rows)
    if stage=="classify":
        paths={"Austrália":"geografia/paises","Python":"tecnologia/programacao",
               "Rebecca":"entretenimento/animes_mangas",scope:"entretenimento/animes_mangas"}
        return envelope(*[dict(slot=x["slot"],kind="tipo de entidade",path=paths[x["subject"]],source="S1") for x in data])
    raise AssertionError(stage)


def completion(port,endpoint,payload):
    messages=payload["messages"]
    stage=payload["response_format"]["json_schema"]["name"]
    data=json.loads(messages[1]["content"])
    content=model_output(stage,data,messages[0]["content"])
    return {"choices":[{"finish_reason":"stop","message":{"content":numbered_fixture(stage,data,content)}}]}


class FieldValidatorRegression(unittest.TestCase):
    def test_all_criteria_in_one_disposable_database(self):
        turns=self.validate(completion)
        self.assertNotIn("attribute_focus",turns["contexto_atributo"]["events"])
        self.assertFalse(any("attribute_focus" in turn.get("events",[]) or "attribute_equivalence" in turn.get("events",[]) for turn in turns.values()))

    def test_general_description_uses_common_fact_before_research(self):
        def title_only(port,endpoint,payload):
            stage=payload["response_format"]["json_schema"]["name"]
            data=json.loads(payload["messages"][1]["content"])
            if stage=="extract" and "cyberpunk" in norm(data[0]["subject"]):
                content=envelope(proposal(data[0]["slot"],"Cyberpunk: Edgerunners",("S1",)))
            elif stage=="attribute_focus" and "termos_comuns" in data:
                self.assertIn("night city",data["termos_comuns"])
                self.assertNotIn("silver hill",data["termos_comuns"])
                content=json.dumps({**{k:next(pid for pid,span in source["passages"].items() if "Night City" in span)
                                       for k,source in data["sources"].items()},"value":"Ambientado em Night City"})
            else:
                return completion(port,endpoint,payload)
            return {"choices":[{"finish_reason":"stop","message":{"content":content}}]}
        turns=self.validate(title_only)
        overview=turns["contexto_obra"]
        learned=overview["items"][0]
        self.assertEqual(learned["status"],"learned")
        self.assertEqual(learned["value"],"Ambientado em Night City")
        self.assertEqual(learned["attribute_focus"]["initial_reason"],"non_informative_value")
        self.assertEqual(learned["attribute_focus"]["result"],"verified")
        self.assertEqual(learned["accepted_source_ids"],["S1","S2"])
        self.assertEqual(overview["search_calls"],1)
        self.assertEqual(overview["events"].count("attribute_focus"),1)

    def test_general_description_failure_is_visible_even_when_twelve_pass(self):
        def no_overview(port,endpoint,payload):
            stage=payload["response_format"]["json_schema"]["name"]
            data=json.loads(payload["messages"][1]["content"])
            if stage=="extract" and "cyberpunk" in norm(data[0]["subject"]):
                content=envelope(proposal(data[0]["slot"],"Cyberpunk: Edgerunners",("S1",)))
            elif stage=="attribute_focus" and "termos_comuns" in data:
                content=json.dumps({**{k:"" for k in data["sources"]},"value":""})
            else:
                return completion(port,endpoint,payload)
            return {"choices":[{"finish_reason":"stop","message":{"content":content}}]}
        report=self.validate(no_overview,expected_failure=True)
        self.assertTrue(all(report["criteria"].values()))
        self.assertFalse(report["context_overview_checks"]["approved"])
        self.assertFalse(report["context_overview_checks"]["persisted"])

    def test_missing_overview_recall_cannot_approve_report(self):
        def miss_recall(port,endpoint,payload):
            stage=payload["response_format"]["json_schema"]["name"]
            data=json.loads(payload["messages"][1]["content"])
            if stage in ("select_memory","interpret","interpret_facts") and "fale sobre o anime" in norm(data["message"]):
                content=json.dumps(dict(mode="other",ids=[])) if stage=="select_memory" else semantic_plan(item("Rebecca"))
                return {"choices":[{"finish_reason":"stop","message":{"content":content}}]}
            return completion(port,endpoint,payload)
        # A rejected model selection alone no longer defeats an exact literal
        # title read. Simulate an actual unavailable shortlist as well.
        from backend.memory.semantic_v7.engine import Store
        original_retrieve=Store.retrieve
        def missing_shortlist(store,text,previous):
            if "fale sobre o anime" in norm(text):
                return [],"fts5",False
            return original_retrieve(store,text,previous)
        with patch.object(Store,"retrieve",missing_shortlist):
            report=self.validate(miss_recall,expected_failure=True)
        self.assertTrue(all(report["criteria"].values()))
        self.assertTrue(report["context_overview_checks"]["approved"])
        self.assertFalse(report["context_overview_recall_checks"]["approved"])
        self.assertFalse(report["context_overview_recall_checks"]["same_event"])

    def test_missing_translation_verdict_preserves_all_criteria(self):
        def omit_flags(port,endpoint,payload):
            stage=payload["response_format"]["json_schema"]["name"]
            data=json.loads(payload["messages"][1]["content"])
            if stage=="review" and data[0]["scope"] and norm(data[0]["property"])!="personalidade":
                row=data[0]
                content=envelope(dict(review(row["slot"],row["proposal"]["sources"]),grounded=[]))
            elif stage=="attribute_equivalence":
                self.assertTrue(all(v["anchor"] in v["context"] for v in data["sources"].values()))
                self.assertEqual(data["value"],"Personagem de Cyberpunk: Edgerunners")
                schema=payload["response_format"]["json_schema"]["schema"]
                self.assertEqual(schema["properties"]["confirmed"]["items"]["enum"],list(data["sources"]))
                content=json.dumps(dict(confirmed=list(data["sources"]),conflict=False,copied=False))
            else:
                return completion(port,endpoint,payload)
            return {"choices":[{"finish_reason":"stop","message":{"content":content}}]}
        turns=self.validate(omit_flags)
        entity=turns["contexto_personagem"]
        self.assertEqual(entity["items"][0]["status"],"learned")
        self.assertEqual(entity["items"][0]["attribute_equivalence"]["result"],"verified")
        self.assertEqual(entity["items"][0]["attribute_equivalence"]["initial"]["grounded_ids"],[])
        self.assertEqual(entity["events"].count("attribute_equivalence"),1)
        self.assertNotIn("attribute_focus",entity["events"])
        self.assertEqual(entity["search_calls"],1)
        self.assertEqual(turns["contexto_continua"]["items"][0]["event_id"],turns["contexto_pesquisa"]["items"][0]["event_id"])
        self.assertNotIn("attribute_equivalence",turns["contexto_atributo"]["events"])

    def test_partial_semantic_confirmation_recovers_all_criteria(self):
        original_results=results
        def with_alternate(*args,**kwargs):
            response=original_results(*args,**kwargs)
            for page in response["results"]:
                if page["url"]=="https://www.ign.com/example":
                    page["content"]+=" Rebecca is part of the cast of the animated series. Other details remain unknown."
            return response

        def partial(port,endpoint,payload):
            stage=payload["response_format"]["json_schema"]["name"]
            data=json.loads(payload["messages"][1]["content"])
            if stage=="select_memory" and "quero saber mais" in norm(data["message"]):
                content=json.dumps(dict(mode="other",ids=[]))
            elif stage in ("interpret","interpret_facts") and "quero saber mais" in norm(data["message"]):
                content=semantic_plan(dict(item("Rebecca"),scope="Cyberpunk: Mercenários (Cyberpunk: Edgerunners)",
                                           property="descrição",review=True))
            elif stage=="review" and data[0]["scope"] and norm(data[0]["property"])!="personalidade":
                row=data[0]
                content=envelope(dict(review(row["slot"],row["proposal"]["sources"]),grounded=[]))
            elif stage=="attribute_equivalence":
                content=json.dumps(dict(confirmed=["S1"],conflict=False,copied=False))
            elif stage=="attribute_corroboration":
                self.assertEqual(list(data["sources"]),["S2"])
                self.assertEqual(data["value"],"Personagem de Cyberpunk: Edgerunners")
                picks=data["sources"]["S2"]["passages"]
                self.assertTrue(all("Rebecca" in span for span in picks.values()))
                self.assertEqual(payload["response_format"]["json_schema"]["schema"]["properties"]["pick"]["enum"],["",*picks])
                pick=next(pid for pid,span in picks.items() if "part of the cast" in span)
                content=json.dumps(dict(pick=pick,conflict=False,copied=False))
            else:
                return completion(port,endpoint,payload)
            return {"choices":[{"finish_reason":"stop","message":{"content":content}}]}
        with patch(__name__+".results",side_effect=with_alternate):
            turns=self.validate(partial)
        entity=turns["contexto_personagem"]
        learned=entity["items"][0]
        self.assertEqual(learned["attribute_equivalence"]["result"],"independence")
        self.assertEqual(learned["attribute_corroboration"]["result"],"verified")
        self.assertEqual(learned["accepted_source_ids"],["S1","S2"])
        self.assertEqual(entity["search_calls"],1)
        self.assertEqual(entity["events"].count("attribute_corroboration"),1)
        self.assertNotIn("attribute_focus",entity["events"])
        self.assertEqual(turns["contexto_continua"]["search_calls"],0)
        self.assertEqual(turns["contexto_continua"]["items"][0]["status"],"local")
        self.assertEqual(turns["contexto_continua"]["items"][0]["event_id"],
                         turns["contexto_pesquisa"]["items"][0]["event_id"])
        self.assertGreater(turns["contexto_pesquisa"]["search_calls"],0)
        self.assertNotIn("attribute_corroboration",turns["contexto_atributo"]["events"])

    def test_wrong_attribute_recovered_before_another_search(self):
        # Mirror the field failure: the subject and scope were right, one
        # quote was missing, and the reviewer supported neither publisher.
        def reject_first(port,endpoint,payload):
            stage=payload["response_format"]["json_schema"]["name"]
            data=json.loads(payload["messages"][1]["content"])
            if stage=="attribute" and norm(data[0]["property"])=="personalidade":
                content=envelope(attribute("aparece na série","character in Cyberpunk: Edgerunners","In the series"))
            elif stage=="review" and data[0]["proposal"]["value"]=="aparece na série":
                content=envelope(dict(review(ids=()),grounded=[]))
            elif stage=="attribute_focus":
                self.assertNotIn("aparece na série",str(data))
                self.assertEqual(set(data["sources"]),{"S1","S2"})
                schema=payload["response_format"]["json_schema"]["schema"]
                self.assertEqual(schema["required"],["S1","S2","value"])
                content=json.dumps(dict(S1="loyal",S2="faithful",value="leal"))
            else:
                return completion(port,endpoint,payload)
            return {"choices":[{"finish_reason":"stop","message":{"content":numbered_fixture(stage,data,content)}}]}
        turns=self.validate(reject_first)
        attr=turns["contexto_atributo"]
        self.assertEqual(attr["events"].count("attribute_focus"),1)
        self.assertEqual(attr["events"].count("review"),2)
        self.assertEqual(attr["search_calls"],1)
        self.assertEqual(attr["items"][0]["value"],"leal")
        self.assertEqual(attr["items"][0]["attribute_focus"]["initial"]["anchor_ids"],["S1","S2"])
        self.assertEqual(attr["items"][0]["accepted_source_ids"],["S1","S2"])

    def test_tautological_attribute_and_invalid_entity_quote_recover_together(self):
        def reject_first(port,endpoint,payload):
            stage=payload["response_format"]["json_schema"]["name"]
            data=json.loads(payload["messages"][1]["content"])
            if stage=="attribute":
                row=data[0]
                if norm(row["property"])=="personalidade":
                    content=envelope(attribute("Rebecca","loyal","faithful"))
                else:
                    # An informative value with invented evidence, as in v9.
                    content=envelope(attribute("Personagem de Cyberpunk: Edgerunners",
                                               "not in source","fictional character"))
            elif stage=="review" and data[0]["proposal"]["value"]=="Rebecca":
                content=envelope(dict(review(ids=()),grounded=[]))
            elif stage=="attribute_focus":
                if "personalidade" in norm(data["pergunta"]):
                    content=json.dumps(dict(S1="loyal",S2="faithful",value="leal"))
                else:
                    content=json.dumps(dict(S1="character in Cyberpunk: Edgerunners",
                                            S2="fictional character",
                                            value="Personagem de Cyberpunk: Edgerunners"))
            else:
                return completion(port,endpoint,payload)
            return {"choices":[{"finish_reason":"stop","message":{"content":numbered_fixture(stage,data,content)}}]}
        turns=self.validate(reject_first)
        for label,reason in (("contexto_personagem","no_claim"),
                             ("contexto_atributo","non_informative_value")):
            trace=turns[label]
            item=trace["items"][0]
            self.assertIn(item["status"],("learned","updated"))
            self.assertEqual(trace["events"].count("attribute_focus"),1)
            self.assertNotIn("proof_repair",item)
            self.assertEqual(item["attribute_focus"]["initial_reason"],reason)
            self.assertEqual(item["attribute_focus"]["result"],"verified")
            self.assertEqual(trace["search_calls"],1)
        self.assertEqual(turns["contexto_continua"]["items"][0]["status"],"local")

    def test_unlearned_entity_is_not_counted_as_approved(self):
        def no_entity(port,endpoint,payload):
            stage=payload["response_format"]["json_schema"]["name"]
            data=json.loads(payload["messages"][1]["content"])
            if stage=="attribute" and norm(data[0]["property"])!="personalidade":
                return {"choices":[{"finish_reason":"stop","message":{"content":envelope()}}]}
            if stage=="attribute_focus" and "personalidade" not in norm(data["pergunta"]):
                content=json.dumps({**{k:"" for k in data["sources"]},"value":""})
                return {"choices":[{"finish_reason":"stop","message":{"content":content}}]}
            return completion(port,endpoint,payload)
        report=self.validate(no_entity,expected_failure=True)
        self.assertFalse(report["criteria"]["contexto_entidade"])
        self.assertTrue(report["criteria"]["contexto_aprendizado"])
        self.assertTrue(report["criteria"]["contexto_recuperacao"])
        self.assertFalse(report["context_entity_checks"]["persisted"])
        self.assertEqual(sum(report["criteria"].values()),11)

    def test_baseline_category_regression_is_reported_without_changing_twelve_criteria(self):
        def wrong_path(port,endpoint,payload):
            if payload["response_format"]["json_schema"]["name"]=="classify":
                data=json.loads(payload["messages"][1]["content"])
                if data[0]["subject"]=="Austrália":
                    content=envelope(dict(slot=data[0]["slot"],kind="cidade",source="S1",path="geografia/cidades"))
                    return {"choices":[{"finish_reason":"stop","message":{"content":content}}]}
            return completion(port,endpoint,payload)
        report=self.validate(wrong_path,expected_failure=True)
        self.assertTrue(all(report["criteria"].values()))
        self.assertFalse(report["baseline_classification_checks"]["australia"])
        self.assertFalse(report["baseline_classification_checks"]["approved"])

    def test_organic_suite_preserves_baseline_and_retrieves_all_new_facts(self):
        self.run_organic_fixture()

    def test_article_scope_and_gratitude_regression_preserves_all_criteria(self):
        report=self.run_organic_fixture(article_and_thanks=True)
        by_label={turn["label"]:turn for turn in report["turns"]}
        learned=by_label["inedito_afirmacao"]["trace"]
        self.assertEqual(learned["items"][0]["scope"],"")
        self.assertIn("article_scope_removed",learned["events"])
        social=by_label["inedito_social"]["trace"]
        self.assertEqual(social["status"],"chat")
        self.assertIn("social_reply_fallback",social["events"])
        self.assertEqual(social["search_requests"],0)
        self.assertEqual(by_label["inedito_social"]["answer"],"De nada!")
        self.assertNotIn("(A)",by_label["inedito_afirmacao"]["answer"])
        self.assertTrue(report["organic_details"]["aprendizado_geografia"]["checks"]["scope"])
        for key in ("continuidade","recuperacao_geografia"):
            self.assertTrue(report["organic_details"][key]["checks"]["same_event"])

    def test_organic_failure_does_not_erase_baseline_results(self):
        report=self.run_organic_fixture(wrong_category=True)
        self.assertTrue(all(report["criteria"].values()))
        self.assertFalse(report["organic_checks"]["aprendizado_pintura"])
        self.assertFalse(report["organic_checks"]["recuperacao_pintura"])
        self.assertTrue(report["organic_details"]["recuperacao_pintura"]["checks"]["same_event"])
        self.assertFalse(report["organic_summary"]["approved"])

    def run_organic_fixture(self,wrong_category=False,article_and_thanks=False):
        cases={
            "Nova Zelândia":("capital","Wellington","geografia/paises",
                "A capital da Nova Zelândia é Wellington.",
                "Nova Zelândia possui Wellington como sede do governo e capital."),
            "Frankenstein":("autor","Mary Shelley","educacao/literatura",
                "Frankenstein é um romance escrito por Mary Shelley.",
                "Mary Shelley publicou o romance Frankenstein anonimamente."),
            "tungstênio":("símbolo químico","W","ciencias/quimica",
                "Tungstênio tem símbolo químico W.",
                "O elemento tungstênio é representado pelo símbolo W na tabela periódica."),
            "Guernica":("pintor","Pablo Picasso","artes_cultura/pintura",
                "Guernica é uma pintura de Pablo Picasso.",
                "Pablo Picasso pintou Guernica em 1937."),
        }
        original_results=results
        def with_novel(endpoint,*,payload,**kwargs):
            query=norm(payload.get("query",""))
            for subject,(_,_,_,a,b) in cases.items():
                if norm(subject) in query:
                    return {"results":[
                        {"url":"https://pt.wikipedia.org/wiki/Organic_"+str(list(cases).index(subject)),
                         "content":a},
                        {"url":"https://www.britannica.com/topic/organic-"+str(list(cases).index(subject)),
                         "content":b}]}
            return original_results(endpoint,payload=payload,**kwargs)

        def novel_model(port,endpoint,payload):
            stage=payload["response_format"]["json_schema"]["name"]
            data=json.loads(payload["messages"][1]["content"])
            message=norm(data.get("message","")) if isinstance(data,dict) else ""
            named=[subject for subject in cases if norm(subject) in message]
            if stage in ("interpret","interpret_facts") and named:
                targets=[dict(item(subject),property=cases[subject][0]) for subject in named]
                if "capital da nova zelandia e wellington" in message:
                    targets[0]["claim"]="Wellington"
                    if article_and_thanks:
                        targets[0]["scope"]="A"
                content=semantic_plan(*targets)
            elif stage=="interpret" and article_and_thanks and message=="obrigado pela ajuda!":
                # Reproduce the real report's incorrect factual action on courtesy,
                # even with the previous target no longer given to the model.
                content=semantic_plan(dict(item("Nova Zelândia"),property="capital",scope="A"))
            elif stage=="select_memory" and any(x["subject"] in cases for x in data["memory"]):
                available=[x for x in data["memory"] if x["subject"] in cases]
                if named:
                    available=[x for x in available if x["subject"] in named]
                content=json.dumps(dict(mode="review" if "errou" in message else "read",
                                        ids=[x["id"] for x in available]))
            elif stage=="extract" and all(x["subject"] in cases for x in data):
                content=envelope(*[proposal(x["slot"],cases[x["subject"]][1]) for x in data])
            elif stage=="review" and all(x["subject"] in cases for x in data):
                content=envelope(*[dict(review(x["slot"],x["proposal"]["sources"]),grounded=[]) for x in data])
            elif stage=="classify" and all(x["subject"] in cases for x in data):
                # Reproduce 133406: joint classification copies the last
                # subject's category into the first. Separate calls avoid it.
                content=envelope(*[dict(slot=x["slot"],source="S1",kind="tipo de entidade",
                    path=cases[data[-1]["subject"]][2] if len(data)>1 else
                    "historia/acontecimentos" if wrong_category and x["subject"]=="Guernica" else cases[x["subject"]][2])
                    for x in data])
            else:
                return completion(port,endpoint,payload)
            return {"choices":[{"finish_reason":"stop","message":{"content":content}}]}
        with patch(__name__+".results",side_effect=with_novel):
            report=self.validate(novel_model,expected_failure=wrong_category,organic=True)
        if not wrong_category:
            self.assertEqual((report["organic_summary"]["passed"],report["organic_summary"]["total"]),(11,11))
            self.assertTrue(all(report["organic_summary"]["novel_topics"].values()))
            self.assertEqual(report["organic_summary"]["search_requests"],5)
            batch=next(t["trace"] for t in report["turns"] if t["label"]=="inedito_lote")
            self.assertEqual(batch["events"].count("classify"),2)
            self.assertTrue(report["organic_details"]["continuidade"]["checks"]["no_search"])
            self.assertTrue(all(report["organic_details"]["recuperacao_"+key]["checks"]["no_network"]
                                for key in ("geografia","literatura","quimica","pintura")))
        return report

    def validate(self,infer,expected_failure=False,organic=False):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            args=["validate_semantic_integration.py","--instalacao",folder,"--modelo",
                  str(root/integration.MODEL),"--executar","--contexto"]
            if organic:
                args.append("--ineditos")
            with (patch.object(validator,"ROOT",root), patch.object(sys,"argv",args),
                  patch.object(local,"_inspect_model_file",return_value={"looks_complete":True}),
                  patch.object(local,"get_local_status",return_value={"server_running":False}),
                  patch.object(local,"load_local_config",return_value={}),
                  patch.object(local,"_process",None), patch.object(local,"ensure_local_server"),
                  patch.object(local,"_post_server_json",side_effect=infer),
                  patch.object(local,"_count_prompt_tokens",return_value=1200),
                  patch.object(transport,"guard_resources"), patch.object(integration,"guard_resources"),
                  patch.object(providers,"_tavily_key",return_value="offline-test"),
                  patch.object(providers,"_request_json",side_effect=results),
                  patch.object(routes,"generate_local_reply",return_value="Por nada!"),
                  patch.object(routes,"execute_research",side_effect=AssertionError("legacy search")),
                  redirect_stdout(io.StringIO())):
                status=validator.main()
            report=json.loads(next(root.glob("Logs/*/report.json")).read_text(encoding="utf-8"))
            if expected_failure:
                self.assertEqual(status,1)
                self.assertNotIn("error",report)
                self.assertEqual(len(report["criteria"]),12)
                return report
            self.assertEqual(status,0,(report.get("error"),report["criteria"],
                [(t["label"],t["answer"]) for t in report["turns"]]))
            self.assertEqual(len(report["criteria"]),12)
            self.assertTrue(all(report["criteria"].values()))
            self.assertTrue(report["baseline_classification_checks"]["approved"])
            self.assertEqual(report["contestacao_resultado"],"revalidada")
            self.assertEqual(report["context_attribute_checks"],{"meaningful":True,"persisted":True})
            self.assertEqual(report["context_overview_checks"],{"meaningful":True,"persisted":True,"approved":True})
            checks=report["context_overview_recall_checks"]
            self.assertTrue(all(checks[k] for k in ("local_read","same_event","same_value","no_search","unchanged","approved")))
            self.assertEqual(checks["original_event_id"],checks["recalled_event_id"])
            self.assertLessEqual(checks["model_calls"],1)
            self.assertEqual(report["context_entity_checks"],{"persisted":True,"continuity_verified":True})
            captured=next(x for x in report["turns"] if x["label"]=="contexto_atributo")
            self.assertTrue(captured["public_evidence"])
            self.assertIn("loyal",str(captured["public_evidence"]))
            turns={t["label"]:t["trace"] for t in report["turns"]}
            self.assertEqual(turns["lote"]["search_requests"],2)
            self.assertEqual(turns["lote"]["items"][1]["spelling_check"]["result"],"verified")
            self.assertEqual(turns["contexto_reinicio"]["search_requests"],0)
            self.assertEqual(turns["contexto_reinicio"]["items"][0]["event_id"],
                             turns["contexto_atributo"]["items"][0]["event_id"])
            return report if organic else turns
