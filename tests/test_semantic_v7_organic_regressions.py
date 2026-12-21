"""Organic v22 regressions: real SQLite, simulated Qwen and Tavily transport."""
import sqlite3
import unittest
from dataclasses import replace
from unittest.mock import Mock, patch

from backend.memory.semantic_v7.engine import Coordinator, Store, Target
from backend.memory.semantic_v7.transport import Tavily
from test_semantic_v7_engine import item, model_plan, SOURCES, envelope, proposal, review


class OrganicRegressions(unittest.TestCase):
    def setUp(self):
        db=sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        self.store=Store(db)

    def test_open_description_cannot_become_unsupported_chat_in_either_mode(self):
        for online in (True, False):
            with self.subTest(online=online):
                t=dict(item("Cidade Aurora"),property="descrição")
                q=Mock(side_effect=['{"action":"chat","reply":"Cidade Aurora tem um castelo."}',model_plan(t)])
                search=Mock(return_value={})
                r=Coordinator(self.store,q,search,online).turn("Fale sobre Cidade Aurora.")
                self.assertEqual(r["items"][0]["status"],"no_sources" if online else "offline")
                self.assertNotIn("castelo",r["answer"])
                self.assertEqual(search.call_count,int(online))
                self.assertIn("plan_rejected:check_ambiguity",r["events"])

    def test_mixed_recall_does_not_omit_lowercase_entity_after_period(self):
        t=Target(**item("Romance Aurora"))
        self.store.save(t,"Public Author",list(SOURCES.values()))
        second=dict(item("níquel"),property="símbolo químico")
        q=Mock(side_effect=['{"mode":"read","ids":[1]}',model_plan(item("Romance Aurora"),second)])
        search=Mock()
        r=Coordinator(self.store,q,search,False).turn("Quem criou Romance Aurora? E qual é o símbolo químico do níquel?")
        self.assertEqual([i["status"] for i in r["items"]],["local","offline"])
        self.assertIn("Public Author",r["answer"])
        self.assertIn("níquel",r["answer"])
        search.assert_not_called()

    def test_related_evidence_is_revalidated_without_network_even_offline(self):
        subject="Projeto Aurora"
        old=replace(Target(**item(subject)),property="descrição")
        docs=[dict(SOURCES["S1"],text="Projeto Aurora release date was 2018. The project offers tools for analysis."),
              dict(SOURCES["S2"],text="The public release of Projeto Aurora took place in 2018, after early trials.")]
        self.store.save(old,"Ferramenta de análise",docs)
        current=replace(old,property="data de lançamento")
        q=Mock(side_effect=['{"mode":"other","ids":[]}',model_plan(dict(item(subject),property=current.property)),
                          envelope({"slot":1,"id":None}),envelope(proposal(value="2018")),envelope(review())])
        search=Tavily("fake")
        with patch("backend.memory.semantic_v7.transport.p._request_json") as request:
            r=Coordinator(self.store,q,search,False).turn("Quando foi lançado Projeto Aurora?")
        self.assertEqual(r["items"][0]["status"],"learned",r)
        self.assertEqual(self.store.find(current)["value"],"2018")
        self.assertIn("related_evidence_reused",r["events"])
        self.assertEqual(search.calls,0)
        request.assert_not_called()

    def test_contested_related_evidence_rejected(self):
        old=replace(Target(**item("Projeto Aurora")),property="descrição")
        self.store.save(old,"Ferramenta de análise",[
            dict(SOURCES["S1"],text="Projeto Aurora release date was 2018."),
            dict(SOURCES["S2"],text="The public release of Projeto Aurora took place in 2018.")])
        self.store.contest(old)
        current=replace(old,property="data de lançamento")
        self.assertEqual(self.store.related_evidence(current),[])

    def test_misleading_wiki_label_ranked_after_consistent_article(self):
        t=Target(**item("Aurora"))
        content="Aurora was created by Public Author in a research project."
        rows=[{"url":"https://en.wikipedia.org/wiki/Other_Subject","title":"Aurora","content":content},
              {"url":"https://en.wikipedia.org/wiki/Aurora","title":"Aurora","content":content},
              {"url":"https://www.britannica.com/topic/aurora","title":"Aurora","content":content}]
        search=Tavily("fake")
        with patch("backend.memory.semantic_v7.transport.p._request_json",return_value={"results":rows}):
            found=search(t)
        self.assertIn(rows[1]["url"],{s["url"] for s in found.values()})
        self.assertNotIn(rows[0]["url"],{s["url"] for s in found.values()})

    def test_copy_can_seek_new_evidence_but_conflict_cannot_be_bypassed(self):
        class Search:
            def __init__(self,initial,new):
                self.initial,self.new,self.retries=initial,new,0
                self.last_diagnostics={"attempts":["restricted"]}
            def __call__(self,t):
                return self.initial
            def retry(self,t):
                self.retries+=1
                self.last_diagnostics={"attempts":["evidence_alternative"]}
                return self.new
        for conflict in (False,True):
            with self.subTest(conflict=conflict):
                db=sqlite3.connect(":memory:")
                self.addCleanup(db.close)
                store=Store(db)
                fresh={
                    "S1":dict(url="https://third.org/a",publisher="third.org",official=False,
                              text="Example emerged from a community project led by Public Author."),
                    "S2":dict(url="https://fourth.net/b",publisher="fourth.net",official=False,
                              text="The creator of the open project Example is Public Author, a researcher.")}
                q=Mock(side_effect=[model_plan(item()),envelope(proposal()),
                    envelope(review(conflict=conflict,copied=not conflict)),
                    envelope(proposal()),envelope(review())])
                search=Search(SOURCES,fresh)
                r=Coordinator(store,q,search).turn("Quem criou Example?")
                self.assertEqual(search.retries,0 if conflict else 1,r)
                self.assertEqual(r["items"][0]["status"],"unverified" if conflict else "learned",r)
                if not conflict:
                    self.assertEqual({s["url"] for s in r["items"][0]["sources"]},
                                     {s["url"] for s in fresh.values()})

    def test_title_does_not_displace_more_relevant_passage_for_untyped_fact(self):
        t=replace(Target(**item("Aurora")),property="localização")
        rows=[
            {"url":"https://www.britannica.com/topic/aurora","title":"Aurora",
             "content":"Aurora is discussed in a report about regional architecture."},
            {"url":"https://en.wikipedia.org/wiki/Regional_geography","title":"Regional geography",
             "content":"Aurora is located in the valley. Its location is near the river."},
            {"url":"https://www.bbc.com/aurora","title":"Regional news",
             "content":"Aurora is a settlement located in the northern valley."}]
        with patch("backend.memory.semantic_v7.transport.p._request_json",return_value={"results":rows}):
            result=Tavily("fake")(t)
        self.assertEqual(result["S1"]["url"],rows[1]["url"])

    def test_complementary_search_replaces_duplicate_not_single_source_policy(self):
        t=Target(**item("Example"))
        initial=[
            {"url":"https://en.wikipedia.org/wiki/Example","title":"Example",
             "content":"Example was created by Public Author, a developer."},
            {"url":"https://www.bbc.com/news/example","title":"Example coverage",
             "content":"Example was discussed in a report on other products."}]
        fresh=[
            {"url":"https://pt.wikipedia.org/wiki/Example","title":"Example",
             "content":"Example was created by Public Author, a developer."},
            initial[1],
            {"url":"https://www.britannica.com/topic/example","title":"Example history",
             "content":"Public Author founded Example during a community research project."}]
        q=Mock(side_effect=[model_plan(item()),envelope(proposal()),envelope(review(ids=("S1",))),
                            envelope(proposal()),envelope(review())])
        search=Tavily("fake")
        with patch("backend.memory.semantic_v7.transport.p._request_json",
                   side_effect=[{"results":initial},{"results":fresh}]) as request:
            r=Coordinator(self.store,q,search).turn("Quem criou Example?")
        i=r["items"][0]
        self.assertEqual(i["status"],"learned",r)
        self.assertEqual(search.calls,2)
        payload=request.call_args_list[1].kwargs["payload"]
        self.assertNotIn("pt.wikipedia.org",payload["include_domains"])
        self.assertNotIn("en.wikipedia.org",payload["include_domains"])
        self.assertIn("britannica.com",payload["include_domains"])
        self.assertNotIn("Public Author",payload["query"])
        self.assertEqual(i["alternative_research"]["rejected"]["already_supported_publisher"],1)
        self.assertEqual(i["alternative_research"]["rejected"]["repeated_evidence"],1)
        self.assertEqual({s["url"] for s in i["sources"] if s["id"] in i["accepted_source_ids"]},
                         {initial[0]["url"],fresh[2]["url"]})
        saved=self.store.find(t)
        self.assertEqual(saved["value"],"Public Author")
        offline=Coordinator(self.store,Mock(return_value='{"mode":"read","ids":[1]}'),search,False)
        with patch("backend.memory.semantic_v7.transport.p._request_json") as request:
            recovered=offline.turn("Quem criou Example?")
        self.assertEqual(recovered["items"][0]["event_id"],saved["event_id"])
        request.assert_not_called()

    def test_complementary_search_without_new_publisher_remains_unverified(self):
        initial=[
            {"url":"https://en.wikipedia.org/wiki/Example","content":"Example was created by Public Author, a developer."},
            {"url":"https://www.bbc.com/news/example","content":"Example is mentioned in news about unrelated products."}]
        q=Mock(side_effect=[model_plan(item()),envelope(proposal()),envelope(review(ids=("S1",)))])
        search=Tavily("fake")
        with patch("backend.memory.semantic_v7.transport.p._request_json",return_value={"results":initial}):
            r=Coordinator(self.store,q,search).turn("Quem criou Example?")
        self.assertEqual(r["items"][0]["status"],"unverified")
        self.assertEqual(r["items"][0]["alternative_failure"],"no_new_evidence")
        self.assertEqual(search.calls,2)
        self.assertIsNone(self.store.find(Target(**item())))
        self.assertEqual(q.call_count,3)
