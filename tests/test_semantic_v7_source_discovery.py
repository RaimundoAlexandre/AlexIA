"""Source discovery, independently attributed documents and offline continuity."""
import sqlite3
import unittest
from dataclasses import replace
from unittest.mock import Mock, patch

from backend.memory.semantic_v7.engine import Coordinator, Store, Target
from backend.memory.semantic_v7.transport import Tavily, select_text, explicit_primary_links, public_reference_url
from test_semantic_v7_engine import numbered_mock
from test_semantic_v7_engine import attribute, item, review, envelope, semantic_plan


class SourceDiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.t=replace(Target(**item("Nimbo")),scope="Horizonte Azul",property="personalidade",
                       category="",subcategory="")
        self.url="https://publisher-document.com/guides/nimbo.pdf"
        self.article="https://en.wikipedia.org/wiki/Nimbo"
        self.title="Nimbo (Horizonte Azul)"
        self.raw=("Nimbo is a character in Horizonte Azul by Aurora Studio. "
                  "The novel describes Nimbo as adventurous.\n\n"
                  f"[Official character guide]({self.url}) by Aurora Studio.\n")
        self.first={"results":[{"url":self.article,"title":self.title,
                                "content":"Nimbo is a character in Horizonte Azul by Aurora Studio.", "raw_content":self.raw}]}
        self.extracted={"results":[{"url":self.url,"title":"Horizonte Azul — guide",
            "raw_content":"Aurora Studio\n\n# Nimbo\nAventuroso e leal aos companheiros.\n\n© Aurora Studio."}]}

    def test_attributed_primary_is_fetched_exactly_and_verified(self):
        search=Tavily("fake")
        db=sqlite3.connect(":memory:");self.addCleanup(db.close)
        store=Store(db)
        q=numbered_mock(side_effect=[semantic_plan(dict(item("Nimbo"),scope=self.t.scope,property=self.t.property)),
            envelope(attribute("aventureiro","adventurous")),envelope(dict(review(ids=("S1",)),grounded=["S1"])),
            # Newly attributed primary S1, initial reference retained as S2.
            envelope(attribute("Aventuroso e leal","Aventuroso e leal")),envelope(review(ids=("S1",))),
            envelope(dict(slot=1,kind="tipo de entidade",path="entretenimento/filmes_series",source="S1"))])
        with patch("backend.memory.semantic_v7.transport.p._request_json",side_effect=[self.first,self.extracted]) as request:
            r=Coordinator(store,q,search).turn("Qual a personalidade de Nimbo de Horizonte Azul?")
        self.assertEqual(r["items"][0]["status"],"learned",r)
        self.assertEqual(search.calls,2)
        self.assertEqual(request.call_args_list[1].kwargs["payload"]["urls"],[self.url])
        self.assertEqual(r["items"][0]["alternative_research"]["attempts"],["attributed_primary_extract"])
        import json
        saved=store.find(self.t)
        evidence=json.loads(saved["proof"])
        self.assertEqual(evidence[0]["authority"]["referrer"],self.article)
        self.assertEqual(evidence[0]["authority"]["issuer_evidence"],"Aurora Studio")
        memory=Coordinator(Store(db),Mock(return_value='{"mode":"read","ids":[1]}'),Mock(),False)
        result=memory.turn("Qual a personalidade de Nimbo de Horizonte Azul?")
        self.assertEqual(result["items"][0]["event_id"],saved["event_id"])
        memory.search.assert_not_called()

    def test_unattributed_or_unrelated_link_cannot_promote_unknown_publisher(self):
        for raw,title in ((self.raw.replace("Official character guide","Unofficial fan guide"),self.title),
                          (self.raw.replace(" by Aurora Studio.","."),self.title),
                          (self.raw.replace("Nimbo is a character in Horizonte Azul","Another entity is a character in Horizonte Verde"),"Other Character"),
                          (self.raw.replace("by Aurora Studio. The novel","by Other Studio. The novel"),self.title)):
            self.assertFalse(explicit_primary_links(raw,title,self.t,self.article))

    def test_primary_requires_exact_url_and_issuer_in_document(self):
        for row in (dict(self.extracted["results"][0],url="https://different-publisher.com/guide.pdf"),
                    dict(self.extracted["results"][0],raw_content="Nimbo is adventurous. No issuer is stated.")):
            search=Tavily("fake")
            with patch("backend.memory.semantic_v7.transport.p._request_json",
                       side_effect=[self.first,{"results":[row]},{"results":[]}] ):
                search(self.t)
                self.assertFalse(search.retry(self.t))
                self.assertEqual(search.calls,3)

    def test_public_link_guard(self):
        for url in ("https://127.0.0.1/read","https://localhost/read","https://local.internal/read",
                    "https://example.com/read?token=abc","https://example.com/../read",
                    "https://user@example.com/read","http://example.com/read"):
            self.assertFalse(public_reference_url(url),url)
        self.assertTrue(public_reference_url(self.url))

    def test_title_scope_and_short_heading_are_grounded_in_body(self):
        raw="# Nimbo\nAventuroso e leal aos companheiros.\n# Outro\nOutro personagem tem comportamento oposto."
        text=select_text(raw,"Nimbo Horizonte Azul personalidade",self.t,"Horizonte Azul — guia")
        self.assertIn("Nimbo",text)
        self.assertIn("Aventuroso",text)
        self.assertNotIn("Outro",text)
        self.assertFalse(select_text("Outra entidade é aventureira.",self.t.query(),self.t,self.title))
        self.assertFalse(select_text(raw,self.t.query(),self.t,"Horizonte Verde — guia"))

    def test_promotional_pages_not_independent_attribute_evidence(self):
        search=Tavily("fake")
        promo={"results":[{"url":"https://store.ign.com/blogs/nimbo","title":self.title,
                            "content":"Nimbo from Horizonte Azul is adventurous."},
                          {"url":"https://animenewsnetwork.com/press-release/nimbo","title":self.title,
                            "content":"Nimbo from Horizonte Azul is adventurous."}]}
        with patch("backend.memory.semantic_v7.transport.p._request_json",return_value=promo):
            found=search(self.t)
        self.assertEqual(found,{})
        self.assertEqual(search.last_diagnostics["rejected"]["non_editorial"],4)
        self.assertEqual(search.calls,2)

    def test_alternative_scoped_search_keeps_trusted_catalog_and_focused_query(self):
        search=Tavily("fake")
        response={"results":[{"url":"https://www.gamesradar.com/nimbo","title":self.title,
                              "content":"Nimbo in Horizonte Azul is adventurous."},
                             {"url":"https://arstechnica.com/nimbo","title":self.title,
                              "content":"Nimbo, a character of Horizonte Azul, has an adventurous disposition."},
                             {"url":"https://unknown-site.com/nimbo","title":self.title,
                              "content":"Nimbo in Horizonte Azul is adventurous."}]}
        with patch("backend.memory.semantic_v7.transport.p._request_json",return_value=response) as request:
            found=search.retry(replace(self.t,claim="inventado"))
        self.assertEqual(len(found),2)
        payload=request.call_args.kwargs["payload"]
        self.assertIn("gamesradar.com",payload["include_domains"])
        self.assertIn('"Nimbo"',payload["query"])
        self.assertNotIn("inventado",payload["query"])
        self.assertEqual(search.calls,1)

if __name__=="__main__":
    unittest.main()
