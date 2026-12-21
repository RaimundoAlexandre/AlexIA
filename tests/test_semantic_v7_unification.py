"""Migration uses real SQLite and the original evidence validators, without a model."""
import json
import sqlite3
from datetime import date, timedelta
import unittest
from unittest.mock import Mock

from backend.memory import knowledge_general as g, knowledge_learning as f, knowledge_municipal as m
from backend.memory.semantic_v7.engine import Coordinator, Store, Target
from backend.memory.semantic_v7.legacy import migrate
from test_semantic_v7_engine import SOURCES, item

class UnificationTest(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.row_factory=sqlite3.Row
        f.ensure_learning_schema(self.db)
        self.today=date.today().isoformat()
        self.store=Store(self.db)

    def seed(self,category,subcategory,subject,relation,value,source,day=None,state="verified",journal=True):
        row=(category,subcategory,subject,relation,value,source,day or self.today)
        with self.db:
            self.db.execute("INSERT INTO sinapse_learned_facts VALUES(?,?,?,?,?,?,?,?,?)",(*row,day or self.today,state))
            if journal:
                self.db.execute("INSERT INTO sinapse_learned_events VALUES(?,?,?,?,?,?,?,?)",(*row,"accepted"))

    def creator(self,**kwargs):
        self.seed("tecnologia","software","python","public_creator",json.dumps("Guido van Rossum"),
                  json.dumps(["https://en.wikipedia.org/wiki/Python","https://www.britannica.com/topic/Python"]),**kwargs)

    def test_every_legacy_format_preserves_provenance_and_date(self):
        self.creator()
        self.seed("historia","acontecimentos","lego.com","foundation_year",1932,"https://www.lego.com/aboutus/history")
        self.seed("geografia","cidades","fortaleza, CE","municipal_state_capital",json.dumps("CE"),
                  "https://www.fortaleza.ce.gov.br/a-cidade")
        self.seed("educacao","literatura","dom casmurro","universal:autor",
                  json.dumps(dict(property="autor",value="Machado de Assis",volatility="stable")),
                  json.dumps([dict(url="https://en.wikipedia.org/wiki/Dom_Casmurro",quote="Dom Casmurro was written by Machado de Assis.",official=False),
                              dict(url="https://www.britannica.com/topic/Dom-Casmurro",quote="Machado de Assis é o autor de Dom Casmurro.",official=False)]))
        before=[tuple(r) for r in self.db.execute("SELECT * FROM sinapse_learned_facts")]
        result=migrate(self.store)
        self.assertEqual(result["imported"],4,result)
        records=list(self.db.execute("SELECT * FROM sinapse_v7_facts"))
        self.assertEqual(len(records),4)
        self.assertTrue(all(r["verified"].startswith(self.today) for r in records))
        self.assertTrue(all(s["origin"]=="legacy" for r in records for s in json.loads(r["proof"])))
        self.assertEqual(before,[tuple(r) for r in self.db.execute("SELECT * FROM sinapse_learned_facts")])
        self.assertEqual(migrate(self.store),{"status":"unchanged"})
        self.assertEqual(self.db.execute("SELECT count(*) FROM sinapse_v7_events").fetchone()[0],4)
        deny=Mock(side_effect=AssertionError("network"))
        result=Coordinator(self.store,Mock(return_value='{"mode":"read","ids":[1]}'),deny,False).turn("Quem criou Python?")
        self.assertEqual(result["items"][0]["value"],"Guido van Rossum")
        self.assertEqual(result["items"][0]["status"],"local")
        deny.assert_not_called()

    def test_invalid_expired_or_unjournaled_never_imported(self):
        self.creator(journal=False)
        self.seed("historia","acontecimentos","lego.com","foundation_year",1932,"https://www.lego.com/aboutus/history",
                  day=(date.today()-timedelta(days=400)).isoformat())
        self.seed("geografia","cidades","fortaleza, CE","municipal_state_capital",json.dumps("CE"),
                  "https://www.fortaleza.ce.gov.br/a-cidade",state="contested")
        self.assertEqual(migrate(self.store)["imported"],0)
        self.assertEqual(self.db.execute("SELECT count(*) FROM sinapse_v7_facts").fetchone()[0],0)
        self.assertEqual(self.db.execute("SELECT count(*) FROM sinapse_learned_facts").fetchone()[0],3)

    def test_native_authority_and_legacy_dirty_invalidation(self):
        self.creator()
        migrate(self.store)
        t=Target(**item("Python"))
        self.assertFalse(self.store.is_contested(t))
        with self.db:
            self.db.execute("UPDATE sinapse_learned_facts SET state='contested'")
        self.assertEqual(migrate(self.store)["blocked"],1)
        self.assertTrue(self.store.is_contested(t))
        self.store.save(t,"New Author",list(SOURCES.values()))
        with self.db:
            self.db.execute("UPDATE sinapse_learned_facts SET state='verified'")
        self.assertEqual(migrate(self.store)["preserved"],1)
        self.assertEqual(self.store.find(t)["value"],"New Author")
        self.assertFalse(self.store.is_contested(t))

    def test_removed_legacy_proof_invalidates_import_not_native(self):
        self.creator()
        migrate(self.store)
        with self.db:
            self.db.execute("DELETE FROM sinapse_learned_events")
        self.assertEqual(migrate(self.store)["blocked"],1)
        self.assertTrue(self.store.is_contested(Target(**item("Python"))))

    def test_curated_specialist_answer_is_not_regressed(self):
        from unittest.mock import patch
        from backend.memory.semantic_v7 import integration
        from backend.memory.sinapse import Consultation
        analysis=Mock(explicit_search_requested=False,requires_web_search=False,
                      requires_current_information=False,requires_conversation_context=False,
                      intent="general_question")
        with (patch.object(integration,"guard_resources"),
              patch.object(integration,"Qwen",side_effect=AssertionError("inference")),
              patch.object(integration,"Tavily",side_effect=AssertionError("search")),
              patch.object(integration.sinapse,"consult",return_value=Consultation(verified_answer="Resposta validada"))):
            result=integration.run(self.db,"Explique o conceito.",{},[],[],online=False,analysis=analysis)
        self.assertEqual(result["answer"],"Resposta validada")
        self.assertTrue(result["retrieval"]["curated"])

    def test_duplicate_same_identity_is_imported_only_once(self):
        self.creator()
        self.seed("tecnologia","software","python","universal:criador",
                  json.dumps(dict(property="criador",value="Guido van Rossum",volatility="stable")),
                  json.dumps([dict(url="https://en.wikipedia.org/wiki/Python",quote="Python was created by Guido van Rossum.",official=False),
                              dict(url="https://www.britannica.com/topic/Python",quote="Guido van Rossum criou Python.",official=False)]))
        result=migrate(self.store)
        self.assertEqual(result["imported"],1,result)
        self.assertEqual(self.db.execute("SELECT count(*) FROM sinapse_v7_facts").fetchone()[0],1)
        self.assertEqual(self.db.execute("SELECT count(*) FROM sinapse_learned_facts").fetchone()[0],2)

    def test_migration_rollback_and_retry_preserves_archive(self):
        from unittest.mock import patch
        self.creator()
        self.seed("historia","acontecimentos","lego.com","foundation_year",1932,"https://www.lego.com/aboutus/history")
        original=self.store.write_verified
        calls=[]
        def write(*args):
            calls.append(True)
            if len(calls)==2:
                raise sqlite3.OperationalError("simulated migration failure")
            return original(*args)
        with patch.object(self.store,"write_verified",side_effect=write):
            with self.assertRaises(sqlite3.OperationalError):
                migrate(self.store)
        self.assertEqual(self.db.execute("SELECT count(*) FROM sinapse_v7_events").fetchone()[0],0)
        self.assertEqual(self.db.execute("SELECT count(*) FROM sinapse_learned_facts").fetchone()[0],2)
        self.assertEqual(migrate(self.store)["imported"],2)
