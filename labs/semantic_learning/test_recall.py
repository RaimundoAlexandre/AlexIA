"""Regression checks for the isolated lab. Scripted model, real SQLite."""
from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from engine import Coordinator, Store, Target, identity_data
from test_engine import item, model_plan, SOURCES

READ='{"mode":"read","ids":[1]}'
OK='{"complete":true,"review_slots":[]}'


class RecallTest(unittest.TestCase):
    def setUp(self):
        directory=tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path=Path(directory.name)/"isolated.sqlite3"
        self.store=Store(self.path)
        self.addCleanup(self.store.close)
        self.t=Target(**item("Neblina"))
        self.proof=list(SOURCES.values())
        self.store.save(self.t,"Versão A",self.proof)
        self.deny=Mock(side_effect=AssertionError("search forbidden"))

    def lookup(self,msg,prev=()):
        return [t.subject for t,_,_ in self.store.retrieve(msg,prev)[0]]

    def test_order_and_contents(self):
        self.store.save(replace(self.t,subject="Vento"),"Versão B",self.proof)
        order=[]
        original=self.store.retrieve
        def lookup(*args):
            order.append("lookup")
            return original(*args)
        def model(stage,prompt,data):
            order.append(stage)
            if stage=="select_memory":
                self.assertEqual([x["value"] for x in data["memory"]],["Versão A"])
                self.assertNotIn("Versão B",str(data))
                return READ
            return OK
        with patch.object(self.store,"retrieve",side_effect=lookup):
            r=Coordinator(self.store,model,self.deny,False).turn("Quem criou Neblina?")
        self.assertEqual(order,["lookup","select_memory","coverage"])
        self.assertEqual(r["retrieval"]["used_event_ids"],[1])
        self.assertEqual(r["events"][-1],"local_read")
        self.assertIn("Versão A",r["answer"])

    def test_other_connection_sees_insert_and_update(self):
        reader=Store(self.path)
        self.addCleanup(reader.close)
        self.store.save(replace(self.t,subject="Vento"),"Versão B",self.proof)
        self.store.save(self.t,"Versão C",self.proof)
        r=Coordinator(reader,Mock(side_effect=['{"mode":"read","ids":[2,1]}',OK]),self.deny,False).turn(
            "Quem criou Neblina e Vento?")
        self.assertEqual(sorted(r["retrieval"]["used_event_ids"]),[2,3])
        self.assertNotIn("Versão A",r["answer"])
        self.assertIn("Versão C",r["answer"])
        self.assertIn("Versão B",r["answer"])

    def test_privacy_before_lookup(self):
        with patch.object(self.store,"retrieve",side_effect=AssertionError()):
            r=Coordinator(self.store,self.deny,self.deny).turn("Meu e-mail é teste@example.invalid")
        self.assertEqual(r["events"],[])
        self.assertEqual(r["status"],"private_or_limit")

    def test_contested_and_expired_not_presented(self):
        self.store.contest(self.t)
        self.assertEqual(self.lookup("Neblina"),[])
        self.store.save(self.t,"Versão B",self.proof)
        with patch("engine.fresh",return_value=False):
            self.assertEqual(self.lookup("Neblina"),[])
        self.assertEqual(self.lookup("Neblina"),["Neblina"])

    def test_journal_mismatch_stops_before_inference(self):
        self.store.db.execute("UPDATE facts SET value='Inválido'")
        r=Coordinator(self.store,self.deny,self.deny).turn("Neblina?")
        self.assertEqual(r["status"],"memory_error")

    def test_topical_change_and_pronoun(self):
        prior=[identity_data(self.t)]
        self.assertEqual(self.lookup("E quem foi seu criador?",prior),["Neblina"])
        for msg in ("Muito obrigado!", "Neblinas", "Você errou sobre Horizonte.", "Quem é o criador de Vento?"):
            self.assertEqual(self.lookup(msg,prior),[])

    def test_homonyms_and_fts_fallback(self):
        for scope in ("Céu","Oceano"):
            self.store.save(replace(self.t,subject="Lua",scope=scope),scope,self.proof)
        for use_fts in (self.store.lookup.fts,False):
            self.store.lookup.fts=use_fts
            self.assertEqual(self.lookup("Quem criou Lua?"),[])
            r=self.store.retrieve('Lua em Ceu? " OR *',[])[0]
            self.assertEqual([(t.scope,v) for t,v,_ in r],[("Céu","Céu")])

    def test_unknown_id_and_new_property(self):
        different=dict(item("Neblina"),property="data")
        q=Mock(side_effect=['{"mode":"read","ids":[8]}',model_plan(different),OK,
                            '{"items":[{"slot":1,"id":null}]}'])
        r=Coordinator(self.store,q,self.deny,False).turn("Quando surgiu Neblina?")
        self.assertIn("selection_rejected",r["events"])
        self.assertEqual(r["status"],"partial")
        self.assertNotIn("Versão A",r["answer"])

    def test_scope_cannot_be_claim_or_unmentioned_invention(self):
        q=Mock(side_effect=[model_plan(dict(item("Vento",claim="Bruma"),scope="Bruma"),
                                       dict(item("Gelo"),scope="Inventado")),OK])
        r=Coordinator(self.store,q,self.deny,False).turn("Vento foi criado por Bruma. Quem criou Gelo?")
        self.assertEqual([x["scope"] for x in r["items"]],["",""])

    def test_round_robin(self):
        for x in range(8):
            self.store.save(replace(self.t,property=f"campo {x}"),"Resposta",self.proof)
        self.store.save(replace(self.t,subject="Vento"),"Versão B",self.proof)
        subjects=self.lookup("Neblina e Vento?")
        self.assertEqual(set(subjects),{"Neblina","Vento"})
        self.assertEqual(len(subjects),4)

    def test_retry_when_unknown_entity_is_treated_as_ambiguous(self):
        q=Mock(side_effect=[json.dumps(dict(action="clarify",reply="É uma obra fictícia?")),
                            model_plan(item("Vento")),OK])
        r=Coordinator(self.store,q,self.deny,False).turn("Quem criou Vento?")
        self.assertEqual(r["items"][0]["status"],"offline")
        self.assertIn("plan_rejected:check_ambiguity",r["events"])

    def test_correction_misread_by_selector_is_rechecked_without_value_hint(self):
        q=Mock(side_effect=[READ,'{"complete":true,"review_slots":[1]}'])
        search=Mock(return_value={})
        r=Coordinator(self.store,q,search).turn("Você errou sobre o criador de Neblina.")
        second=q.call_args_list[1].args[2]
        self.assertNotIn("Versão A",str(second))
        self.assertNotIn("review",str(second))
        self.assertIn("review_recovered",r["events"])
        search.assert_called_once()
        self.assertTrue(self.store.is_contested(self.t))
        self.assertNotIn("Versão A",r["answer"])

    def test_dispute_in_batch_does_not_contest_other_fact(self):
        other=replace(self.t,subject="Vento")
        self.store.save(other,"Versão B",self.proof)
        q=Mock(side_effect=['{"mode":"review","ids":[1,2]}','{"complete":true,"review_slots":[1]}'])
        search=Mock(return_value={})
        r=Coordinator(self.store,q,search).turn("Confirme o autor de Neblina e diga o de Vento.")
        self.assertEqual(search.call_count,1)
        self.assertTrue(self.store.is_contested(self.t))
        self.assertFalse(self.store.is_contested(other))
        self.assertIn("Versão B",r["answer"])
