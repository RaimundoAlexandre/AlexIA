"""Main chat route, real app SQLite, scripted inference/search."""
from unittest.mock import Mock, patch

from offline_routes import OfflineRouteTestCase
from test_knowledge_intake import IntakeRouteTests
from test_semantic_v7_engine import numbered_fixture
from test_semantic_v7_engine import attribute, item, model_plan, envelope, proposal, review, SOURCES
from backend.api import routes
from backend.core.database import connect
from backend.memory.semantic_v7 import integration
from backend.providers import local


class RouteTests(OfflineRouteTestCase):
    setUp = IntakeRouteTests.setUp
    send = IntakeRouteTests.send

    def test_learning_correction_and_recall_on_main_route(self):
        config = dict(semantic_v7_enabled=True, model_path="Modelos/Geral/Qwen3.5-4B-Q4_K_M.gguf",
                      port=8081, context_size=4096)
        model = Mock(side_effect=[model_plan(item()), envelope(proposal()), envelope(review()),
                                  '{"mode":"review","ids":[1]}',
                                  envelope(proposal(),), envelope(review(ids=("S1",))),
                                  '{"mode":"review","ids":[1]}',
                                  envelope(proposal(value="New Author")), envelope(review()),
                                  '{"mode":"read","ids":[1]}'])
        model.calls = 0
        def sources(t):
            return {k: dict(v, text=v["text"].replace("Public Author", "New Author"))
                    for k,v in SOURCES.items()} if model.call_count > 6 else SOURCES
        search = Mock(side_effect=sources)
        search.calls = 0
        with (patch.object(routes,"load_local_config",return_value=config),
              patch.object(local,"ensure_local_server"),
              patch.object(integration,"guard_resources"),
              patch.object(integration,"Qwen",return_value=model),
              patch.object(integration,"Tavily",return_value=search),
              patch.object(integration.providers,"_tavily_key",return_value="test")):
            first = self.send("Quem criou Example?")
            self.assertIn("Public Author",first["assistant_message"])
            inconclusive = self.send("Você errou, verifique.")
            self.assertIn("último conhecimento validado",inconclusive["assistant_message"])
            trace=inconclusive["research_metadata"]["semantic_v7"]
            self.assertEqual(trace["items"][0]["status"],"retained")
            self.assertEqual(trace["retrieval"]["retained_event_ids"],[1])
            second = self.send("Você errou, verifique.")
            self.assertIn("New Author",second["assistant_message"])
            self.config["mode"]="local"
            third = self.send("Quem criou Example?",2)
            self.assertIn("New Author",third["assistant_message"])
            self.assertEqual(third["source"],"sinapse")
            self.assertEqual(search.call_count,3)
            self.search.assert_not_called()
            self.model.assert_not_called()
        with connect(self.path) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM sinapse_v7_facts").fetchone()[0],1)
            self.assertEqual(db.execute("SELECT count(*) FROM sinapse_v7_events").fetchone()[0],2)
            self.assertEqual(db.execute("SELECT count(*) FROM sinapse_learned_facts").fetchone()[0],0)

    def test_import_legacy_and_recall_through_main_route(self):
        import json
        from datetime import date
        day=date.today().isoformat()
        row=("geografia","paises","brasil","public_capital",json.dumps("Brasília"),
             json.dumps(["https://pt.wikipedia.org/wiki/Brasil","https://www.britannica.com/topic/Brasil"]),day)
        with connect(self.path) as db:
            db.execute("INSERT INTO sinapse_learned_facts VALUES(?,?,?,?,?,?,?,?,'verified')",(*row,day))
            db.execute("INSERT INTO sinapse_learned_events VALUES(?,?,?,?,?,?,?,'accepted')",row)
        config=dict(semantic_v7_enabled=True,model_path="Modelos/Geral/Qwen3.5-4B-Q4_K_M.gguf",
                    port=8081,context_size=4096)
        model=Mock(return_value='{"mode":"read","ids":[1]}')
        model.calls=1
        search=Mock(side_effect=AssertionError("network"))
        search.calls=0
        self.config["mode"]="local"
        with (patch.object(routes,"load_local_config",return_value=config),
              patch.object(local,"ensure_local_server"),
              patch.object(integration,"guard_resources"),
              patch.object(integration,"Qwen",return_value=model),
              patch.object(integration,"Tavily",return_value=search)):
            first=self.send("Qual é a capital do Brasil?")
            second=self.send("Qual é a capital do Brasil?",2)
        self.assertIn("Brasília",first["assistant_message"])
        self.assertEqual(first["research_metadata"]["semantic_v7"]["migration"]["imported"],1)
        self.assertEqual(second["research_metadata"]["semantic_v7"]["migration"]["status"],"unchanged")
        self.assertEqual(second["source"],"sinapse")
        search.assert_not_called()
        with connect(self.path) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM sinapse_v7_events").fetchone()[0],1)
            self.assertEqual(db.execute("SELECT count(*) FROM sinapse_learned_facts").fetchone()[0],1)

    def test_contextual_research_attribute_and_alias_on_main_route(self):
        import json
        config=dict(semantic_v7_enabled=True,model_path="Modelos/Geral/Qwen3.5-4B-Q4_K_M.gguf",
                    port=8081,context_size=4096)
        scope="Horizonte Azul (Horizonte Blue)"
        def inference(stage,prompt,data):
            if stage in {"interpret","interpret_facts"}:
                return model_plan(dict(item("Nimbo"),scope=scope))
            if stage=="select_memory":
                selected=[r["id"] for r in data["memory"] if r["property"].casefold()=="material"]
                return json.dumps(dict(mode="read",ids=selected)) if selected else '{"mode":"other","ids":[]}'
            if stage=="match":
                return envelope(*[dict(slot=r["slot"],id=None) for r in data])
            if stage=="attribute":
                rows=[]
                for r in data:
                    value="madeira" if r["property"].casefold()=="material" else "Public Author"
                    rows.append(attribute(value,value,value,slot=r["slot"]))
                return numbered_fixture(stage,data,envelope(*rows))
            if stage=="review":
                return envelope(*[review(r["slot"]) for r in data])
            raise AssertionError(stage)
        model=Mock(side_effect=inference)
        model.calls=0
        def sources(t):
            if t.property.casefold()=="material":
                return {k:dict(v,text=("O protótipo Nimbo da obra Horizonte Azul usa madeira em sua estrutura."
                                      if k=="S1" else "A madeira compõe o Nimbo, objeto de Horizonte Azul."))
                        for k,v in SOURCES.items()}
            return {k:dict(v,text=v["text"].replace("Example","Nimbo")+" Horizonte Azul.") for k,v in SOURCES.items()}
        search=Mock(side_effect=sources)
        search.calls=0
        with (patch.object(routes,"load_local_config",return_value=config),
              patch.object(local,"ensure_local_server"),
              patch.object(integration,"guard_resources"),
              patch.object(integration,"Qwen",return_value=model),
              patch.object(integration,"Tavily",return_value=search),
              patch.object(integration.providers,"_tavily_key",return_value="test")):
            first=self.send("Quem criou Nimbo de Horizonte Azul (Horizonte Blue)?")
            self.assertIn("Public Author",first["assistant_message"])
            retry=self.send("Consegue pesquisar?")
            self.assertIn("context_research",retry["research_metadata"]["semantic_v7"]["events"])
            self.send("Obrigado!")
            learned=self.send("Material.")
            fact=learned["research_metadata"]["semantic_v7"]["items"][0]
            self.assertEqual(fact["value"],"madeira")
            self.assertEqual(fact["status"],"learned")
            self.config["mode"]="local"
            recalled=self.send("Qual é o material de Nimbo de Horizonte Blue?",2)
            r=recalled["research_metadata"]["semantic_v7"]["items"][0]
            self.assertEqual(r["status"],"local")
            self.assertEqual(r["event_id"],fact["event_id"])
            self.assertEqual(search.call_count,3)
        self.search.assert_not_called()
        with connect(self.path) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM sinapse_v7_facts").fetchone()[0],2)
            self.assertEqual(db.execute("SELECT count(*) FROM sinapse_learned_facts").fetchone()[0],0)
