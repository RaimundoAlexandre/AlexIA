"""Context regression with real SQLite, simulated inference and no public network."""
import json
import sqlite3
import unittest
import tempfile
from pathlib import Path
from unittest.mock import Mock, patch

from backend.core.database import initialize_database
from backend.memory.semantic_v7.engine import Coordinator, Store, bounded_history, MAX_CONTEXT_CHARS
from backend.memory.semantic_v7 import integration
from backend.memory.semantic_v7.transport import Qwen
from test_semantic_v7_engine import item, model_plan


def plan(subject, prop="descrição", scope=""):
    return model_plan(dict(item(subject),property=prop,scope=scope))


class ContextRegression(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path=Path(folder.name)/"db.sqlite3"
        initialize_database(path)
        self.db=sqlite3.connect(path)
        self.addCleanup(self.db.close)
        self.db.execute("INSERT INTO conversations(id,title) VALUES(1,'Primeira'),(2,'Outra')")
        self.db.commit()
        self.store=Store(self.db)
        self.search=Mock(return_value={})

    def insert(self, role, text, trace=None, chat=1):
        self.db.execute("INSERT INTO messages(conversation_id,role,content,research_metadata) VALUES(?,?,?,?)",
                        (chat,role,text,json.dumps({"semantic_v7":trace}) if trace else None))
        self.db.commit()

    def engine(self, model):
        c=Coordinator(self.store,model,self.search)
        c.history,c.last_targets=integration.context(self.db,1,999,lambda _:False)
        return c

    def test_work_name_from_assistant_is_context_not_proof(self):
        self.insert("user","Conhece a adaptação do romance Neblina?")
        self.insert("assistant","Sim, a adaptação chama-se Horizonte Azul.",{"status":"chat","targets":[]})
        model=Mock(return_value=plan("Lira","personalidade","Horizonte Azul"))
        c=self.engine(model)
        result=c.turn("Você conhece Lira, uma personagem dessa adaptação?")
        self.assertEqual(result["items"][0]["scope"],"Horizonte Azul")
        self.assertEqual(self.search.call_args.args[0].scope,"Horizonte Azul")
        self.assertEqual(result["items"][0]["status"],"no_sources")
        self.assertEqual(self.db.execute("SELECT count(*) FROM sinapse_v7_facts").fetchone()[0],0)

    def seed_context(self):
        self.insert("user","Estamos falando do romance Horizonte Azul.")
        self.insert("assistant","Entendi.")
        self.insert("user","Conhece Lira, personagem do romance Horizonte Azul?")
        self.insert("assistant","Ainda não consegui confirmar.",{"status":"partial","targets":[
            {"subject":"Lira","scope":"Horizonte Azul","property":"descrição"}]})
        for q,a in (("Certo.","Vamos continuar."),("Você pode explicar?","Sobre qual aspecto?"),
                    ("Quero as características.","Qual característica?")):
            self.insert("user",q)
            self.insert("assistant",a,{"status":"clarify","targets":[]})

    def test_long_chat_preserves_anchor_and_short_property(self):
        self.seed_context()
        c=self.engine(Mock(return_value=plan("Lira","personalidade")))
        self.assertGreater(len(c.history),2)
        self.assertEqual(c.last_targets[0]["scope"],"Horizonte Azul")
        result=c.turn("personalidade")
        self.assertEqual(result["items"][0]["property"],"personalidade")
        self.assertEqual(result["items"][0]["scope"],"Horizonte Azul")
        self.search.assert_called_once()

    def test_explicit_research_cannot_be_only_chat_or_change_relation(self):
        self.seed_context()
        model=Mock(side_effect=['{"action":"clarify","reply":"Qual assunto?"}',
                               plan("Lira","verificação")])
        c=self.engine(model)
        r=c.turn("Consegue pesquisar?")
        self.assertIn("context_research",r["events"])
        model.assert_not_called()
        self.assertEqual(r["items"][0]["property"],"descrição")
        self.assertEqual(r["items"][0]["scope"],"Horizonte Azul")
        self.assertTrue(r["items"][0]["review"])
        self.search.assert_called_once()

    def test_clarification_reply_cannot_escape_into_chat(self):
        self.seed_context()
        q=Mock(side_effect=['{"action":"chat","reply":"Claro!"}',plan("Lira","personalidade")])
        c=self.engine(q)
        r=c.turn("personalidade")
        self.assertEqual(r["items"][0]["property"],"personalidade")
        self.assertEqual([x.args[0] for x in q.call_args_list],["interpret_facts","interpret_facts"])
        self.search.assert_called_once()

    def test_unknown_explicit_new_subject_cannot_reuse_old_anchor(self):
        self.seed_context()
        c=self.engine(Mock(return_value=plan("Lira")))
        r=c.turn("Pesquise sobre o planeta Saturno.")
        self.assertEqual(r["status"],"interpretation_failed")
        self.search.assert_not_called()

    def test_confirmation_not_misparsed_as_fact_about_sim(self):
        self.seed_context()
        c=self.engine(Mock(return_value=plan("Lira","personalidade","Horizonte Azul")))
        r=c.turn("Sim é sobre a Lira")
        self.assertEqual(r["items"][0]["subject"],"Lira")
        self.search.assert_called_once()

    def test_privacy_boundary_and_chat_isolation(self):
        self.seed_context()
        self.insert("user","Meu e-mail é exemplo@example.invalid")
        self.insert("assistant","Não armazeno.")
        self.insert("user","Outro assunto: flores.",chat=2)
        c=self.engine(Mock())
        self.assertEqual(c.last_targets,[])
        self.assertEqual(c.history,[])
        other=integration.context(self.db,2,999,lambda _:False)
        self.assertEqual(len(other[0]),1)
        self.assertNotIn("Lira",str(other))

    def test_explicit_topic_change_resets_context(self):
        self.seed_context()
        self.insert("user","Mudando de assunto: quero conhecer montanhas.")
        self.insert("assistant","Tudo bem.",{"status":"chat","targets":[]})
        c=self.engine(Mock())
        self.assertEqual(c.last_targets,[])
        self.assertEqual(len(c.history),1)

    def test_context_budget_and_read_only_token_trim(self):
        hist=[dict(user="A"*800,assistant="B"*350) for _ in range(12)]
        bounded=bounded_history(hist)
        self.assertLessEqual(sum(len(h["user"])+len(h["assistant"]) for h in bounded),MAX_CONTEXT_CHARS)
        q=Qwen({"port":8081})
        data=dict(message="pergunta original",history=bounded)
        answer={"choices":[{"finish_reason":"stop","message":{"content":'{"action":"chat","reply":"Olá!"}'}}]}
        with patch("backend.memory.semantic_v7.transport.guard_resources"),patch(
                "backend.memory.semantic_v7.transport.local._count_prompt_tokens",side_effect=[4000,1200]),patch(
                "backend.memory.semantic_v7.transport.local._post_server_json",return_value=answer) as post:
            q("interpret","prompt",data)
        sent=json.loads(post.call_args.args[2]["messages"][1]["content"])
        self.assertEqual(sent["message"],data["message"])
        self.assertEqual(len(sent["history"]),len(data["history"])-1)
        self.assertEqual(q.calls,1)
