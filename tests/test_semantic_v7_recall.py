"""Regression checks for the isolated lab. Scripted model, real SQLite."""
from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from backend.memory.semantic_v7.engine import Coordinator, Target, identity_data
from test_semantic_v7_engine import Store
from test_semantic_v7_engine import item, model_plan, SOURCES

READ='{"mode":"read","ids":[1]}'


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
            raise AssertionError("unexpected extra inference")
        with patch.object(self.store,"retrieve",side_effect=lookup):
            r=Coordinator(self.store,model,self.deny,False).turn("Quem criou Neblina?")
        self.assertEqual(order,["lookup","select_memory"])
        self.assertEqual(r["retrieval"]["used_event_ids"],[1])
        self.assertEqual(r["events"][-1],"local_read")
        self.assertIn("Versão A",r["answer"])

    def test_other_connection_sees_insert_and_update(self):
        reader=Store(self.path)
        self.addCleanup(reader.close)
        self.store.save(replace(self.t,subject="Vento"),"Versão B",self.proof)
        self.store.save(self.t,"Versão C",self.proof)
        r=Coordinator(reader,Mock(side_effect=['{"mode":"read","ids":[2,1]}']),self.deny,False).turn(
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
        with patch("backend.memory.semantic_v7.engine.fresh",return_value=False):
            self.assertEqual(self.lookup("Neblina"),[])
        self.assertEqual(self.lookup("Neblina"),["Neblina"])

    def test_journal_mismatch_stops_before_inference(self):
        self.store.db.execute("UPDATE sinapse_v7_facts SET value='Inválido'")
        r=Coordinator(self.store,self.deny,self.deny).turn("Neblina?")
        self.assertEqual(r["status"],"memory_error")

    def test_topical_change_and_pronoun(self):
        prior=[identity_data(self.t)]
        self.assertEqual(self.lookup("E quem foi seu criador?",prior),["Neblina"])
        for msg in ("Muito obrigado!", "Neblinas", "Você errou sobre Horizonte.", "Você errou sobre horizonte.", "Quem é o criador de Vento?"):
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
        q=Mock(side_effect=['{"mode":"read","ids":[8]}',model_plan(different),
                            '{"items":[{"slot":1,"id":null}]}'])
        r=Coordinator(self.store,q,self.deny,False).turn("Quando surgiu Neblina?")
        self.assertIn("selection_rejected",r["events"])
        self.assertEqual(r["status"],"partial")
        self.assertNotIn("Versão A",r["answer"])

    def test_scope_cannot_be_claim_or_unmentioned_invention(self):
        q=Mock(side_effect=[model_plan(dict(item("Vento",claim="Bruma"),scope="Bruma"),
                                       dict(item("Gelo"),scope="Inventado"))])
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
                            model_plan(item("Vento"))])
        r=Coordinator(self.store,q,self.deny,False).turn("Quem criou Vento?")
        self.assertEqual(r["items"][0]["status"],"offline")
        self.assertIn("plan_rejected:check_ambiguity",r["events"])

    def test_explicit_correction_misread_as_read_still_requires_proof(self):
        q=Mock(return_value=READ)
        search=Mock(return_value={})
        r=Coordinator(self.store,q,search).turn("Você errou sobre o criador de Neblina.")
        self.assertEqual(q.call_count,1)
        self.assertTrue(r["items"][0]["review"])
        search.assert_called_once()
        self.assertFalse(self.store.is_contested(self.t))
        self.assertIn("último conhecimento validado",r["answer"])
        self.assertEqual(r["items"][0]["status"],"retained")

    def test_dispute_in_batch_does_not_contest_other_fact(self):
        other=replace(self.t,subject="Vento")
        self.store.save(other,"Versão B",self.proof)
        q=Mock(side_effect=['{"mode":"review","ids":[1,2]}',
                            model_plan(item("Neblina",review=True),item("Vento"))])
        search=Mock(return_value={})
        r=Coordinator(self.store,q,search).turn("Confirme o autor de Neblina e diga o de Vento.")
        self.assertEqual(search.call_count,1)
        self.assertFalse(self.store.is_contested(self.t))
        self.assertFalse(self.store.is_contested(other))
        self.assertIn("Versão B",r["answer"])

    def test_two_known_subjects_cannot_silently_drop_second(self):
        self.store.save(replace(self.t,subject="Vento"),"Versão B",self.proof)
        q=Mock(side_effect=[READ,model_plan(item("Neblina"),item("Vento"))])
        r=Coordinator(self.store,q,self.deny,False).turn("Quem criou Neblina e qual é o autor de Vento?")
        self.assertEqual(r["status"],"verified")
        self.assertEqual(sorted(r["retrieval"]["used_event_ids"]),[1,2])
        self.assertEqual(r["model_calls"],2)

    def test_new_subject_cannot_use_unrelated_history(self):
        q=Mock(return_value=model_plan(item("Neblina")))
        c=Coordinator(self.store,q,self.deny,False)
        c.history=[{"user":"Quem criou Neblina?","assistant":"Versão A"}]
        r=c.turn("Quem criou Horizonte?")
        self.assertEqual(r["status"],"interpretation_failed")
        self.assertNotIn("Versão A",r["answer"])
        self.assertNotIn("local_read",r["events"])

    def test_verified_correction_and_read_after_new_python_process(self):
        import os
        import subprocess
        import sys
        from test_semantic_v7_engine import envelope, proposal, review
        sources={k:dict(v,text=v["text"].replace("Example","Neblina").replace("Public Author","New Author"))
                 for k,v in SOURCES.items()}
        q=Mock(side_effect=['{"mode":"review","ids":[1]}',
                            envelope(proposal(value="New Author")),envelope(review())])
        r=Coordinator(self.store,q,Mock(return_value=sources)).turn("Você errou sobre Neblina. Verifique novamente.")
        self.assertEqual(r["items"][0]["status"],"updated")
        self.assertEqual(r["model_calls"],3)
        script=(
            'import sys,json,sqlite3; from backend.memory.semantic_v7.engine import Store,Coordinator; from unittest.mock import Mock; '
            's=Store(sqlite3.connect(sys.argv[1])); q=Mock(return_value=\'{"mode":"read","ids":[1]}\'); '
            'r=Coordinator(s,q,Mock(side_effect=AssertionError("network")),False).turn("Quem criou Neblina?"); '
            'print(json.dumps(r)); s.close()'
        )
        lab=Path(__file__).resolve().parent
        proc=subprocess.run([sys.executable,"-B","-c",script,str(self.path)],
                            cwd=lab,env=dict(os.environ,PYTHONPATH=str(lab.parent)),
                            capture_output=True,text=True,check=True,timeout=30)
        recovered=json.loads(proc.stdout)
        self.assertEqual(recovered["items"][0]["value"],"New Author")
        self.assertEqual(recovered["retrieval"]["used_event_ids"],[2])
        self.assertEqual(recovered["events"],["sinapse_lookup","select_memory","memory_plan","local_read"])
        self.assertEqual(recovered["model_calls"],1)


    def test_contextual_question_misclassified_as_review_does_not_research(self):
        q=Mock(return_value='{"mode":"review","ids":[1]}')
        c=Coordinator(self.store,q,self.deny,False)
        c.last_targets=[identity_data(self.t)]
        r=c.turn("E quem foi mesmo seu criador?")
        self.assertEqual(r["items"][0]["status"],"local")
        self.assertEqual(r["search_calls"],0)
        self.assertFalse(r["items"][0]["review"])

    def test_neutral_continuation_does_not_revalidate_fresh_fact(self):
        for text in ("Quero saber mais sobre ela.","Me fale mais sobre isso.","Pode explicar um pouco mais?"):
            for via_plan in (False,True):
                with self.subTest(text=text,via_plan=via_plan):
                    q=Mock(side_effect=['{"mode":"other","ids":[]}',model_plan(item("Neblina",review=True))]
                           if via_plan else ['{"mode":"review","ids":[1]}'])
                    c=Coordinator(self.store,q,self.deny,True)
                    c.last_targets=[identity_data(self.t)]
                    c.history=[{"user":"Quem criou Neblina?","assistant":"Neblina foi criada por Versão A."}]
                    r=c.turn(text)
                    self.assertEqual(r["items"][0]["status"],"local",r)
                    self.assertFalse(r["items"][0]["review"])
                    self.assertEqual(r["items"][0]["event_id"],self.store.find(self.t)["event_id"])
                    self.deny.assert_not_called()

    def test_explicit_followup_verification_still_searches(self):
        for text in ("Consegue pesquisar?","Tem certeza?","Me fale mais sobre ela, confirme a informação."):
            with self.subTest(text=text):
                search=Mock(return_value={})
                c=Coordinator(self.store,Mock(return_value='{"mode":"review","ids":[1]}'),search)
                c.last_targets=[identity_data(self.t)]
                c.history=[{"user":"Quem criou Neblina?","assistant":"Neblina foi criada por Versão A."}]
                r=c.turn(text)
                search.assert_called_once()
                self.assertTrue(r["items"][0]["review"])

    def test_contested_fact_does_not_get_reused_on_neutral_followup(self):
        self.store.contest(self.t)
        search=Mock(return_value={})
        c=Coordinator(self.store,Mock(return_value=model_plan(item("Neblina",review=True))),search)
        c.last_targets=[identity_data(self.t)]
        c.history=[{"user":"Quem criou Neblina?","assistant":"Neblina foi criada por Versão A."}]
        r=c.turn("Quero saber mais sobre ela.")
        search.assert_called_once()
        self.assertNotEqual(r["items"][0]["status"],"local")

    def test_neutral_followup_with_expired_or_new_fact_still_searches(self):
        for expired in (True,False):
            with self.subTest(expired=expired):
                search=Mock(return_value={})
                target=dict(item("Neblina",review=True),property="criador" if expired else "data de lançamento")
                plan=model_plan(target)
                q=Mock(side_effect=[plan] if expired else ['{"mode":"other","ids":[]}',plan,'{"items":[{"slot":1,"id":null}]}'])
                c=Coordinator(self.store,q,search)
                c.last_targets=[identity_data(self.t)]
                c.history=[{"user":"Quem criou Neblina?","assistant":"Neblina foi criada por Versão A."}]
                with patch("backend.memory.semantic_v7.engine.fresh",return_value=not expired):
                    r=c.turn("Quero saber mais sobre ela.")
                search.assert_called_once()
                self.assertEqual(search.call_args.args[0].property,target["property"])
                self.assertNotEqual(r["items"][0]["status"],"local")

    def test_disagreeing_assertion_misclassified_as_read_still_requires_verification(self):
        q=Mock(return_value=READ)
        search=Mock(return_value={})
        r=Coordinator(self.store,q,search).turn("Neblina foi criada por Outra Pessoa.")
        self.assertEqual(r["status"],"partial")
        self.assertEqual(search.call_args.args[0].claim,"Outra Pessoa")
        self.assertFalse(self.store.is_contested(self.t))
        self.assertIn("último conhecimento validado",r["answer"])
        self.assertEqual(r["items"][0]["status"],"retained")

    def test_failed_named_correction_clears_unrelated_last_subject(self):
        q=Mock(return_value=model_plan(item("Horizonte"),item("Inexistente")))
        c=Coordinator(self.store,q,self.deny,False)
        c.last_targets=[identity_data(self.t)]
        c.history=[{"user":"Quem criou Neblina?","assistant":"Versão A"}]
        r=c.turn("Você errou sobre Horizonte. Confira novamente.")
        self.assertEqual(r["status"],"partial")
        self.assertEqual([x["subject"] for x in c.last_targets],["Horizonte"])
        # A failure with no valid named target must clear, never fall back to Neblina.
        c.model=Mock(return_value=model_plan(item("Inexistente")))
        r=c.turn("Você errou sobre Bruma. Confira novamente.")
        self.assertEqual(r["status"],"interpretation_failed")
        self.assertEqual(c.last_targets,[])
