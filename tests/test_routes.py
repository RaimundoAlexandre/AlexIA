import sqlite3
import tempfile
import threading
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException

from offline_routes import OfflineRouteTestCase
from backend.api import routes
from backend.api.routes import ConfigInput, FeedbackInput, MessageInput
from backend.providers.local import LocalModelError
from backend.providers.generation_guard import (
    GenerationBusy,
    GenerationShuttingDown,
)
from backend.memory.conversation_memory import ensure_memory_schema
from backend.memory.user_preferences import ensure_user_preferences_schema
from backend.core.feedback import ensure_feedback_schema
from backend.core.feedback_learning import ensure_feedback_learning_schema


class MessagePersistenceTests(OfflineRouteTestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test.sqlite3"
        db = sqlite3.connect(self.db_path)
        try:
            db.executescript("""
                CREATE TABLE conversations (id INTEGER PRIMARY KEY, title TEXT, updated_at TEXT);
                CREATE TABLE messages (id INTEGER PRIMARY KEY AUTOINCREMENT, conversation_id INTEGER, role TEXT, content TEXT, created_at TEXT NOT NULL DEFAULT 'now', generation_status TEXT NOT NULL DEFAULT 'completed', generation_error TEXT, research_metadata TEXT, FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE);
                CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
                INSERT INTO settings(key,value) VALUES('feedback_learning_enabled','true');
                INSERT INTO conversations(id,title,updated_at) VALUES(1,'Teste','now');
            """)
            ensure_memory_schema(db)
            ensure_user_preferences_schema(db)
            ensure_feedback_schema(db)
            ensure_feedback_learning_schema(db)
            db.commit()
        finally:
            db.close()

    def tearDown(self):
        self.temp_dir.cleanup()

    @contextmanager
    def connect_test_db(self):
        db = sqlite3.connect(self.db_path)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def message_count(self):
        db = sqlite3.connect(self.db_path)
        try:
            return db.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
        finally:
            db.close()


    def test_explicit_python_request_uses_worker_and_persists_actual_output(self):
        from types import SimpleNamespace
        config = {"provider": "local", "mode": "hybrid", "sinapse_enabled": "true"}
        question = 'consegue executar esse codigo python pramim? print("Ola mundo")'
        worker_result = {"stdout": "Ola mundo\n", "stderr": "", "exit_code": 0,
                         "trapped": None, "truncated": False}
        with (patch.object(routes, "connect", self.connect_test_db),
              patch.object(routes, "get_config", return_value=config),
              patch.object(routes.tab_sessions, "is_active_token", return_value=True),
              patch.object(routes.python_executor, "status", return_value={"available": True}),
              patch.object(routes.python_executor, "execute", return_value=worker_result) as run,
              patch.object(routes, "generate_local_reply") as model,
              patch.object(routes, "execute_research") as search):
            result = routes.send_message(1, MessageInput(content=question),
                                         SimpleNamespace(headers={"x-alexia-session": "test"}))
            run.assert_called_once_with('print("Ola mundo")')
            model.assert_not_called()
            search.assert_not_called()
        self.assertEqual(result["source"], "application")
        self.assertIn("Código executado", result["assistant_message"])
        self.assertIn("Ola mundo", result["assistant_message"])
        with self.connect_test_db() as db:
            rows = db.execute("SELECT content,generation_status FROM messages ORDER BY id").fetchall()
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["generation_status"], "completed")
        self.assertEqual(rows[1]["content"], result["assistant_message"])

    def test_explicit_python_request_disabled_does_not_claim_execution(self):
        from types import SimpleNamespace
        with (patch.object(routes, "connect", self.connect_test_db),
              patch.object(routes, "get_config", return_value={"provider": "local"}),
              patch.object(routes.tab_sessions, "is_active_token", return_value=True),
              patch.object(routes.python_executor, "status", return_value={"available": False}),
              patch.object(routes.python_executor, "execute") as run,
              patch.object(routes, "generate_local_reply") as model):
            result = routes.send_message(1, MessageInput(content="Execute Python: print(1)"),
                                         SimpleNamespace(headers={"x-alexia-session": "test"}))
            run.assert_not_called()
            model.assert_not_called()
        self.assertIn("Não executei o código", result["assistant_message"])
        self.assertEqual(self.message_count(), 2)

    def test_project_name_correction_is_persisted_with_other_decisions(self):
        config = {"provider": "local", "mode": "hybrid", "sinapse_enabled": "true"}
        with (patch.object(routes, "connect", self.connect_test_db),
              patch.object(routes, "get_config", return_value=config),
              patch.object(routes, "execute_research") as research,
              patch.object(routes, "generate_local_reply", return_value="Resposta simulada.") as model):
            for question in (
                "Para este teste fictício, meu projeto se chama Farol. Escolhi SQLite como banco de dados.",
                "Escolhi CSS para o front-end.",
                "Corrigindo uma informação: o nome do projeto fictício agora é Prisma, não Farol.",
                "Qual é o nome atualizado do projeto e quais tecnologias foram escolhidas?",
            ):
                routes.send_message(1, MessageInput(content=question))
            research.assert_not_called()
            context = model.call_args.kwargs["memory_context"]
            self.assertIn("Nome do projeto: Prisma.", context)
            self.assertNotIn("Nome do projeto: Farol.", context)
            self.assertIn("Banco de dados: SQLite.", context)
            self.assertIn("CSS", context)
        with self.connect_test_db() as db:
            records = {row["memory_key"]: row["content"] for row in db.execute(
                "SELECT memory_key,content FROM conversation_memory WHERE conversation_id=1")}
            self.assertEqual(records["project.name"], "Nome do projeto: Prisma.")
            self.assertEqual(records["technology.database"], "Banco de dados: SQLite.")
            self.assertIn("CSS", records["technology.frontend"])
            source = db.execute(
                "SELECT m.content FROM conversation_memory c JOIN messages m ON m.id=c.source_message_id "
                "WHERE c.conversation_id=1 AND c.memory_key='project.name'").fetchone()[0]
            self.assertIn("agora é Prisma, não Farol", source)

    def test_independent_explanation_omits_unrelated_structured_memory(self):
        cfg = {"provider": "local", "mode": "local", "sinapse_enabled": "false"}
        with (patch.object(routes, "connect", self.connect_test_db),
              patch.object(routes, "get_config", return_value=cfg),
              patch.object(routes, "generate_local_reply", return_value="Resposta.") as model):
            routes.send_message(1, MessageInput(content="Meu projeto se chama Aurora. Escolhi SQLite como banco de dados."))
            routes.send_message(1, MessageInput(content="Por que o céu é azul?"))
            self.assertNotIn("Aurora", model.call_args.kwargs["memory_context"])
            self.assertNotIn("SQLite", model.call_args.kwargs["memory_context"])
            self.assertNotIn("Aurora", str(model.call_args.args[0]))
            self.assertTrue(model.call_args.kwargs.get("standalone_explanation"))
        with self.connect_test_db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM conversation_memory").fetchone()[0], 2)

    def test_research_audit_uses_persisted_metadata_not_neural_claims(self):
        import json
        with self.connect_test_db() as db:
            db.execute("INSERT INTO conversations(id,title,updated_at) VALUES(2,'Outra','now')")
            for cid, question, metadata in (
                (1, "Pergunta sobre LEGO", {"status": "no_relevant_sources", "sources": []}),
                (1, "Pergunta com fonte", {"status": "ok", "sources": [{"url": "https://example.org"}]}),
                (1, "Pergunta local", None),
                (1, "Pergunta bloqueada", {"status": "privacy_blocked", "sources": []}),
                (2, "DADO_DE_OUTRA_CONVERSA", {"status": "ok", "sources": [{"url": "https://example.org"}]}),
            ):
                db.execute("INSERT INTO messages(conversation_id,role,content) VALUES(?, 'user', ?)", (cid, question))
                db.execute("INSERT INTO messages(conversation_id,role,content,research_metadata) VALUES(?, 'assistant', ?, ?)",
                           (cid, "Afirmação simulada de fontes.", json.dumps(metadata) if metadata else None))
        with (patch.object(routes, "connect", self.connect_test_db),
              patch.object(routes, "get_config", return_value={"provider": "local", "mode": "hybrid"}),
              patch.object(routes, "execute_research") as research,
              patch.object(routes, "generate_local_reply") as model):
            result = routes.send_message(1, MessageInput(content=
                "Nas respostas anteriores, quais informações foram obtidas por pesquisa externa e quais vieram do seu conhecimento interno?"))
            self.assertEqual(result["source"], "application")
            self.assertIsNone(result["research_metadata"])
            answer = result["assistant_message"]
            self.assertIn("Pergunta sobre LEGO — pesquisa sem confirmação suficiente", answer)
            self.assertIn("Pergunta com fonte — pesquisa com resultado registrado (1 fonte(s))", answer)
            self.assertIn("Fonte registrada: https://example.org", answer)
            self.assertIn("Pergunta local — sem pesquisa externa registrada", answer)
            self.assertIn("Pergunta bloqueada — pesquisa não executada", answer)
            self.assertNotIn("DADO_DE_OUTRA_CONVERSA", answer)
            self.assertNotIn("Afirmação simulada de fontes.", answer)
            model.assert_not_called()
            research.assert_not_called()

    def test_source_followup_returns_only_adjacent_recorded_sources(self):
        import json
        with self.connect_test_db() as db:
            db.execute("INSERT INTO conversations(id,title,updated_at) VALUES(2,'Outra','now')")
            for cid, question, metadata in (
                (1, "Assunto antigo", {"status": "ok", "sources": [{"url": "https://example.org/antiga"}]}),
                (1, "Pesquisa pública", {"status": "ok", "provider": "Tavily Search", "sources": [
                    {"url": "https://example.org/historia", "title": "História", "citation_number": 1},
                    {"url": "https://example.com/fonte", "title": "Referência", "citation_number": 2},
                    {"url": "https://example.org/oculta", "shown_to_model": False},
                    {"url": "javascript:alert(1)"}, {"url": "https://localhost/privado"},
                ]}),
                (2, "Outro chat", {"status": "ok", "sources": [{"url": "https://example.org/privada"}]}),
            ):
                db.execute("INSERT INTO messages(conversation_id,role,content) VALUES(?, 'user', ?)", (cid, question))
                db.execute("INSERT INTO messages(conversation_id,role,content,research_metadata) VALUES(?, 'assistant', ?, ?)",
                           (cid, "Afirmação do modelo com link inventado https://example.net/falso", json.dumps(metadata)))
        with (patch.object(routes, "connect", self.connect_test_db),
              patch.object(routes, "get_config", return_value={"provider": "local", "mode": "hybrid"}),
              patch.object(routes, "execute_research") as research,
              patch.object(routes, "generate_local_reply", return_value="Link inventado") as model):
            for question in (
                "faltou a fonte das informações, fatos históricos precisam das fontes",
                "ainda n vi a fonte dos fatos, EX: mcdonald.com.",
                "De onde você tirou essas informações?",
            ):
                result = routes.send_message(1, MessageInput(content=question))
                self.assertEqual(result["source"], "application")
                self.assertEqual(result["research_metadata"]["status"], "recorded_sources")
                self.assertEqual([s["url"] for s in result["research_metadata"]["sources"]],
                                 ["https://example.org/historia", "https://example.com/fonte"])
            model.assert_not_called()
            research.assert_not_called()

    def test_source_followup_does_not_reuse_old_research_after_topic_change(self):
        import json
        with self.connect_test_db() as db:
            db.execute("INSERT INTO messages(conversation_id,role,content) VALUES(1,'user','Pesquisa antiga')")
            db.execute("INSERT INTO messages(conversation_id,role,content,research_metadata) VALUES(1,'assistant','Resposta',?)",
                       (json.dumps({"status":"ok", "sources":[{"url":"https://example.org/antiga"}]}),))
            db.execute("INSERT INTO messages(conversation_id,role,content) VALUES(1,'user','Outro assunto')")
            db.execute("INSERT INTO messages(conversation_id,role,content) VALUES(1,'assistant','Sem pesquisa')")
        with (patch.object(routes, "connect", self.connect_test_db),
              patch.object(routes, "get_config", return_value={"provider": "local", "mode": "hybrid"}),
              patch.object(routes, "execute_research") as research,
              patch.object(routes, "generate_local_reply", return_value="Inventado") as model):
            result = routes.send_message(1, MessageInput(content="Quais foram as fontes?"))
            self.assertIn("não há", result["assistant_message"].lower())
            self.assertEqual(result["research_metadata"]["sources"], [])
            model.assert_not_called()
            research.assert_not_called()

    def test_place_source_correction_researches_original_target_without_fake_provenance(self):
        def found(*args, **kwargs):
            return ("PESQUISA EXTERNA VERIFICÁVEL\n- [[SRC:S01]] Prefeitura | https://example.org/aracati | Fato documentado.",
                    {"status": "ok", "provider": "Tavily Search",
                     "sources": [{"citation_id": "S01", "citation_number": 1, "shown_to_model": True,
                                  "title": "Prefeitura", "url": "https://example.org/aracati", "snippet": "Fato documentado."}],
                     "model_source_ids": ["S01"]})
        with self.connect_test_db() as db:
            db.execute("INSERT INTO messages(conversation_id,role,content) VALUES(1,'user','Aracati, CE')")
            db.execute("INSERT INTO messages(conversation_id,role,content) VALUES(1,'assistant','Resposta local não verificada')")
        with (patch.object(routes, "connect", self.connect_test_db),
              patch.object(routes, "get_config", return_value={"provider": "local", "mode": "hybrid"}),
              patch.object(routes, "execute_research", side_effect=found) as search,
              patch.object(routes, "generate_local_reply", return_value="Fato documentado. [[SRC:S01]]\n\nFontes: [[SRC:S01]]") as model):
            audit = routes.send_message(1, MessageInput(content="e as fontes da informação?"))
            self.assertIn("Não há fontes externas", audit["assistant_message"])
            search.assert_not_called()
            model.assert_not_called()
            repaired = routes.send_message(1, MessageInput(content="na verdade vc é que tem que apresentar as fontes, exatamente como fez com a capital do CE"))
            self.assertEqual(search.call_args.args[0], "Me fale sobre a cidade de aracati, CE")
            self.assertIn("nova pesquisa", repaired["assistant_message"])
            self.assertIn("Fato documentado. [1]", repaired["assistant_message"])
            self.assertNotIn("Fontes:", repaired["assistant_message"])
            self.assertEqual(repaired["research_metadata"]["sources"][0]["url"], "https://example.org/aracati")

    def test_explicit_official_page_correction_uses_research_and_cards(self):
        official = "https://www.fortaleza.ce.gov.br/a-cidade"
        with self.connect_test_db() as db:
            db.execute("INSERT INTO messages(conversation_id,role,content) VALUES(1,'user','pesquise sobre Fortaleza')")
            db.execute("INSERT INTO messages(conversation_id,role,content) VALUES(1,'assistant','Resposta antiga')")
        metadata = {"status": "insufficient_sources", "provider": "Tavily Search",
                    "model_source_ids": ["S01"], "sources": [
                        {"citation_id": "S01", "citation_number": 1, "shown_to_model": True,
                         "title": "A Cidade", "url": official, "snippet": "Fortaleza é a capital do Ceará."}]}
        with (patch.object(routes, "connect", self.connect_test_db),
              patch.object(routes, "get_config", return_value={"provider": "local", "mode": "hybrid"}),
              patch.object(routes, "execute_research", return_value=(
                  "PESQUISA EXTERNA VERIFICÁVEL\n- [[SRC:S01]] A Cidade | " + official + " | Fortaleza é a capital do Ceará.", metadata)) as search,
              patch.object(routes, "generate_local_reply", return_value=(
                  "Fortaleza é a capital do Ceará. [[SRC:S01]]\n\nFonte: [Site oficial](" + official + ")"))):
            result = routes.send_message(1, MessageInput(content="o primeiro link não faz sentido algum o link oficial: " + official))
            search.assert_called_once_with("Me fale sobre a cidade de fortaleza, CE", topic="general", requested_page=official, fresh=True)
            self.assertIn("Fortaleza é a capital do Ceará. [1]", result["assistant_message"])
            self.assertNotIn("Fonte: ", result["assistant_message"])
            self.assertEqual(result["research_metadata"]["place_target"], ["fortaleza", "ce"])
            self.assertEqual(result["research_metadata"]["sources"][0]["url"], official)

    def test_place_state_short_query_never_generates_without_sources(self):
        with (patch.object(routes, "connect", self.connect_test_db),
              patch.object(routes, "get_config", return_value={"provider": "local", "mode": "hybrid"}),
              patch.object(routes, "execute_research", return_value=("", {"status": "no_results", "sources": []})) as search,
              patch.object(routes, "generate_local_reply", return_value="FATO INVENTADO") as model):
            for message in ("conhece a cidade Aracati também no ceara?", "Aracati, CE",
                            "quero que me fale um pouco sobre a Cidade de Fortaleza CE"):
                result = routes.send_message(1, MessageInput(content=message))
                self.assertNotIn("FATO INVENTADO", result["assistant_message"])
            self.assertEqual(search.call_count, 3)
            model.assert_not_called()

    def test_two_city_summary_uses_user_subjects_and_reuses_evidence(self):
        import json
        with self.connect_test_db() as db:
            for q, city in (("pode me falar sobre Fortaleza?", "Fortaleza"),
                            ("me fale sobre Aracati CE", "Aracati"),
                            ("conhece Fortaleza?", "Fortaleza")):
                db.execute("INSERT INTO messages(conversation_id,role,content) VALUES(1,'user',?)", (q,))
                meta = {"status": "ok", "provider": "Tavily Search", "model_source_ids": ["S01", "S02"],
                        "sources": [{"citation_id": f"S{i:02d}", "citation_number": i, "shown_to_model": True,
                                     "url": f"https://example{i}.org/{city.lower()}/{i}", "title": city,
                                     "snippet": f"{city} é um município do Ceará."} for i in (1,2)]}
                db.execute("INSERT INTO messages(conversation_id,role,content,research_metadata) VALUES(1,'assistant',?,?)",
                           ("São Luís é outra cidade não solicitada.", json.dumps(meta)))
        captures = []
        def generate(history, **kwargs):
            captures.append(history[-1]["content"])
            return "**Aracati**\nMunicípio do Ceará. [[SRC:S01]]\n\n**Fortaleza**\nMunicípio do Ceará. [[SRC:S03]]"
        with (patch.object(routes, "connect", self.connect_test_db),
              patch.object(routes, "get_config", return_value={"provider": "local", "mode": "hybrid"}),
              patch.object(routes, "execute_research") as search,
              patch.object(routes, "generate_local_reply", side_effect=generate)):
            for q in ("faça um breve resumo sobre essas duas cidades e inclua as fontes das informações",
                      "deixe a apresentação mais bonita",
                      "que exagero de fontes, duas ou trez ja seriam o suficiente",
                      "deixe essa apresentação mais bonita e somente duas fontes por cidade por favor"):
                result = routes.send_message(1, MessageInput(content=q))
                self.assertIn("Aracati", result["assistant_message"])
                self.assertIn("Fortaleza", result["assistant_message"])
                self.assertNotIn("São Luís", result["assistant_message"])
                self.assertEqual(len(result["research_metadata"]["sources"]), 4)
                self.assertEqual([len(g["source_ids"]) for g in result["research_metadata"]["place_groups"]], [2,2])
            self.assertTrue(all("São Luís" not in prompt for prompt in captures))
            search.assert_not_called()

    def test_local_clock_uses_system_time_without_model_or_web(self):
        from datetime import datetime, timezone, timedelta
        fixed = datetime(2026, 12, 17, 14, 35, tzinfo=timezone(timedelta(hours=-3)))
        for mode in ("local", "hybrid"):
            with (self.subTest(mode=mode),
                patch.object(routes, "connect", self.connect_test_db),
                patch.object(routes, "get_config", return_value={"provider": "local", "mode": mode, "sinapse_enabled": "true"}),
                patch.object(routes.sinapse, "consult") as consult,
                patch.object(routes, "datetime") as clock,
                patch.object(routes, "execute_research") as search,
                patch.object(routes, "generate_local_reply") as model,
            ):
                clock.now.return_value.astimezone.return_value = fixed
                for question, expected in (("que dia é hoje?", "17 de dezembro de 2026"),
                                           ("que horas são?", "14:35")):
                    result = routes.send_message(1, MessageInput(content=question))
                    self.assertIn(expected, result["assistant_message"])
                    self.assertEqual(result["source"], "application")
                    self.assertIsNone(result["research_metadata"])
                model.assert_not_called()
                search.assert_not_called()
                consult.assert_not_called()

    def test_clock_informal_and_relative_dates_keep_local_route(self):
        from datetime import datetime, timezone, timedelta
        fixed = datetime(2026, 12, 31, 23, 59, tzinfo=timezone(timedelta(hours=-3)))
        for mode in ("local", "hybrid"):
            with (self.subTest(mode=mode),
                  patch.object(routes, "connect", self.connect_test_db),
                  patch.object(routes, "get_config", return_value={"provider": "local", "mode": mode, "sinapse_enabled": "true"}),
                  patch.object(routes.sinapse, "consult", side_effect=AssertionError("Consulta SINAPSE indevida")) as consult,
                  patch.object(routes, "datetime") as clock,
                  patch.object(routes, "execute_research", side_effect=AssertionError("Pesquisa indevida")) as search,
                  patch.object(routes, "generate_local_reply", return_value="Resposta simulada.") as model):
                clock.now.return_value.astimezone.return_value = fixed
                for question, expected in (
                    ("que dia é hoje pf", "31 de dezembro de 2026"),
                    ("e qual é a data de hoje?", "31/12/2026"),
                    ("e que dia é hoje?", "31 de dezembro de 2026"),
                    ("que dia é amanhã?", "1 de janeiro de 2027"),
                    ("e a data?", "01/01/2027"),
                    ("qual a data?", "01/01/2027"),
                    ("em que dia estamos?", "31 de dezembro de 2026"),
                    ("qual dia é amanhã?", "1 de janeiro de 2027"),
                    ("me referi a data de amanhã", "01/01/2027"),
                    ("qual a data de ontem, por favor?", "30/12/2026"),
                    ("que horas são pfv?", "23:59"),
                ):
                    reply = routes.send_message(1, MessageInput(content=question))
                    self.assertIn(expected, reply["assistant_message"], question)
                    self.assertEqual(reply["source"], "application")
                    self.assertIsNone(reply["research_metadata"])
                model.assert_not_called()
                search.assert_not_called()
                consult.assert_not_called()

    def test_followup_choice_uses_latest_ssd_question_not_old_python(self):
        cfg = {"provider": "local", "mode": "local", "feedback_learning_enabled": "true"}
        with (patch.object(routes, "connect", self.connect_test_db),
              patch.object(routes, "get_config", return_value=cfg),
              patch.object(routes, "generate_local_reply", return_value="Resposta.") as model):
            for question in ("E se eu utilizar sorted(numeros) em vez de sort()?",
                             "Qual é a diferença entre um SSD SATA e um SSD NVMe?",
                             "Posso instalar qualquer um deles no meu computador?"):
                routes.send_message(1, MessageInput(content=question))
            history = model.call_args.args[0]
            self.assertIn("Qual é a diferença entre um SSD SATA e um SSD NVMe?",
                          [m["content"] for m in history])
            self.assertNotIn("sorted(numeros)", str(history))
            self.assertIn("Posso instalar qualquer um deles", history[-1]["content"])

    def test_greeting_in_existing_chat_isolates_previous_history_and_memory(self):
        cfg = {"provider": "local", "mode": "hybrid", "sinapse_enabled": "true",
               "feedback_learning_enabled": "true"}
        question = "Por que o espelho do banheiro embaça quando tomamos banho quente?"
        explanation = "O vapor condensa em gotículas no espelho."
        with (patch.object(routes, "connect", self.connect_test_db),
              patch.object(routes, "get_config", return_value=cfg),
              patch.object(routes, "execute_research") as search,
              patch.object(routes, "generate_local_reply", return_value=explanation) as model):
            previous = routes.send_message(1, MessageInput(content=question))
            routes.message_feedback(previous["assistant_message_id"],
                                    FeedbackInput(rating=-1, comment="Você errou. Informação errada."))
            model.return_value = "Bom dia! Como posso ajudar?"
            with (patch.object(routes, "build_memory_context",
                               side_effect=AssertionError("Saudação não precisa de memória temática.")),
                  patch.object(routes, "get_applicable_feedback_lessons",
                               side_effect=AssertionError("Saudação não precisa de regras factuais."))):
                greeting = routes.send_message(1, MessageInput(content="bom dia"))
            self.assertEqual(model.call_args.args[0], [{"role": "user", "content": "bom dia\n/no_think"}])
            context = model.call_args.kwargs["memory_context"]
            self.assertIn("Retribua apenas a saudação", context)
            self.assertNotIn("espelho", context)
            self.assertNotIn("feedback_delivery", model.call_args.kwargs)
            self.assertEqual(greeting["assistant_message"], "Bom dia! Como posso ajudar?")
            self.assertEqual(self.message_count(), 4)
            with self.connect_test_db() as db:
                saved = db.execute("SELECT content FROM messages WHERE conversation_id=1 ORDER BY id").fetchall()
                self.assertEqual([row[0] for row in saved], [question, explanation, "bom dia", greeting["assistant_message"]])
                self.assertEqual(db.execute(
                    "SELECT COUNT(*) FROM assistant_feedback_learning_applications WHERE assistant_message_id=?",
                    (greeting["assistant_message_id"],)).fetchone()[0], 0)
            search.assert_not_called()

    def test_natural_explanations_are_guided_in_one_call_without_truncation(self):
        self.check_explanations_with_references(False)

    def test_natural_explanations_use_local_references_when_available(self):
        self.check_explanations_with_references(True)

    def check_explanations_with_references(self, enabled):
        from datetime import date
        examples = [
            ("Se eu apagar um atalho da área de trabalho, o arquivo original também será apagado?",
             "consequência", "Não. O atalho aponta para o arquivo, que continua onde foi salvo."),
            ("Por que o espelho do banheiro embaça quando tomamos um banho quente?",
             "causa", "O ar úmido esfria perto do vidro. Parte do vapor vira gotinhas. "
                      "Elas embaçam o espelho. O mesmo acontece num copo gelado."),
        ]
        cfg = {"mode": "hybrid", "provider": "local", "sinapse_enabled": str(enabled).lower()}
        with (patch.object(routes, "connect", self.connect_test_db),
              patch.object(routes, "get_config", return_value=cfg),
              patch.object(routes.sinapse, "date", wraps=date) as clock,
              patch.object(routes.sinapse, "INDEXES", self.db_path.parent / "indices"),
              patch.object(routes, "execute_research") as search,
              patch.object(routes, "generate_local_reply") as model):
            self.addCleanup(routes.sinapse._prepare.cache_clear)
            clock.today.return_value = date(2026, 12, 17)
            for i, (question, expected, output) in enumerate(examples, 1):
                model.return_value = output
                result = routes.send_message(1, MessageInput(content=question))
                self.assertEqual(model.call_count, i)
                self.assertIn(expected, model.call_args.kwargs["memory_context"])
                self.assertNotIn("duas ou três frases", model.call_args.kwargs["memory_context"])
                options = model.call_args.kwargs
                if enabled:
                    key = ("windows-atalho", "fisica-condensacao")[i - 1]
                    self.assertIn(key, options["local_evidence"])
                    self.assertTrue(options["standalone_explanation"])
                    self.assertTrue(options["prefer_local_evidence"])
                else:
                    self.assertTrue(options["standalone_explanation"])
                    self.assertFalse(options.get("local_evidence"))
                self.assertEqual(len(model.call_args.args[0]), 1)
                self.assertEqual(result["assistant_message"], output)
                self.assertEqual(result["source"], "local")
                self.assertTrue(model.call_args.args[0][-1]["content"].startswith(question))
            search.assert_not_called()

    def test_sinapse_windows_uses_one_local_generation_and_no_research(self):
        from datetime import date
        cfg = {"provider": "local", "mode": "hybrid", "sinapse_enabled": "true"}
        question = "Se eu apagar um atalho da área de trabalho, o arquivo original também será apagado?"
        with (
            patch.object(routes, "connect", self.connect_test_db),
            patch.object(routes, "get_config", return_value=cfg),
            patch.object(routes.sinapse, "date", wraps=date) as clock,
            patch.object(routes.sinapse, "INDEXES", self.db_path.parent / "indices"),
            patch.object(routes, "execute_research") as search,
            patch.object(routes, "generate_local_reply", return_value="Resposta de teste.") as model,
        ):
            clock.today.return_value = date(2026, 12, 17)
            result = routes.send_message(1, MessageInput(content=question))
            model.assert_called_once()
            search.assert_not_called()
            self.assertEqual(result["source"], "local")
            evidence = model.call_args.kwargs["local_evidence"]
            self.assertIn("[windows/windows-atalho,", evidence)
            self.assertIn("não exclui o destino", evidence)
            self.assertLessEqual(len(evidence), routes.sinapse.MAX_CHARS)
            routes.sinapse._prepare.cache_clear()

    def test_sinapse_uses_adjacent_user_questions_not_stale_indexed_topics(self):
        from datetime import date
        cfg = {"provider": "local", "mode": "hybrid", "sinapse_enabled": "true"}
        with (
            patch.object(routes, "connect", self.connect_test_db),
            patch.object(routes, "get_config", return_value=cfg),
            patch.object(routes.sinapse, "date", wraps=date) as clock,
            patch.object(routes.sinapse, "INDEXES", self.db_path.parent / "indices"),
            patch.object(routes, "execute_research") as search,
            patch.object(routes, "generate_local_reply", return_value="Resposta de teste.") as model,
        ):
            clock.today.return_value = date(2026, 12, 17)
            for q in ("Qual a diferença entre lista e tupla em Python?",
                      "O que acontece quando utilizo append() passando outra lista como argumento?",
                      "E se eu utilizar extend()?"):
                result = routes.send_message(1, MessageInput(content=q))
                self.assertEqual(result["source"], "local")
            self.assertIn("python-listas", model.call_args_list[-2].kwargs["local_evidence"])
            self.assertIn("python-listas", model.call_args_list[-1].kwargs["local_evidence"])
            for q in ("Como funciona o range em Python?",
                      "Por que o céu é azul?",
                      "Qual a função das raízes das plantas?",
                      "O que acontece quando utilizo append()?"):
                routes.send_message(1, MessageInput(content=q))
            self.assertFalse(model.call_args.kwargs.get("local_evidence"))
            search.assert_not_called()
            self.assertEqual(model.call_count, 7)

    def test_sinapse_experts_direct_answer_and_personalized_path(self):
        from datetime import date
        cfg = {"provider": "local", "mode": "hybrid", "sinapse_enabled": "true"}
        question = "Calcule a hipotenusa com catetos 3 e 4 em Python."
        with (
            patch.object(routes, "connect", self.connect_test_db),
            patch.object(routes, "get_config", return_value=cfg),
            patch.object(routes.sinapse, "date", wraps=date) as clock,
            patch.object(routes.sinapse, "INDEXES", self.db_path.parent / "indices"),
            patch.object(routes, "execute_research") as search,
            patch.object(routes, "generate_local_reply", return_value="Resultado em tabela") as model,
        ):
            clock.today.return_value = date(2026, 12, 17)
            direct = routes.send_message(1, MessageInput(content=question))
            self.assertEqual(direct["source"], "sinapse")
            self.assertIn("A hipotenusa mede **5**", direct["assistant_message"])
            model.assert_not_called()
            with self.connect_test_db() as db:
                self.assertEqual(db.execute("SELECT COUNT(*) FROM messages").fetchone()[0], 2)
                db.execute("INSERT INTO conversations VALUES(2,'Outra','now')")
                db.execute("INSERT INTO user_preferences(preference_key,scope,instruction) "
                           "VALUES('programming.response','programming','Em Python, use tabela.')")
            personal = routes.send_message(2, MessageInput(content=question))
            self.assertEqual(personal["source"], "sinapse")
            self.assertIn("A hipotenusa mede **5**", personal["assistant_message"])
            model.assert_not_called()
            routes.send_message(2, MessageInput(content="Como calcular a hipotenusa em Python?"))
            model.assert_called_once()
            self.assertIn("Em Python, use tabela.", model.call_args.kwargs["memory_context"])
            self.assertIn("math.hypot", model.call_args.kwargs["local_evidence"])
            search.assert_not_called()

    def test_sinapse_hypotenuse_math_import_in_each_standalone_example(self):
        from datetime import date
        question = "Calcule a hipotenusa com catetos 5 e 12 em Python."
        fence = chr(96)*3
        output = (
            f"Aqui está o código:\n{fence}python\nimport math\n\n"
            "cateto1 = 5\ncateto2 = 12\nhipotenusa = math.hypot(cateto1, cateto2)\n"
            'print(f"Hipotenusa: {hipotenusa}")\n'
            f"{fence}\n\n**Resultado:** `Hipotenusa: 13.0`\n"
            f"Se quiser fazer manualmente, use:\n{fence}python\n"
            f"hipotenusa = math.sqrt(5**2 + 12**2)\n{fence}"
        )
        with self.connect_test_db() as db:
            db.executemany("INSERT INTO settings VALUES(?,?)", [("mode", "local"), ("provider", "local")])
            db.execute("INSERT INTO conversations VALUES(2,'Outra','now')")
        with (
            patch.object(routes, "connect", self.connect_test_db),
            patch.object(routes.sinapse, "date", wraps=date) as clock,
            patch.object(routes.sinapse, "INDEXES", self.db_path.parent / "indices"),
            patch.object(routes, "execute_research") as search,
            patch.object(routes, "generate_local_reply", return_value=output) as model,
        ):
            clock.today.return_value = date(2026, 12, 17)
            generated = routes.send_message(1, MessageInput(content=question))
            self.assertEqual(generated["source"], "local")
            text = generated["assistant_message"]
            self.assertIn("import math\nhipotenusa = math.sqrt", text)
            self.assertNotIn("pontos de atenção", text)
            self.assertTrue(routes.validate_python_answer(text, question).passed)
            with self.connect_test_db() as db:
                self.assertEqual(db.execute("SELECT content FROM messages WHERE role='assistant'").fetchone()[0], text)
            routes.update_config(ConfigInput(mode="local", provider="local", sinapse_enabled=True))
            direct = routes.send_message(2, MessageInput(content=question))
            self.assertEqual(direct["source"], "sinapse")
            answer = direct["assistant_message"]
            self.assertIn("A hipotenusa mede **13**", answer)
            self.assertIn("math.hypot(5, 12)", answer)
            self.assertNotIn("SINAPSE", answer)
            self.assertNotIn("https://", answer)
            self.assertTrue(routes.validate_python_answer(answer, question).passed)
            model.assert_called_once()
            search.assert_not_called()

    def test_sinapse_config_is_independent_opt_in(self):
        with self.connect_test_db() as db:
            db.executemany("INSERT INTO settings VALUES(?,?)", [("mode", "local"), ("provider", "local")])
        with patch.object(routes, "connect", self.connect_test_db):
            self.assertEqual(routes.get_config()["sinapse_enabled"], "false")
            routes.update_config(ConfigInput(mode="local", provider="local", sinapse_enabled=True))
            result = routes.update_config(ConfigInput(mode="local", provider="local", feedback_learning_enabled=False))
            self.assertEqual(result["sinapse_enabled"], "true")
            self.assertEqual(result["feedback_learning_enabled"], "false")
            result = routes.update_config(ConfigInput(mode="local", provider="local", sinapse_enabled=False))
            self.assertEqual(result["sinapse_enabled"], "false")
            self.assertEqual(result["feedback_learning_enabled"], "false")

    def test_sinapse_off_does_no_lookup(self):
        with (
            patch.object(routes, "connect", self.connect_test_db),
            patch.object(routes, "get_config", return_value={"provider": "local"}),
            patch.object(routes.sinapse, "consult") as lookup,
            patch.object(routes, "generate_local_reply", return_value="Resposta.") as model,
        ):
            routes.send_message(1, MessageInput(content="Como usar range em Python?"))
            lookup.assert_not_called()
            self.assertNotIn("local_evidence", model.call_args.kwargs)

    def test_sinapse_local_request_and_retry_no_external_lookup_or_extra_generation(self):
        cfg = {"provider": "local", "mode": "local", "sinapse_enabled": "true"}
        question = "Como usar range em Python?"
        with (
            patch.object(routes, "connect", self.connect_test_db),
            patch.object(routes, "get_config", return_value=cfg),
            patch.object(routes.sinapse, "consult", return_value=routes.sinapse.Consultation("dado-local-de-teste")) as lookup,
            patch.object(routes, "execute_research") as search,
            patch.object(routes, "generate_local_reply",
                         side_effect=[LocalModelError("Falha simulada"), "Resposta."]) as model,
        ):
            with self.assertRaises(HTTPException):
                routes.send_message(1, MessageInput(content=question))
            routes.retry_message(1, 1)
            self.assertEqual(lookup.call_count, 2)
            self.assertEqual(model.call_count, 2)
            for call in model.call_args_list:
                self.assertEqual(call.kwargs["local_evidence"], "dado-local-de-teste")
                self.assertNotIn("dado-local-de-teste", call.kwargs["memory_context"])
            search.assert_not_called()
        with self.connect_test_db() as db:
            self.assertEqual([m[0] for m in db.execute("SELECT content FROM messages ORDER BY id")],
                             [question, "Resposta."])

    def test_successful_explicit_research_receives_optional_local_context(self):
        cfg = {"provider": "local", "mode": "hybrid", "sinapse_enabled": "true",
               "feedback_learning_enabled": "false"}
        external = "PESQUISA EXTERNA VERIFICÁVEL\n- [FONTE 1] Python"
        metadata = {"status": "ok", "provider": "Tavily Search",
                    "sources": [{"url": "https://docs.python.org/3/", "title": "Python"}]}
        local = "SINAPSE referência complementar de teste"
        with (patch.object(routes, "connect", self.connect_test_db),
              patch.object(routes, "get_config", return_value=cfg),
              patch.object(routes, "execute_research", return_value=(external, metadata)) as search,
              patch.object(routes.sinapse, "research_context_for", return_value=local) as complement,
              patch.object(routes.sinapse, "consult") as direct,
              patch.object(routes, "generate_local_reply", return_value="Resposta de teste.") as model):
            result = routes.send_message(1, MessageInput(content="Pesquise como funciona range em Python."))
        search.assert_called_once()
        complement.assert_called_once()
        direct.assert_not_called()
        model.assert_called_once()
        self.assertEqual(model.call_args.kwargs["local_evidence"], local)
        self.assertIn(external, model.call_args.kwargs["memory_context"])
        self.assertNotEqual(result["source"], "sinapse")

    def test_failed_or_current_research_never_adds_local_complement(self):
        cfg = {"provider": "local", "mode": "hybrid", "sinapse_enabled": "true"}
        cases = (
            ("Pesquise range em Python", "", {"status": "error", "sources": []}),
            ("Pesquise a versão mais recente de Python", "PESQUISA EXTERNA VERIFICÁVEL",
             {"status": "ok", "provider": "Tavily Search",
              "sources": [{"url": "https://python.org/", "title": "Python"}]}),
        )
        for question, external, metadata in cases:
            with (self.subTest(question=question),
                  patch.object(routes, "connect", self.connect_test_db),
                  patch.object(routes, "get_config", return_value=cfg),
                  patch.object(routes, "execute_research", return_value=(external, metadata)) as search,
                  patch.object(routes.sinapse, "research_context_for") as complement,
                  patch.object(routes.sinapse, "consult") as direct,
                  patch.object(routes, "generate_local_reply", return_value="Resposta de teste.") as model):
                routes.send_message(1, MessageInput(content=question))
                search.assert_called_once()
                complement.assert_not_called()
                direct.assert_not_called()
                if metadata["status"] == "error":
                    model.assert_not_called()
                else:
                    model.assert_called_once()

    def test_sinapse_skips_requested_search_and_literal_history(self):
        cfg = {"provider": "local", "mode": "local", "sinapse_enabled": "true"}
        with (
            patch.object(routes, "connect", self.connect_test_db),
            patch.object(routes, "get_config", return_value=cfg),
            patch.object(routes.sinapse, "consult") as lookup,
            patch.object(routes, "generate_local_reply") as model,
            patch.object(routes, "execute_research") as search,
        ):
            routes.send_message(1, MessageInput(content="Pesquise range em Python"))
            result = routes.send_message(1, MessageInput(content=(
                "Recupere a mensagem #1 diretamente do banco de dados desta conversa. "
                "Apresente o conteúdo integral, o autor e o número de caracteres, sem resumir ou alterar."
            )))
            self.assertIn("Pesquise range em Python", result["assistant_message"])
            lookup.assert_not_called()
            search.assert_not_called()
            model.assert_not_called()

    def test_python_validation_respects_exhausted_generation_budget(self):
        from backend.analysis.generation_budget import current_generation_budget

        fence = chr(96) * 3
        bad = f"{fence}python\nif True\n    print(1)\n{fence}\nO código funciona."

        def exhausted_provider(*args, **kwargs):
            budget = current_generation_budget()
            for _ in range(3):
                self.assertTrue(budget.consume())
            self.assertEqual(budget.remaining, 0)
            return bad

        with (
            patch.object(routes, "connect", self.connect_test_db),
            patch.object(routes, "get_config", return_value={"provider": "local"}),
            patch.object(routes, "generate_local_reply", side_effect=exhausted_provider) as model,
        ):
            result = routes.send_message(1, MessageInput(content="Crie um código Python que imprime 1."))
        model.assert_called_once()
        self.assertIn("Não foi possível validar", result["assistant_message"])
        self.assertNotIn("O código funciona.", result["assistant_message"])
        self.assertNotIn(bad, result["assistant_message"])
        with self.connect_test_db() as db:
            row = db.execute("SELECT content FROM messages WHERE role='assistant'").fetchone()
            self.assertEqual(row["content"], result["assistant_message"])

    def test_generated_prose_does_not_inherit_previous_validation_footer(self):
        answer = ("Uma lista é uma coleção ordenada."
                  "\n\n*Validação estática (Python 3.11): "
                  "Nenhum problema detectado nas verificações disponíveis. Código não executado.*")
        with (patch.object(routes, "connect", self.connect_test_db),
              patch.object(routes, "get_config", return_value={"provider": "local"}),
              patch.object(routes, "generate_local_reply", return_value=answer) as model):
            result = routes.send_message(1, MessageInput(content="Explique o conceito de lista."))
        model.assert_called_once()
        self.assertEqual(result["assistant_message"], "Uma lista é uma coleção ordenada.")
        with self.connect_test_db() as db:
            row = db.execute("SELECT content FROM messages WHERE role='assistant'").fetchone()
            self.assertEqual(row["content"], result["assistant_message"])

    def test_generated_citation_only_answer_is_not_persisted_as_completed(self):
        config = {"provider": "local", "mode": "hybrid", "sinapse_enabled": "false"}
        metadata = {"status": "ok", "provider": "Tavily Search",
                    "sources": [{"citation_id": "S01", "citation_number": 1,
                                 "url": "https://example.org/", "title": "Fonte"}],
                    "model_source_ids": ["S01"]}
        with (patch.object(routes, "connect", self.connect_test_db),
              patch.object(routes, "get_config", return_value=config),
              patch.object(routes, "execute_research",
                           return_value=("PESQUISA EXTERNA VERIFICÁVEL\n- [[SRC:S01]] Evidência", metadata)),
              patch.object(routes, "generate_local_reply", return_value="[[SRC:S99]]") as model):
            with self.assertRaises(HTTPException) as caught:
                routes.send_message(1, MessageInput(content="Pesquise como funciona range em Python."))
        model.assert_called_once()
        self.assertEqual(caught.exception.status_code, 503)
        self.assertIn("vazia", caught.exception.detail)
        with self.connect_test_db() as db:
            rows = db.execute("SELECT role,generation_status FROM messages ORDER BY id").fetchall()
            self.assertEqual([(row["role"], row["generation_status"]) for row in rows],
                             [("user", "failed")])

    def test_python_validation_repairs_once_and_persists_revalidated_answer(self):
        fence = chr(96) * 3
        bad = f"{fence}python\nif True\n    print(1)\n{fence}"
        good = f"{fence}python\nif True:\n    print(1)\n{fence}"
        with patch.object(routes, "connect", self.connect_test_db), \
             patch.object(routes, "get_config", return_value={"provider": "local"}), \
             patch.object(routes, "generate_local_reply", side_effect=[bad, good]) as model:
            result = routes.send_message(1, MessageInput(content="Crie um código Python que imprime 1."))
        self.assertEqual(model.call_count, 2)
        self.assertIn(good, result["assistant_message"])
        self.assertIn("revalidado", result["assistant_message"])
        with self.connect_test_db() as db:
            row = db.execute("SELECT content FROM messages WHERE role='assistant'").fetchone()
            self.assertEqual(row["content"], result["assistant_message"])

    def test_private_inheritance_diagnostic_on_explanation_without_retry(self):
        fence = chr(96) * 3
        code = ("class Parent:\n    def __init__(self):\n        self.__balance = 1\n"
                "class Child(Parent):\n    def spend(self):\n        self.__balance -= 1")
        answer = f"{fence}python\nprint(1)\n{fence}\n\n**Herança**\n{fence}python\n{code}\n{fence}"
        with patch.object(routes, "connect", self.connect_test_db), \
             patch.object(routes, "get_config", return_value={"provider": "local"}), \
             patch.object(routes, "generate_local_reply", return_value=answer) as model:
            result = routes.send_message(1, MessageInput(content="Explique herança e encapsulamento em Python com exemplos."))
        model.assert_called_once()
        self.assertIn("name mangling", result["assistant_message"])
        self.assertIn("Bloco 2", result["assistant_message"])
        self.assertIn("não foi executado", result["assistant_message"])
        self.assertNotIn("Nenhum problema detectado", result["assistant_message"])
        with self.connect_test_db() as db:
            row = db.execute("SELECT content FROM messages WHERE role='assistant'").fetchone()
            self.assertEqual(row["content"], result["assistant_message"])

    def test_private_inheritance_requested_working_solution_follows_existing_retry_budget(self):
        fence = chr(96) * 3
        bad_code = ("class Parent:\n    def __init__(self):\n        self.__balance = 1\n"
                    "class Child(Parent):\n    def spend(self):\n        self.__balance -= 1")
        good_code = ("class Parent:\n    def __init__(self):\n        self.__balance = 1\n"
                     "    def spend(self):\n        self.__balance -= 1\n"
                     "class Child(Parent):\n    def spend(self):\n        super().spend()")
        bad, good = (f"{fence}python\n{code}\n{fence}" for code in (bad_code, good_code))
        with patch.object(routes, "connect", self.connect_test_db), \
             patch.object(routes, "get_config", return_value={"provider": "local"}), \
             patch.object(routes, "generate_local_reply", side_effect=[bad, good]) as model:
            result = routes.send_message(1, MessageInput(content="Crie um exemplo funcional de herança em Python."))
        self.assertEqual(model.call_count, 2)
        self.assertIn(good, result["assistant_message"])
        self.assertIn("revalidado", result["assistant_message"])
        self.assertNotIn(bad, result["assistant_message"])

    def test_documented_migration_preserves_dimensions_without_model_generation(self):
        fence = chr(96) * 3
        source = (
            "from PIL import Image, ImageDraw, ImageFont\n"
            "imagem = Image.new('RGB', (800, 600), 'white')\n"
            "desenho = ImageDraw.Draw(imagem)\n"
            "fonte = ImageFont.truetype('arial.ttf', 24)\n"
            "largura, altura = desenho.textsize('Olá, mundo!', font=fonte)\n"
            "desenho.text((100, 100), 'Olá, mundo!', font=fonte, fill='black')\n"
            "imagem.save('resultado.png')"
        )
        question = (
            "Analise o código abaixo e verifique sua compatibilidade com Pillow 10.0. "
            "Identifique os métodos incompatíveis, apresente uma versão corrigida e explique as alterações.\n"
            f"{fence}python\n{source}\n{fence}"
        )
        with patch.object(routes, "connect", self.connect_test_db), \
             patch.object(routes, "get_config", return_value={"provider": "local"}), \
             patch.object(routes, "generate_local_reply") as model:
            result = routes.send_message(1, MessageInput(content=question))
        model.assert_not_called()
        self.assertIn("largura = _alexia_bbox[2] - _alexia_bbox[0]", result["assistant_message"])
        self.assertIn("altura = _alexia_bbox[3] - _alexia_bbox[1]", result["assistant_message"])
        self.assertIn("imagem.save('resultado.png')", result["assistant_message"])
        self.assertIn("Código não executado", result["assistant_message"])
        with self.connect_test_db() as db:
            row = db.execute("SELECT content FROM messages WHERE role='assistant'").fetchone()
            self.assertEqual(row["content"], result["assistant_message"])

    def test_pillow_invalid_bbox_is_repaired_with_both_diagnostics(self):
        fence = chr(96) * 3
        prefix = (
            "from PIL import Image, ImageDraw, ImageFont\n"
            "imagem = Image.new('RGB', (800, 600), 'white')\n"
            "desenho = ImageDraw.Draw(imagem)\n"
            "fonte = ImageFont.truetype('arial.ttf', 24)\n"
        )
        question = (
            "Analise o código abaixo e verifique sua compatibilidade com Pillow 10.0. "
            "Identifique os métodos incompatíveis, apresente uma versão corrigida e explique as alterações.\n"
            f"{fence}python\n{prefix}largura, altura = desenho.textsize('Olá', font=fonte) # medir\n{fence}"
        )
        bad = f"{fence}python\n{prefix}a, b = desenho.textbbox(text='Olá', font=fonte)\n{fence}"
        good = (
            f"{fence}python\n{prefix}"
            "left, top, right, bottom = desenho.textbbox((0, 0), 'Olá', font=fonte)\n"
            f"largura, altura = right - left, bottom - top\n{fence}"
        )
        with patch.object(routes, "connect", self.connect_test_db), \
             patch.object(routes, "get_config", return_value={"provider": "local"}), \
             patch.object(routes, "generate_local_reply", side_effect=[bad, good]) as model:
            result = routes.send_message(1, MessageInput(content=question))
        self.assertEqual(model.call_count, 2)
        self.assertIn("quatro coordenadas", model.call_args_list[0].kwargs["memory_context"])
        instruction = model.call_args.args[0][-1]["content"]
        self.assertIn("obrigatório(s): xy", instruction)
        self.assertIn("retorna 4 valores", instruction)
        self.assertIn(good, result["assistant_message"])
        self.assertIn("revalidado", result["assistant_message"])

    def test_python_repair_preserves_sinapse_evidence(self):
        fence = chr(96) * 3
        question = "Crie um código Python completo para ordenar uma lista."
        bad = f"{fence}python\nprint(numeros)\n{fence}"
        good = f"{fence}python\nnumeros = [3, 1, 2]\nnumeros.sort()\nprint(numeros)\n{fence}"
        evidence = "SINAPSE local. Dados de referência: sort modifica a lista e retorna None."
        cfg = {"provider": "local", "mode": "local", "sinapse_enabled": "true",
               "feedback_learning_enabled": "true"}
        with (patch.object(routes, "connect", self.connect_test_db),
              patch.object(routes, "get_config", return_value=cfg),
              patch.object(routes.sinapse, "consult", return_value=routes.sinapse.Consultation(context=evidence)) as consult,
              patch.object(routes, "generate_local_reply", side_effect=[bad, good]) as model):
            result = routes.send_message(1, MessageInput(content=question))
        self.assertEqual(model.call_count, 2)
        consult.assert_called_once()
        for call in model.call_args_list:
            self.assertEqual(call.kwargs["local_evidence"], evidence)
        self.assertIn(good, result["assistant_message"])
        self.assertIn("revalidado", result["assistant_message"])

    def test_pillow_textlength_unpack_repair_receives_migration_recipe(self):
        fence = chr(96) * 3
        prefix = (
            "from PIL import Image, ImageDraw, ImageFont\n"
            "im = Image.new('RGB', (800, 600), 'white')\n"
            "canvas = ImageDraw.Draw(im)\n"
            "font = ImageFont.truetype('arial.ttf', 24)\n"
        )
        question = (
            "Analise a compatibilidade com Pillow 10.0 e apresente uma versão corrigida.\n"
            f"{fence}python\n{prefix}w, h = canvas.textsize('Olá', font=font) # medir\n{fence}"
        )
        bad = f"{fence}python\n{prefix}w, h = canvas.textlength('Olá', font=font)\n{fence}"
        good = (
            f"{fence}python\n{prefix}"
            "l, t, r, b = canvas.textbbox((0, 0), 'Olá', font=font)\n"
            f"w, h = r - l, b - t\n{fence}"
        )
        with patch.object(routes, "connect", self.connect_test_db), \
             patch.object(routes, "get_config", return_value={"provider": "local"}), \
             patch.object(routes, "generate_local_reply", side_effect=[bad, good]) as model:
            result = routes.send_message(1, MessageInput(content=question))
        self.assertEqual(model.call_count, 2)
        initial = model.call_args_list[0].kwargs["memory_context"]
        repair = model.call_args.args[0][-1]["content"]
        for context in (initial, repair):
            self.assertIn("draw.textbbox((0, 0), text, font=font)", context)
            self.assertIn("width = right - left; height = bottom - top", context)
            self.assertIn("textlength() retorna somente o avanço", context)
        self.assertIn(good, result["assistant_message"])
        self.assertIn("revalidado", result["assistant_message"])

    def test_python_validation_keeps_intentional_error_and_does_not_retry(self):
        fence = chr(96) * 3
        bad = f"{fence}python\nif True\n    print(1)\n{fence}"
        with patch.object(routes, "connect", self.connect_test_db), \
             patch.object(routes, "get_config", return_value={"provider": "local"}), \
             patch.object(routes, "generate_local_reply", return_value=bad) as model:
            result = routes.send_message(1, MessageInput(content="Explique um exemplo de erro proposital de sintaxe Python."))
        model.assert_called_once()
        self.assertTrue(result["assistant_message"].endswith(bad))
        self.assertIn("Erro de sintaxe", result["assistant_message"])

    def test_original_python_review_evidence_reaches_model_once(self):
        fence = chr(96) * 3
        original = (
            'numero = input("Digite um número: ")\n\n'
            'for i in range(1, 11)\n'
            '    resultado = numero * i\n'
            '    print(f"{numero} x {i} = {resutado}")'
        )
        question = f"Analise o código Python e corrija os erros.\n{fence}python\n{original}\n{fence}"
        answer = f"{fence}python\nnumero = int(input())\nfor i in range(1, 11):\n    print(numero * i)\n{fence}"
        with patch.object(routes, "connect", self.connect_test_db), \
             patch.object(routes, "get_config", return_value={"provider": "local"}), \
             patch.object(routes, "generate_local_reply", return_value=answer) as model:
            result = routes.send_message(1, MessageInput(content=question))
        model.assert_called_once()
        context = model.call_args.kwargs["memory_context"]
        self.assertTrue(context.startswith("ANÁLISE ESTÁTICA DO CÓDIGO ORIGINAL"))
        self.assertIn("resutado", context)
        self.assertIn("str * int", context)
        self.assertIn("Cópia temporária", context)
        self.assertIn(original, model.call_args.args[0][-1]["content"])
        self.assertEqual(result["user_message"], question)
        self.assertIn("Nenhum problema detectado", result["assistant_message"])

    def test_zero_divisor_review_reaches_model_with_original_location(self):
        fence = chr(96) * 3
        question = f"Analise os erros.\n{fence}python\nif False:\n    x = 8 / 0\n{fence}"
        with patch.object(routes, "connect", self.connect_test_db), \
             patch.object(routes, "get_config", return_value={"provider": "local", "mode": "local"}), \
             patch.object(routes, "generate_local_reply", return_value="A expressão não é avaliada.") as model:
            result = routes.send_message(1, MessageInput(content=question))
        model.assert_called_once()
        context = model.call_args.kwargs["memory_context"]
        self.assertIn("Bloco 1, linha 2", context)
        self.assertIn("ZeroDivisionError se avaliada", context)
        self.assertEqual(result["user_message"], question)

    def test_original_python_review_not_added_to_normal_question(self):
        with patch.object(routes, "connect", self.connect_test_db), \
             patch.object(routes, "get_config", return_value={"provider": "local"}), \
             patch.object(routes, "generate_local_reply", return_value="Python é uma linguagem.") as model:
            routes.send_message(1, MessageInput(content="O que é Python?"))
        model.assert_called_once()
        self.assertNotIn("ANÁLISE ESTÁTICA DO CÓDIGO ORIGINAL", model.call_args.kwargs["memory_context"])

    def test_python_review_response_validates_explicit_final_code_not_teaching_fragments(self):
        fence = chr(96) * 3
        answer = (
            f"### Erro original\n{fence}python\nfor i in range(1, 11)\n{fence}\n\n"
            f"### Trecho explicativo\n{fence}python\nresultado = numero * i\n{fence}\n\n"
            f"### **Versão corrigida do código**\n{fence}python\n"
            f"numero = int(input())\nfor i in range(1, 11):\n    print(numero * i)\n{fence}"
        )
        with patch.object(routes, "connect", self.connect_test_db), \
             patch.object(routes, "get_config", return_value={"provider": "local"}), \
             patch.object(routes, "generate_local_reply", return_value=answer) as model:
            result = routes.send_message(1, MessageInput(content="Analise os erros do código e apresente a versão corrigida."))
        model.assert_called_once()
        self.assertTrue(result["assistant_message"].startswith(answer))
        self.assertIn("código final (bloco 3)", result["assistant_message"])
        self.assertNotIn("pontos de atenção", result["assistant_message"])

    def test_python_review_retries_bad_corrected_tabuada(self):
        fence = chr(96) * 3
        original = (
            'numero = input("Digite um número: ")\n\n'
            'for i in range(1, 11)\n    resultado = numero * i\n'
            '    print(f"{numero} x {i} = {resutado}")'
        )
        question = (
            "Analise o código Python abaixo, identifique todos os erros e apresente uma versão corrigida. "
            f"Explique cada correção realizada.\n{fence}python\n{original}\n{fence}"
        )
        bad = (
            f"### Versão corrigida:\n{fence}python\nnumero = int(input())\n"
            "resultado = numero * i\nfor i in range(1, 11):\n    resultado = numero * i\n"
            f"    print(resultado)\n{fence}\nO código funciona."
        )
        good = (
            f"### Código corrigido\n{fence}python\nnumero = int(input())\n"
            f"for i in range(1, 11):\n    print(numero * i)\n{fence}"
        )
        with patch.object(routes, "connect", self.connect_test_db), \
             patch.object(routes, "get_config", return_value={"provider": "local"}), \
             patch.object(routes, "generate_local_reply", side_effect=[bad, good]) as model:
            result = routes.send_message(1, MessageInput(content=question))
        self.assertEqual(model.call_count, 2)
        self.assertIn("Nome 'i'", model.call_args.args[0][-1]["content"])
        self.assertIn(good, result["assistant_message"])
        self.assertIn("revalidado", result["assistant_message"])
        self.assertNotIn("O código funciona.", result["assistant_message"])

    def test_python_review_failed_retry_does_not_publish_false_success(self):
        fence = chr(96) * 3
        bad = f"{fence}python\nprint(i)\n{fence}\nO código funciona."
        with patch.object(routes, "connect", self.connect_test_db), \
             patch.object(routes, "get_config", return_value={"provider": "local"}), \
             patch.object(routes, "generate_local_reply", side_effect=[bad, bad]) as model:
            result = routes.send_message(1, MessageInput(content="Analise e apresente o código corrigido."))
        self.assertEqual(model.call_count, 2)
        self.assertIn("Não foi possível validar", result["assistant_message"])
        self.assertIn("Nome 'i'", result["assistant_message"])
        self.assertNotIn(fence, result["assistant_message"])
        self.assertNotIn("O código funciona.", result["assistant_message"])
        with self.connect_test_db() as db:
            row = db.execute("SELECT content FROM messages WHERE role='assistant'").fetchone()
            self.assertEqual(row["content"], result["assistant_message"])

    def test_known_invalid_solution_is_withheld_even_when_retry_is_unavailable(self):
        fence = chr(96) * 3
        bad = f"{fence}python\nprint(unknown_name)\n{fence}\nO código funciona."
        with patch.object(routes, "connect", self.connect_test_db), \
             patch.object(routes, "get_config", return_value={"provider": "local"}), \
             patch.object(routes, "generate_local_reply", return_value=bad) as model:
            result = routes.send_message(1, MessageInput(content="Crie um código Python 3.99 e explique."))
        model.assert_called_once()
        self.assertIn("Não foi possível validar", result["assistant_message"])
        self.assertIn("unknown_name", result["assistant_message"])
        self.assertNotIn("O código funciona.", result["assistant_message"])

    def test_python_validation_failed_repair_preserves_diagnostic(self):
        fence = chr(96) * 3
        bad = f"{fence}python\nif True\n    print(1)\n{fence}"
        with patch.object(routes, "connect", self.connect_test_db), \
             patch.object(routes, "get_config", return_value={"provider": "local"}), \
             patch.object(routes, "generate_local_reply", side_effect=[bad, "sem código"]) as model:
            result = routes.send_message(1, MessageInput(content="Crie um código Python."))
        self.assertEqual(model.call_count, 2)
        self.assertIn("Não foi possível validar", result["assistant_message"])
        self.assertNotIn(bad, result["assistant_message"])
        self.assertIn("Erro de sintaxe", result["assistant_message"])

    def test_research_failure_explains_when_two_trusted_sources_were_not_found(self):
        reply = routes._build_research_failure_reply({
            "status": "insufficient_sources",
            "sources": [
                {"title": "Wikipédia", "url": "https://pt.wikipedia.org/wiki/Teste"}
            ],
        })

        self.assertIn("apenas 1 fonte confiável", reply)
        self.assertIn("duas fontes", reply)
        self.assertIn("não vou apresentar referências como se tivessem sido consultadas", reply)

    def test_research_failure_distinguishes_irrelevant_results_from_no_search_results(self):
        rejected = routes._build_research_failure_reply({
            "status": "no_relevant_sources",
            "search_candidate_total": 8,
            "extracted_candidate_total": 8,
            "sources": [],
        })
        self.assertIn("retornou 8 página(s)", rejected)
        self.assertIn("relevância e qualidade", rejected)
        self.assertIn("não significa que a internet não tenha informações", rejected)

        empty = routes._build_research_failure_reply({
            "status": "no_results",
            "search_candidate_total": 0,
            "sources": [],
            "notice": "O serviço de pesquisa não retornou resultados de páginas para esta consulta.",
        })
        self.assertIn("não retornou resultados de páginas", empty)

    def test_research_failure_explains_when_requested_primary_source_is_missing(self):
        reply = routes._build_research_failure_reply({
            "status": "primary_source_missing",
            "sources": [
                {
                    "title": "Reportagem independente",
                    "url": "https://example.org/lego-history",
                }
            ],
        })

        self.assertIn("Não foi encontrada uma página oficial temática", reply)
        self.assertIn("fonte institucional primária", reply)
        self.assertIn("não substituem a referência principal solicitada", reply)
        self.assertIn("não vou apresentar a pesquisa como corroborada", reply.casefold())

    def test_redundant_source_bibliography_is_removed_for_web_research_only(self):
        metadata = {
            "status": "ok",
            "provider": "Tavily Search",
            "sources": [{"url": "https://example.org/source"}],
        }
        answer = (
            "Santos Dumont foi um pioneiro da aviação. [1]\n\n"
            "**Fontes consultadas:**\n"
            "- [FONTE 1] [Fonte de teste](https://example.org/source)\n\n"
            "**Fontes consultadas · Internet**\n"
            "- [Fonte de teste](https://example.org/source)"
        )
        cleaned = routes._strip_redundant_web_sources(answer, metadata)
        self.assertEqual(cleaned, "Santos Dumont foi um pioneiro da aviação. [1]")

        youtube_metadata = {
            "status": "ok",
            "provider": "YouTube Data API",
            "sources": [{"url": "https://youtube.com/@canal"}],
        }
        self.assertEqual(
            routes._strip_redundant_web_sources(answer, youtube_metadata),
            answer,
        )
        failed_metadata = {**metadata, "status": "error"}
        self.assertEqual(
            routes._strip_redundant_web_sources(answer, failed_metadata),
            answer,
        )

    def test_research_citations_resolve_only_ids_exposed_to_the_model(self):
        metadata = {
            "status": "ok",
            "provider": "Tavily Search",
            "sources": [
                {"citation_id": "S01", "citation_number": 1, "shown_to_model": True},
                {"citation_id": "S02", "citation_number": 2, "shown_to_model": True},
                {"citation_id": "S03", "citation_number": 3, "shown_to_model": True},
                {"citation_id": "S08", "citation_number": 8, "shown_to_model": False},
            ],
            "model_source_ids": ["S01", "S02", "S03"],
        }
        answer = (
            "O primeiro voo ocorreu em outubro [[SRC:S02]]. "
            "O segundo aconteceu em novembro [[SRC:S01]]. "
            "Referência numérica inventada [8] e fonte não enviada [[SRC:S08]]."
        )

        normalized = routes._normalize_research_citations(answer, metadata)

        self.assertIn("outubro [2]", normalized)
        self.assertIn("novembro [1]", normalized)
        self.assertNotIn("[8]", normalized)
        self.assertNotIn("[[SRC:", normalized)
        self.assertEqual(
            metadata["citation_integrity"],
            {
                "status": "references_removed",
                "valid_references": 2,
                "removed_references": 2,
            },
        )
        self.assertIn("foram removidas", metadata["citation_notice"])

    def test_research_citation_validation_preserves_delimited_code(self):
        metadata = {
            "status": "ok",
            "provider": "Tavily Search",
            "sources": [{"citation_id": "S01", "citation_number": 1}],
            "model_source_ids": ["S01"],
        }
        fence = chr(96) * 3
        code = f"{fence}python\nlista = [7]\nif lista[0]:\n    print('[[SRC:S99]]  x')\n{fence}"
        answer = f"Use {chr(96)}lista[0]{chr(96)} [[SRC:S01]]. [8]\n\n{code}"
        expected = f"Use {chr(96)}lista[0]{chr(96)} [1].\n\n{code}"
        self.assertEqual(routes._normalize_research_citations(answer, metadata), expected)
        self.assertEqual(metadata["citation_integrity"], {
            "status": "references_removed", "valid_references": 1, "removed_references": 1,
        })

    def test_research_citation_validation_warns_when_model_returns_no_citations(self):
        metadata = {
            "status": "ok",
            "provider": "Tavily Search",
            "sources": [
                {"citation_id": "S01", "citation_number": 1},
                {"citation_id": "S02", "citation_number": 2},
            ],
            "model_source_ids": ["S01", "S02"],
        }
        answer = "A pesquisa encontrou dois acontecimentos históricos distintos."

        normalized = routes._normalize_research_citations(answer, metadata)

        self.assertEqual(normalized, answer)
        self.assertEqual(
            metadata["citation_integrity"],
            {
                "status": "no_references",
                "valid_references": 0,
                "removed_references": 0,
            },
        )
        self.assertIn("não apresentou citações vinculadas", metadata["citation_notice"])

    def test_research_citation_validation_preserves_legacy_messages_without_source_ids(self):
        metadata = {
            "status": "ok",
            "provider": "Tavily Search",
            "sources": [{"url": "https://example.org/source"}],
        }
        answer = "Afirmação antiga com referência [1]."

        self.assertEqual(
            routes._normalize_research_citations(answer, metadata),
            answer,
        )
        self.assertNotIn("citation_integrity", metadata)

    def test_failed_local_model_persists_user_message_as_failed(self):
        with patch.object(routes, "connect", self.connect_test_db), \
             patch.object(routes, "get_config", return_value={"provider": "local"}), \
             patch.object(
                 routes,
                 "generate_local_reply",
                 side_effect=LocalModelError("modelo indisponível"),
             ):
            with self.assertRaises(HTTPException) as caught:
                routes.send_message(1, MessageInput(content="Teste de falha"))

        self.assertEqual(caught.exception.status_code, 503)
        self.assertEqual(self.message_count(), 1)
        with self.connect_test_db() as db:
            message = db.execute(
                "SELECT role,content,generation_status,generation_error FROM messages"
            ).fetchone()
        self.assertEqual(message["role"], "user")
        self.assertEqual(message["content"], "Teste de falha")
        self.assertEqual(message["generation_status"], "failed")
        self.assertEqual(message["generation_error"], "modelo indisponível")

    def test_retry_reuses_failed_user_message_without_duplicating_it(self):
        with self.connect_test_db() as db:
            cursor = db.execute(
                "INSERT INTO messages("
                "conversation_id,role,content,generation_status,generation_error"
                ") VALUES(1,'user','Pergunta que falhou','failed','Erro anterior')"
            )
            message_id = cursor.lastrowid

        with patch.object(routes, "connect", self.connect_test_db), \
             patch.object(routes, "get_config", return_value={"provider": "demo"}), \
             patch.object(
                 routes, "generate_demo_reply", return_value="Resposta recuperada"
             ):
            result = routes.retry_message(1, message_id)

        self.assertEqual(result["user_message_id"], message_id)
        self.assertEqual(result["assistant_message"], "Resposta recuperada")
        self.assertEqual(self.message_count(), 2)
        with self.connect_test_db() as db:
            rows = db.execute(
                "SELECT id,role,content,generation_status,generation_error "
                "FROM messages ORDER BY id"
            ).fetchall()
        self.assertEqual(rows[0]["id"], message_id)
        self.assertEqual(rows[0]["role"], "user")
        self.assertEqual(rows[0]["generation_status"], "completed")
        self.assertIsNone(rows[0]["generation_error"])
        self.assertEqual(rows[1]["role"], "assistant")
        self.assertEqual(rows[1]["content"], "Resposta recuperada")

    def test_failed_retry_keeps_original_user_message_without_duplication(self):
        with self.connect_test_db() as db:
            cursor = db.execute(
                "INSERT INTO messages("
                "conversation_id,role,content,generation_status,generation_error"
                ") VALUES(1,'user','Pergunta para repetir','failed','Erro anterior')"
            )
            message_id = cursor.lastrowid

        with patch.object(routes, "connect", self.connect_test_db), \
             patch.object(routes, "get_config", return_value={"provider": "local"}), \
             patch.object(
                 routes,
                 "generate_local_reply",
                 side_effect=LocalModelError("Falha na nova geração"),
             ):
            with self.assertRaises(HTTPException) as caught:
                routes.retry_message(1, message_id)

        self.assertEqual(caught.exception.status_code, 503)
        self.assertEqual(self.message_count(), 1)
        with self.connect_test_db() as db:
            message = db.execute(
                "SELECT id,role,content,generation_status,generation_error "
                "FROM messages"
            ).fetchone()
        self.assertEqual(message["id"], message_id)
        self.assertEqual(message["role"], "user")
        self.assertEqual(message["content"], "Pergunta para repetir")
        self.assertEqual(message["generation_status"], "failed")
        self.assertEqual(message["generation_error"], "Falha na nova geração")

    def test_finalization_rolls_back_real_memory_and_index_on_failure_and_retry(self):
        for step in ("memory", "turn"):
            with self.subTest(step=step):
                with self.connect_test_db() as db:
                    cid = db.execute("INSERT INTO conversations(title) VALUES('Teste de rollback')").lastrowid
                target = routes if step == "memory" else routes.turn_index
                name = "persist_memory_from_history" if step == "memory" else "advance"
                real = getattr(target, name)

                def fail_after(*args, **kwargs):
                    real(*args, **kwargs)
                    raise RuntimeError("Falha de finalização injetada")

                with (patch.object(routes, "connect", self.connect_test_db),
                      patch.object(routes, "get_config", return_value={"provider": "demo"}),
                      patch.object(routes, "generate_demo_reply", return_value="Resposta"),
                      patch.object(target, name, side_effect=fail_after)):
                    with self.assertRaisesRegex(RuntimeError, "injetada"):
                        routes.send_message(cid, MessageInput(content="Meu projeto se chama Farol."))

                with self.connect_test_db() as db:
                    rows = db.execute(
                        "SELECT id,role,generation_status FROM messages WHERE conversation_id=?",
                        (cid,),
                    ).fetchall()
                    self.assertEqual(len(rows), 1)
                    self.assertEqual((rows[0]["role"], rows[0]["generation_status"]), ("user", "failed"))
                    mid = rows[0]["id"]
                    for table in ("conversation_memory", "conversation_memory_events",
                                  "memory_turns", "memory_progress"):
                        self.assertEqual(db.execute(f"SELECT count(*) FROM {table} WHERE conversation_id=?",
                                                    (cid,)).fetchone()[0], 0)
                    self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
                    self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])

                with (patch.object(routes, "connect", self.connect_test_db),
                      patch.object(routes, "get_config", return_value={"provider": "demo"}),
                      patch.object(routes, "generate_demo_reply", return_value="Resposta recuperada")):
                    result = routes.retry_message(cid, mid)
                    routes._mark_generation_failed(mid, "Falha de diagnóstico tardia")
                self.assertEqual(result["user_message_id"], mid)
                with self.connect_test_db() as db:
                    rows = db.execute(
                        "SELECT role,generation_status FROM messages WHERE conversation_id=? ORDER BY id",
                        (cid,),
                    ).fetchall()
                    self.assertEqual([tuple(row) for row in rows], [("user", "completed"), ("assistant", "completed")])
                    self.assertEqual(db.execute("SELECT count(*) FROM memory_progress WHERE conversation_id=?",
                                                (cid,)).fetchone()[0], 1)
                    self.assertGreater(db.execute("SELECT count(*) FROM conversation_memory WHERE conversation_id=?",
                                                  (cid,)).fetchone()[0], 0)

    def test_finalization_rejects_request_whose_state_changed_during_generation(self):
        def cancel_during_generation(_content):
            with self.connect_test_db() as db:
                db.execute("UPDATE messages SET generation_status='failed',generation_error='Interrompida' "
                           "WHERE conversation_id=1 AND role='user'")
            return "Resposta que não deve ser salva"

        with (patch.object(routes, "connect", self.connect_test_db),
              patch.object(routes, "get_config", return_value={"provider": "demo"}),
              patch.object(routes, "generate_demo_reply", side_effect=cancel_during_generation)):
            with self.assertRaises(HTTPException) as caught:
                routes.send_message(1, MessageInput(content="Mensagem em processamento"))
        self.assertEqual(caught.exception.status_code, 409)
        with self.connect_test_db() as db:
            rows = db.execute("SELECT role,generation_status,generation_error FROM messages").fetchall()
            self.assertEqual([tuple(row) for row in rows], [("user", "failed", "Interrompida")])

    def test_successful_demo_response_persists_both_messages(self):
        with patch.object(routes, "connect", self.connect_test_db), \
             patch.object(routes, "get_config", return_value={"provider": "demo"}), \
             patch.object(routes, "generate_demo_reply", return_value="Resposta de teste"):
            result = routes.send_message(1, MessageInput(content="Olá"))
        self.assertEqual(result["assistant_message"], "Resposta de teste")
        self.assertIsInstance(result["user_message_id"], int)
        self.assertIsInstance(result["assistant_message_id"], int)
        self.assertEqual(self.message_count(), 2)

    def test_explicit_preference_is_reused_in_a_different_conversation(self):
        preference = (
            "Quero estabelecer uma preferência: quando eu perguntar se você conhece "
            "um canal do YouTube, responda de maneira breve, explique o tema principal "
            "e apresente o link oficial, sem trazer estatísticas ou informações desnecessárias."
        )
        with patch.object(routes, "connect", self.connect_test_db), \
             patch.object(routes, "get_config", return_value={"provider": "demo"}), \
             patch.object(routes, "generate_demo_reply", return_value="Preferência registrada."):
            routes.send_message(1, MessageInput(content=preference))

        with self.connect_test_db() as db:
            db.execute(
                "INSERT INTO conversations(id,title,updated_at) VALUES(2,'Outra conversa','now')"
            )

        captured_context = {}

        def fake_local_reply(history, memory_context=None, **kwargs):
            captured_context["memory_context"] = memory_context or ""
            return "Resposta breve sobre o canal."

        with patch.object(routes, "connect", self.connect_test_db), \
             patch.object(routes, "get_config", return_value={"provider": "local"}), \
             patch.object(routes, "generate_local_reply", side_effect=fake_local_reply):
            result = routes.send_message(
                2, MessageInput(content="Você conhece o canal Curso em Vídeo?")
            )

        self.assertEqual(result["assistant_message"], "Resposta breve sobre o canal.")
        self.assertIn("PREFERÊNCIAS EXPLICITAMENTE DEFINIDAS", captured_context["memory_context"])
        self.assertIn("ESCOPO=youtube_channel", captured_context["memory_context"])
        self.assertIn("apresente o link oficial", captured_context["memory_context"])


    def test_learning_capability_answer_is_grounded_and_skips_model_and_research(self):
        question = (
            "Você aprende com as conversas e avaliações? Explique exatamente o que é "
            "armazenado, como isso influencia respostas futuras e se altera os pesos do Qwen."
        )
        with (
            patch.object(routes, "connect", self.connect_test_db),
            patch.object(
                routes,
                "get_config",
                return_value={
                    "provider": "local",
                    "mode": "hybrid",
                    "feedback_learning_enabled": "true",
                },
            ),
            patch.object(
                routes,
                "generate_local_reply",
                side_effect=AssertionError(
                    "A descrição do mecanismo deve ser determinística."
                ),
            ) as model_mock,
            patch.object(routes, "execute_research") as research_mock,
        ):
            result = routes.send_message(1, MessageInput(content=question))

        model_mock.assert_not_called()
        research_mock.assert_not_called()
        answer = result["assistant_message"]
        self.assertIn("não faz fine-tuning", answer)
        self.assertIn("não são modificados", answer)
        self.assertIn("categoria selecionada", answer)
        self.assertIn("comentário opcional", answer)
        self.assertIn("eventos de avaliação", answer)
        self.assertIn("evidência", answer)
        self.assertIn("1.000 caracteres", answer)
        self.assertIn("até 100 evidências", answer)
        self.assertIn("orientação", answer)
        self.assertIn("até oito orientações", answer)
        self.assertIn("contadores agregados", answer)
        self.assertIn("SQLite", answer)
        self.assertIn("aprendizado está ativado", answer)
        self.assertIn("sinal de satisfação", answer)
        self.assertIn("marcações independentes em respostas distintas", answer)
        self.assertIn("não apaga o comportamento", answer)
        self.assertIn("não é aceita automaticamente como verdade", answer)
        self.assertIn("o arquivo GGUF não são modificados", answer)
        self.assertNotIn("A AlexIA não armazena conversas ou avaliações", answer)
        self.assertEqual(result["source"], "application")

    def test_general_learning_help_reaches_model_instead_of_capability_reply(self):
        question = "Você pode me ensinar a treinar um cachorro?"
        with (
            patch.object(routes, "connect", self.connect_test_db),
            patch.object(routes, "get_config", return_value={"provider": "local", "mode": "hybrid"}),
            patch.object(routes, "generate_local_reply", return_value="Resposta de teste.") as model,
            patch.object(routes, "execute_research") as research,
        ):
            result = routes.send_message(1, MessageInput(content=question))
        model.assert_called_once()
        research.assert_not_called()
        self.assertEqual(result["source"], "local")

    def test_learning_capability_answer_reports_disabled_setting(self):
        with (
            patch.object(routes, "connect", self.connect_test_db),
            patch.object(
                routes,
                "get_config",
                return_value={
                    "provider": "local",
                    "mode": "local",
                    "feedback_learning_enabled": "false",
                },
            ),
            patch.object(
                routes,
                "generate_local_reply",
                side_effect=AssertionError(
                    "A descrição do mecanismo deve ser determinística."
                ),
            ) as model_mock,
        ):
            result = routes.send_message(
                1, MessageInput(content="A AlexIA aprende com minhas avaliações?")
            )

        model_mock.assert_not_called()
        self.assertIn(
            "opção de aprendizado está desativada",
            result["assistant_message"],
        )
        self.assertIn(
            "votos continuam sendo registrados como sinais compactos",
            result["assistant_message"],
        )

    def test_learning_capability_answer_explains_demo_provider_limit(self):
        with (
            patch.object(routes, "connect", self.connect_test_db),
            patch.object(
                routes,
                "get_config",
                return_value={
                    "provider": "demo",
                    "mode": "local",
                    "feedback_learning_enabled": "true",
                },
            ),
            patch.object(
                routes,
                "generate_demo_reply",
                side_effect=AssertionError(
                    "A descrição do mecanismo deve ser determinística."
                ),
            ) as model_mock,
        ):
            result = routes.send_message(
                1, MessageInput(content="O sistema aprende com feedback?")
            )

        model_mock.assert_not_called()
        self.assertIn(
            "provedor Demonstração não aplica",
            result["assistant_message"],
        )

    def test_model_file_location_question_does_not_start_web_research(self):
        question = (
            "Onde está armazenado o arquivo do modelo de IA utilizado pela AlexIA? "
            "Informe o caminho completo do arquivo ou explique caso não consiga identificar "
            "sua localização atual."
        )
        captured = {}

        def fake_local_reply(history, memory_context=None, **kwargs):
            captured["history"] = history
            return (
                "O arquivo configurado é Qwen3-8B-Q4_K_M.gguf. "
                "O caminho configurado deve ser informado conforme os dados locais."
            )

        with patch.object(routes, "connect", self.connect_test_db), \
             patch.object(
                 routes,
                 "get_config",
                 return_value={"provider": "local", "mode": "hybrid"},
             ), \
             patch.object(
                 routes,
                 "generate_local_reply",
                 side_effect=fake_local_reply,
             ), \
             patch.object(routes, "execute_research") as research_mock:
            result = routes.send_message(1, MessageInput(content=question))

        research_mock.assert_not_called()
        self.assertIsNone(result["research_metadata"])
        self.assertIn(question, captured["history"][-1]["content"])
        self.assertIn("Qwen3-8B-Q4_K_M.gguf", result["assistant_message"])

    def test_alexia_architecture_question_does_not_start_web_research(self):
        question = (
            "A AlexIA está hospedada na Alibaba Cloud ou é executada localmente no meu computador? "
            "Explique separadamente onde funciona a aplicação, onde ocorre a inferência da IA "
            "e como funciona a pesquisa pela internet."
        )
        captured = {}

        def fake_local_reply(history, memory_context=None, **kwargs):
            captured["memory_context"] = memory_context or ""
            return (
                "A aplicação e a inferência da AlexIA funcionam localmente. "
                "A pesquisa externa é separada e depende do modo Híbrido."
            )

        with patch.object(routes, "connect", self.connect_test_db), \
             patch.object(
                 routes,
                 "get_config",
                 return_value={"provider": "local", "mode": "hybrid"},
             ), \
             patch.object(
                 routes,
                 "generate_local_reply",
                 side_effect=fake_local_reply,
             ), \
             patch.object(routes, "execute_research") as research_mock:
            result = routes.send_message(1, MessageInput(content=question))

        research_mock.assert_not_called()
        self.assertIsNone(result["research_metadata"])
        self.assertIn("Tavily", captured["memory_context"])
        self.assertIn("YouTube Data API", captured["memory_context"])

    def test_alexia_model_question_skips_external_research_and_uses_local_model(self):
        question = (
            "Qual modelo de IA a AlexIA utiliza atualmente? Quem desenvolveu esse modelo? "
            "Isso significa que a AlexIA foi criada pela mesma empresa?"
        )
        captured = {}

        def fake_local_reply(history, memory_context=None, **kwargs):
            captured["history"] = history
            return (
                "A AlexIA utiliza o Qwen3-8B, desenvolvido pela Alibaba/Qwen. "
                "Isso não significa que a Alibaba tenha criado a aplicação AlexIA."
            )

        with patch.object(routes, "connect", self.connect_test_db), \
             patch.object(
                 routes,
                 "get_config",
                 return_value={"provider": "local", "mode": "hybrid"},
             ), \
             patch.object(
                 routes,
                 "generate_local_reply",
                 side_effect=fake_local_reply,
             ), \
             patch.object(routes, "execute_research") as research_mock:
            result = routes.send_message(1, MessageInput(content=question))

        research_mock.assert_not_called()
        self.assertIsNone(result["research_metadata"])
        self.assertIn(question, captured["history"][-1]["content"])
        self.assertIn("Qwen3-8B", result["assistant_message"])

    def test_unrecognized_preference_is_not_claimed_as_persisted(self):
        captured = {}

        def fake_local_reply(history, memory_context=None, **kwargs):
            captured["memory_context"] = memory_context or ""
            return "Essa preferência ainda não pode ser armazenada automaticamente."

        with patch.object(routes, "connect", self.connect_test_db), \
             patch.object(routes, "get_config", return_value={"provider": "local"}), \
             patch.object(routes, "generate_local_reply", side_effect=fake_local_reply):
            routes.send_message(
                1,
                MessageInput(
                    content=(
                        "Quero estabelecer uma preferência: quando eu perguntar sobre astronomia, "
                        "explique com analogias visuais."
                    )
                ),
            )

        self.assertIn("NÃO FOI ARMAZENADA", captured["memory_context"])
        with self.connect_test_db() as db:
            row = db.execute("SELECT COUNT(*) FROM user_preferences").fetchone()[0]
        self.assertEqual(row, 0)


    def test_delete_is_rejected_while_generation_is_running(self):
        generation_started = threading.Event()
        allow_generation_to_finish = threading.Event()
        worker_errors = []

        def slow_reply(_content):
            generation_started.set()
            if not allow_generation_to_finish.wait(timeout=3):
                raise RuntimeError("O teste não liberou a geração a tempo.")
            return "Resposta concluída"

        def run_generation():
            try:
                routes.send_message(1, MessageInput(content="Mensagem em processamento"))
            except Exception as exc:
                worker_errors.append(exc)

        with patch.object(routes, "connect", self.connect_test_db), \
             patch.object(routes, "get_config", return_value={"provider": "demo"}), \
             patch.object(routes, "generate_demo_reply", side_effect=slow_reply):
            worker = threading.Thread(target=run_generation)
            worker.start()
            try:
                self.assertTrue(generation_started.wait(timeout=2))
                with self.assertRaises(HTTPException) as caught:
                    routes.delete_conversation(1)
                self.assertEqual(caught.exception.status_code, 409)
                self.assertIn("Aguarde a conclusão", caught.exception.detail)
            finally:
                allow_generation_to_finish.set()
                worker.join(timeout=4)

        self.assertFalse(worker.is_alive())
        self.assertEqual(worker_errors, [])
        self.assertEqual(self.message_count(), 2)

        with patch.object(routes, "connect", self.connect_test_db):
            self.assertEqual(routes.delete_conversation(1), {"deleted": True})

    def test_response_is_not_persisted_when_conversation_was_deleted_externally(self):
        def delete_during_generation(_content):
            db = sqlite3.connect(self.db_path)
            try:
                db.execute("PRAGMA foreign_keys = ON")
                db.execute("DELETE FROM conversations WHERE id=1")
                db.commit()
            finally:
                db.close()
            return "Resposta que não deve ser salva"

        with patch.object(routes, "connect", self.connect_test_db), \
             patch.object(routes, "get_config", return_value={"provider": "demo"}), \
             patch.object(routes, "generate_demo_reply", side_effect=delete_during_generation):
            with self.assertRaises(HTTPException) as caught:
                routes.send_message(1, MessageInput(content="Mensagem em processamento"))

        self.assertEqual(caught.exception.status_code, 404)
        self.assertEqual(self.message_count(), 0)

    def test_concurrent_local_generation_is_rejected_instead_of_queued(self):
        with self.connect_test_db() as db:
            db.execute(
                "INSERT INTO conversations(id,title,updated_at) VALUES(2,'Segunda conversa','now')"
            )

        first_started = threading.Event()
        release_first = threading.Event()
        execution_order = []
        worker_errors = []

        def fake_local_reply(history, memory_context=None, **kwargs):
            content = history[-1]["content"].splitlines()[0]
            execution_order.append(content)
            if content == "primeira":
                first_started.set()
                if not release_first.wait(timeout=4):
                    raise RuntimeError("O teste não liberou a primeira geração.")
            return f"Resposta: {content}"

        def send_first():
            try:
                routes.send_message(1, MessageInput(content="primeira"))
            except Exception as exc:
                worker_errors.append(exc)

        with patch.object(routes, "connect", self.connect_test_db), \
             patch.object(routes, "get_config", return_value={"provider": "local"}), \
             patch.object(routes, "generate_local_reply", side_effect=fake_local_reply):
            first_worker = threading.Thread(target=send_first)
            first_worker.start()
            try:
                self.assertTrue(first_started.wait(timeout=2))
                with self.assertRaises(HTTPException) as caught:
                    routes.send_message(2, MessageInput(content="segunda"))

                self.assertEqual(caught.exception.status_code, 409)
                self.assertEqual(execution_order, ["primeira"])
                self.assertTrue(routes.local_generation_gate.is_busy())
            finally:
                release_first.set()
                first_worker.join(timeout=4)

        self.assertFalse(first_worker.is_alive())
        self.assertEqual(worker_errors, [])
        self.assertEqual(execution_order, ["primeira"])
        self.assertFalse(routes.local_generation_gate.is_busy())

    def test_local_model_cannot_be_stopped_while_a_generation_is_active_or_waiting(self):
        with patch.object(routes.local_generation_gate, "begin_shutdown", return_value=False), \
             patch.object(routes, "stop_local_server") as stop_server:
            with self.assertRaises(HTTPException) as caught:
                routes.local_stop()

        self.assertEqual(caught.exception.status_code, 409)
        stop_server.assert_not_called()

    def test_concurrent_local_generation_returns_http_409(self):
        with patch.object(routes, "get_config", return_value={"provider": "local"}), \
             patch.object(
                 routes.local_generation_gate,
                 "reserve",
                 side_effect=GenerationBusy("já existe uma geração em andamento"),
             ):
            with self.assertRaises(HTTPException) as caught:
                routes.send_message(1, MessageInput(content="Aguardar"))

        self.assertEqual(caught.exception.status_code, 409)

    def test_local_generation_is_rejected_while_model_shutdown_is_reserved(self):
        with patch.object(routes, "get_config", return_value={"provider": "local"}), \
             patch.object(
                 routes.local_generation_gate,
                 "reserve",
                 side_effect=GenerationShuttingDown("encerrando"),
             ):
            with self.assertRaises(HTTPException) as caught:
                routes.send_message(1, MessageInput(content="Aguardar"))

        self.assertEqual(caught.exception.status_code, 503)

    def test_shutdown_reservation_is_released_when_stopping_model_fails(self):
        with patch.object(routes, "stop_local_server", side_effect=RuntimeError("falha simulada")):
            with self.assertRaisesRegex(RuntimeError, "falha simulada"):
                routes.local_stop()

        self.assertFalse(routes.local_generation_gate.is_busy())

    def test_local_provider_receives_memory_and_persists_source_references(self):
        db = sqlite3.connect(self.db_path)
        initial_message = (
            "Estou planejando desenvolver um aplicativo de controle de gastos pessoais.\n"
            "Quero que seja uma aplicação web, Python no back-end e SQLite como banco de dados.\n"
            "Sem sistema de login nesta primeira versão."
        )
        try:
            cursor = db.execute(
                "INSERT INTO messages(conversation_id,role,content) VALUES(1,'user',?)",
                (initial_message,),
            )
            initial_message_id = cursor.lastrowid
            db.commit()
        finally:
            db.close()

        captured = {}

        def fake_local_reply(history, memory_context=None):
            captured["history"] = history
            captured["memory_context"] = memory_context
            return "## Sugestões pendentes:\n- Exportação de dados CSV/Excel."

        correction = "Ainda não escolhi entre Flask e FastAPI; essa decisão continua pendente."
        with patch.object(routes, "connect", self.connect_test_db), \
             patch.object(routes, "get_config", return_value={"provider": "local"}), \
             patch.object(routes, "generate_local_reply", side_effect=fake_local_reply):
            result = routes.send_message(1, MessageInput(content=correction))

        self.assertIn("Exportação", result["assistant_message"])
        self.assertIn("Back-end: Python", captured["memory_context"])
        self.assertIn("Banco de dados: SQLite", captured["memory_context"])
        self.assertIn("não haverá sistema de login", captured["memory_context"])
        self.assertIn("Framework Python ainda não escolhido", captured["memory_context"])

        db = sqlite3.connect(self.db_path)
        try:
            records = {
                row[0]: (row[1], row[2], row[3])
                for row in db.execute(
                    "SELECT memory_key, status, origin, source_message_id FROM conversation_memory"
                )
            }
        finally:
            db.close()

        self.assertEqual(records["constraint.login"][0], "confirmed")
        self.assertEqual(records["constraint.login"][1], "user")
        self.assertEqual(records["constraint.login"][2], initial_message_id)
        self.assertEqual(records["technology.backend_framework"][0], "pending")
        self.assertEqual(records["assistant_suggestion.export"][0], "pending")
        self.assertEqual(records["assistant_suggestion.export"][1], "assistant")
        self.assertIsNotNone(records["assistant_suggestion.export"][2])

        db = sqlite3.connect(self.db_path)
        try:
            export_event = db.execute(
                "SELECT origin, status, source_message_id, evidence_type "
                "FROM conversation_memory_events "
                "WHERE memory_key='assistant_suggestion.export'"
            ).fetchone()
            self.assertEqual(export_event[0], "assistant")
            self.assertEqual(export_event[1], "pending")
            assistant_message_id = db.execute(
                "SELECT id FROM messages WHERE role='assistant' ORDER BY id DESC LIMIT 1"
            ).fetchone()[0]
            self.assertEqual(export_event[2], assistant_message_id)
            self.assertTrue(export_event[3])
        finally:
            db.close()


    def test_analysis_of_requested_messages_is_sent_to_local_provider(self):
        db = sqlite3.connect(self.db_path)
        try:
            db.execute(
                "INSERT INTO messages(id,conversation_id,role,content) VALUES(72,1,'assistant',?)",
                ("Mensagem original #72\nConteúdo integral da primeira mensagem.",),
            )
            db.execute(
                "INSERT INTO messages(id,conversation_id,role,content) VALUES(76,1,'assistant',?)",
                ("Mensagem original #76\nConteúdo integral da segunda mensagem.",),
            )
            db.execute(
                "INSERT INTO conversations(id,title,updated_at) VALUES(2,'Outra conversa','now')"
            )
            db.execute(
                "INSERT INTO messages(id,conversation_id,role,content) VALUES(77,2,'assistant',?)",
                ("SEGREDO DE OUTRA CONVERSA",),
            )
            first, second = 72, 76
            db.commit()
        finally:
            db.close()

        captured = {}

        def fake_local_reply(
            history,
            memory_context=None,
            referenced_message_characters=0,
            referenced_message_context=None,
        ):
            captured["memory_context"] = memory_context
            captured["referenced_message_context"] = referenced_message_context
            captured["referenced_message_characters"] = referenced_message_characters
            return "Mensagens consultadas."

        request = f"Analise as mensagens #{first}, #{second}, #77 e #78 e compare o conteúdo entre elas."
        with (
            patch.object(routes, "connect", self.connect_test_db),
            patch.object(routes, "get_config", return_value={"provider": "local"}),
            patch.object(routes, "generate_local_reply", side_effect=fake_local_reply),
        ):
            result = routes.send_message(1, MessageInput(content=request))

        self.assertEqual(result["assistant_message"], "Mensagens consultadas.")
        self.assertIn("Mensagem original #72", captured["referenced_message_context"])
        self.assertIn("Conteúdo integral da primeira mensagem.", captured["referenced_message_context"])
        self.assertIn("Mensagem original #76", captured["referenced_message_context"])
        self.assertIn("Conteúdo integral da segunda mensagem.", captured["referenced_message_context"])
        self.assertNotIn("SEGREDO DE OUTRA CONVERSA", captured["referenced_message_context"])
        self.assertEqual(result["user_message_id"], 78)
        self.assertIn("IDs não encontrados nesta conversa: #77, #78", captured["referenced_message_context"])
        self.assertNotIn("MENSAGEM #78 | AUTOR=user", captured["referenced_message_context"])
        self.assertEqual(
            captured["referenced_message_characters"],
            len("Mensagem original #72\nConteúdo integral da primeira mensagem.")
            + len("Mensagem original #76\nConteúdo integral da segunda mensagem."),
        )

    def test_missing_message_id_is_reported_to_local_model_without_cross_conversation_lookup(self):
        captured = {}

        def fake_local_reply(
            history,
            memory_context=None,
            referenced_message_characters=0,
            referenced_message_context=None,
        ):
            captured["memory_context"] = memory_context
            captured["referenced_message_context"] = referenced_message_context
            captured["referenced_message_characters"] = referenced_message_characters
            return "Não encontrei essa mensagem nesta conversa."

        with (
            patch.object(routes, "connect", self.connect_test_db),
            patch.object(routes, "get_config", return_value={"provider": "local"}),
            patch.object(routes, "generate_local_reply", side_effect=fake_local_reply),
        ):
            result = routes.send_message(
                1,
                MessageInput(content="Analise a mensagem #999 e informe se há informação suficiente."),
            )

        self.assertIn(
            "IDs não encontrados nesta conversa: #999",
            captured["referenced_message_context"],
        )
        self.assertGreater(captured["referenced_message_characters"], 0)
        self.assertEqual(
            result["assistant_message"],
            "Não encontrei essa mensagem nesta conversa.",
        )

    def test_interrupted_local_generation_is_persisted_as_failed(self):
        with (
            patch.object(routes, "connect", self.connect_test_db),
            patch.object(routes, "get_config", return_value={"provider": "local"}),
            patch.object(
                routes,
                "generate_local_reply",
                side_effect=LocalModelError(
                    "A resposta foi interrompida pelo limite de tokens e não foi salva."
                ),
            ),
        ):
            with self.assertRaises(HTTPException) as caught:
                routes.send_message(
                    1,
                    MessageInput(content="Responda com bastante detalhes."),
                )
        self.assertEqual(caught.exception.status_code, 503)
        self.assertIn("não foi salva", caught.exception.detail)
        self.assertEqual(self.message_count(), 1)
        with self.connect_test_db() as db:
            message = db.execute(
                "SELECT generation_status,generation_error FROM messages"
            ).fetchone()
        self.assertEqual(message["generation_status"], "failed")
        self.assertIn("não foi salva", message["generation_error"])

    def test_message_location_returns_owning_conversation(self):
        db = sqlite3.connect(self.db_path)
        cursor = db.execute(
            "INSERT INTO messages(conversation_id,role,content) VALUES(1,'assistant','Mensagem de referência #72')"
        )
        message_id = cursor.lastrowid
        db.commit()
        db.close()
        with patch.object(routes, "connect", self.connect_test_db):
            result = routes.get_message_location(message_id)
        self.assertEqual(result["id"], message_id)
        self.assertEqual(result["conversation_id"], 1)
        self.assertEqual(result["role"], "assistant")
        self.assertEqual(result["conversation_title"], "Teste")

    def test_message_location_returns_404_for_unknown_id(self):
        with patch.object(routes, "connect", self.connect_test_db):
            with self.assertRaises(HTTPException) as caught:
                routes.get_message_location(999)
        self.assertEqual(caught.exception.status_code, 404)

    def test_search_unicode_literal_and_preserved_snippet(self):
        original = "ß"*240 + " PROGRAMAÇÃO com Alexandre 50%_"
        with self.connect_test_db() as db:
            db.execute("INSERT INTO messages(conversation_id,role,content) VALUES(1,'user',?)",
                       (original,))
        with patch.object(routes, "connect", self.connect_test_db):
            for term in ("programação", "programacao", "PROGRAMAÇÃO", "alexandre", "%_"):
                result = routes.search_messages(term)
                self.assertEqual(len(result), 1)
                self.assertIn("PROGRAMAÇÃO", result[0]["snippet"])
            self.assertEqual(routes.search_messages("%%"), [])

    def test_search_finds_messages_across_saved_conversations(self):
        db = sqlite3.connect(self.db_path)
        db.execute("INSERT INTO messages(conversation_id,role,content) VALUES(1,'user','Quero localizar esta mensagem especial')")
        db.execute("INSERT INTO conversations(id,title,updated_at) VALUES(2,'Outra conversa','now')")
        db.execute("INSERT INTO messages(conversation_id,role,content) VALUES(2,'assistant','A mensagem especial está aqui')")
        db.commit()
        db.close()
        with patch.object(routes, "connect", self.connect_test_db):
            results = routes.search_messages(q="mensagem especial")
        self.assertEqual(len(results), 2)
        self.assertEqual({item["conversation_id"] for item in results}, {1, 2})
        self.assertTrue(all("snippet" in item for item in results))

    def test_search_paginates_and_filters_without_duplicate_ids(self):
        with self.connect_test_db() as db:
            db.execute("INSERT INTO conversations(id,title) VALUES(2,'Outra')")
            for n in range(61):
                db.execute("INSERT INTO messages(conversation_id,role,content) VALUES(1,'user',?)",
                           (f"Busca comum {n}",))
            db.execute("INSERT INTO messages(conversation_id,role,content) VALUES(2,'user','Busca comum')")
        with patch.object(routes, "connect", self.connect_test_db):
            first = routes.search_messages("busca comum", conversation_id=1)
            second = routes.search_messages("busca comum", conversation_id=1, before_id=first[-1]["id"])
            self.assertEqual((len(first), len(second)), (50, 11))
            self.assertEqual(len({r["id"] for r in first+second}), 61)
            self.assertTrue(all(r["conversation_id"] == 1 for r in first+second))
            with self.assertRaises(HTTPException):
                routes.search_messages("busca", before_id=0)

    def test_search_rejects_queries_shorter_than_two_characters(self):
        with patch.object(routes, "connect", self.connect_test_db):
            with self.assertRaises(HTTPException) as caught:
                routes.search_messages(q="a")
        self.assertEqual(caught.exception.status_code, 422)

    def test_failed_local_model_does_not_persist_memory(self):
        with patch.object(routes, "connect", self.connect_test_db), \
             patch.object(routes, "get_config", return_value={"provider": "local"}), \
             patch.object(routes, "generate_local_reply", side_effect=LocalModelError("modelo indisponível")):
            with self.assertRaises(HTTPException):
                routes.send_message(
                    1,
                    MessageInput(content="Quero um aplicativo web de controle de gastos pessoais."),
                )

        db = sqlite3.connect(self.db_path)
        try:
            count = db.execute("SELECT COUNT(*) FROM conversation_memory").fetchone()[0]
        finally:
            db.close()
        self.assertEqual(count, 0)



    def test_literal_message_retrieval_bypasses_model_and_preserves_sqlite_content(self):
        original = (
            "Resumo antigo\n"
            "### Sugestões ainda não aprovadas\n"
            "- Exportação CSV\n"
            "Final armazenado: Pend"
        )
        db = sqlite3.connect(self.db_path)
        db.execute(
            "INSERT INTO messages(id,conversation_id,role,content) VALUES(72,1,'assistant',?)",
            (original,),
        )
        db.commit()
        db.close()

        request = (
            "Recupere as mensagens #72 e #73 diretamente do banco de dados desta conversa. "
            "Apresente o conteúdo integral, o autor e o número de caracteres, "
            "sem resumir ou alterar."
        )
        with (
            patch.object(routes, "connect", self.connect_test_db),
            patch.object(routes, "get_config", return_value={"provider": "local"}),
            patch.object(
                routes,
                "generate_local_reply",
                side_effect=AssertionError("A reprodução literal não deve chamar o modelo."),
            ),
        ):
            result = routes.send_message(1, MessageInput(content=request))

        self.assertIn(original, result["assistant_message"])
        self.assertIn("MENSAGEM #72 | AUTOR=assistant", result["assistant_message"])
        self.assertEqual(result["user_message_id"], 73)
        self.assertIn("MENSAGEM #73 | NÃO ENCONTRADA NESTA CONVERSA", result["assistant_message"])
        self.assertNotIn("MENSAGEM #73 | AUTOR=user", result["assistant_message"])
        self.assertIn(f"CARACTERES_ORIGINAIS={len(original)}", result["assistant_message"])
        self.assertEqual(result["source"], "sqlite")
        self.assertEqual(result["provider"], "local")

        db = sqlite3.connect(self.db_path)
        try:
            stored_reply = db.execute(
                "SELECT content FROM messages WHERE id=?",
                (result["assistant_message_id"],),
            ).fetchone()[0]
        finally:
            db.close()
        self.assertEqual(stored_reply, result["assistant_message"])

    def test_literal_character_window_bypasses_model_and_returns_exact_tail(self):
        original = "INÍCIO-" + ("0123456789" * 20) + "-FIM"
        db = sqlite3.connect(self.db_path)
        db.execute(
            "INSERT INTO messages(id,conversation_id,role,content) VALUES(72,1,'assistant',?)",
            (original,),
        )
        db.commit()
        db.close()

        request = (
            "Recupere a mensagem #72 e apresente somente os últimos 100 caracteres "
            "exatamente como estão armazenados no banco de dados."
        )
        with (
            patch.object(routes, "connect", self.connect_test_db),
            patch.object(routes, "get_config", return_value={"provider": "local"}),
            patch.object(
                routes,
                "generate_local_reply",
                side_effect=AssertionError("A janela literal não deve chamar o modelo."),
            ),
        ):
            result = routes.send_message(1, MessageInput(content=request))

        self.assertIn(original[-100:], result["assistant_message"])
        self.assertNotIn(original[:-100], result["assistant_message"])
        self.assertIn("CARACTERES_EXIBIDOS=100", result["assistant_message"])
        self.assertEqual(result["source"], "sqlite")



    def test_activity_endpoint_reports_memory_lookup_and_clears_after_completion(self):
        memory_started = threading.Event()
        allow_memory_to_finish = threading.Event()
        worker_errors = []

        def slow_memory_lookup(*_args, **_kwargs):
            memory_started.set()
            if not allow_memory_to_finish.wait(timeout=3):
                raise RuntimeError("O teste não liberou a consulta à memória a tempo.")
            return ""

        def run_generation():
            try:
                routes.send_message(1, MessageInput(content="Pergunta durante a consulta"))
            except Exception as exc:
                worker_errors.append(exc)

        routes.conversation_activity.clear(1)
        with patch.object(routes, "connect", self.connect_test_db), \
             patch.object(routes, "get_config", return_value={"provider": "demo"}), \
             patch.object(routes, "build_memory_context", side_effect=slow_memory_lookup), \
             patch.object(routes, "generate_demo_reply", return_value="Resposta concluída"):
            worker = threading.Thread(target=run_generation)
            worker.start()
            try:
                self.assertTrue(memory_started.wait(timeout=2))
                status = routes.conversation_activity_status(1)
                self.assertEqual(status, {"state": "memory_lookup"})
            finally:
                allow_memory_to_finish.set()
                worker.join(timeout=3)

        self.assertFalse(worker.is_alive())
        self.assertEqual(worker_errors, [])
        self.assertEqual(routes.conversation_activity_status(1)["state"], "idle")


    def test_repetition_category_and_a_change_of_vote_are_independent_of_length(self):
        cfg = {"provider": "local", "mode": "local", "feedback_learning_enabled": "true"}
        with (patch.object(routes, "connect", self.connect_test_db),
              patch.object(routes, "get_config", return_value=cfg),
              patch.object(routes, "generate_local_reply", return_value="Resposta.")):
            ids = []
            for question in ("O que é um arco-íris?", "Como funciona um relógio?"):
                result = routes.send_message(1, MessageInput(content=question))
                ids.append(result["assistant_message_id"])
                vote = routes.message_feedback(ids[-1], FeedbackInput(rating=-1, category="repetitive"))
                self.assertEqual(vote["learning"]["lesson_count"], len(ids) - 1)
            self.assertEqual(vote["learning"]["lessons"], ["global.avoid_repetition"])
            self.assertEqual(routes.get_conversation(1)["messages"][-1]["feedback_category"], "repetitive")
            routes.message_feedback(ids[-1], FeedbackInput(rating=1))
            status = routes.feedback_learning_status()
            self.assertEqual(status["feedback"], {"total": 2, "positive": 1, "negative": 1})
            self.assertEqual(status["lessons"], [])

    def test_explanation_applies_fact_checking_without_unrelated_correction_or_vote_totals(self):
        def reply(history, memory_context=None, feedback_delivery=None, **kwargs):
            if feedback_delivery is not None:
                feedback_delivery.record([{"role": "system", "content": memory_context or ""}])
            return "Resposta."

        cfg = {"provider": "local", "mode": "local", "feedback_learning_enabled": "true"}
        with (patch.object(routes, "connect", self.connect_test_db),
              patch.object(routes, "get_config", return_value=cfg),
              patch.object(routes, "generate_local_reply", side_effect=reply) as model):
            for vote in (FeedbackInput(rating=-1, comment="Você errou. Informação errada."),
                         FeedbackInput(rating=1)):
                result = routes.send_message(1, MessageInput(content="O que é uma lente?"))
                routes.message_feedback(result["assistant_message_id"], vote)
            result = routes.send_message(1, MessageInput(content="Por que o gelo flutua?"))
            context = model.call_args.kwargs["memory_context"]
            self.assertIn("Ao apresentar fatos", context)
            self.assertNotIn("Quando o usuário corrigir", context)
            self.assertNotIn("SINAL DE SATISFAÇÃO", context)
            self.assertNotIn("avaliações posteriores", context)
            with self.connect_test_db() as db:
                keys = db.execute(
                    "SELECT lesson_key FROM assistant_feedback_learning_applications "
                    "WHERE assistant_message_id=?", (result["assistant_message_id"],)
                )
                self.assertEqual([row[0] for row in keys], ["global.fact_verification"])
            # O provedor não confirmou entrega: não registrar uma aplicação.
            model.side_effect = lambda *args, **kwargs: "Resposta sem confirmação."
            skipped = routes.send_message(1, MessageInput(content="Por que o céu é azul?"))
            with self.connect_test_db() as db:
                self.assertEqual(db.execute(
                    "SELECT COUNT(*) FROM assistant_feedback_learning_applications "
                    "WHERE assistant_message_id=?", (skipped["assistant_message_id"],)
                ).fetchone()[0], 0)
            model.side_effect = reply
            routes.send_message(1, MessageInput(content="Na verdade, você errou. Confira."))
            self.assertIn("Quando o usuário corrigir", model.call_args.kwargs["memory_context"])

    def test_message_feedback_route_persists_rating_and_restores_it_in_history(self):
        with self.connect_test_db() as db:
            assistant_id = db.execute(
                "INSERT INTO messages(conversation_id,role,content) "
                "VALUES(1,'assistant','Resposta para avaliar')"
            ).lastrowid

        with patch.object(routes, "connect", self.connect_test_db):
            result = routes.message_feedback(
                assistant_id,
                FeedbackInput(
                    rating=-1,
                    comment="Os vídeos são de outro canal.",
                    category="wrong_youtube_channel",
                ),
            )
            conversation = routes.get_conversation(1)

        self.assertTrue(result["saved"])
        self.assertEqual(result["rating"], -1)
        assistant_message = next(
            item for item in conversation["messages"] if item["id"] == assistant_id
        )
        self.assertEqual(assistant_message["feedback_rating"], -1)
        self.assertEqual(
            assistant_message["feedback_comment"], "Os vídeos são de outro canal."
        )
        self.assertEqual(
            assistant_message["feedback_category"], "wrong_youtube_channel"
        )

        with self.connect_test_db() as db:
            saved = db.execute(
                "SELECT rating,comment,category FROM assistant_feedback "
                "WHERE assistant_message_id=?",
                (assistant_id,),
            ).fetchone()
        self.assertEqual(saved["rating"], -1)
        self.assertEqual(saved["comment"], "Os vídeos são de outro canal.")
        self.assertEqual(saved["category"], "wrong_youtube_channel")

    def test_negative_feedback_creates_learning_rule_and_can_be_audited(self):
        with self.connect_test_db() as db:
            db.execute(
                "INSERT INTO messages(conversation_id,role,content) "
                "VALUES(1,'user','Pesquise este canal do YouTube.')"
            )
            assistant_id = db.execute(
                "INSERT INTO messages(conversation_id,role,content) "
                "VALUES(1,'assistant','Resposta com vídeos de outro canal.')"
            ).lastrowid

        with patch.object(routes, "connect", self.connect_test_db):
            result = routes.message_feedback(
                assistant_id,
                FeedbackInput(
                    rating=-1,
                    comment="Os vídeos são de outro canal; confira o canal correto.",
                ),
            )
            summary = routes.feedback_learning_status()

        self.assertTrue(result["saved"])
        self.assertIn("youtube.channel_identity", result["learning"]["lessons"])
        self.assertGreaterEqual(result["learning"]["lesson_count"], 1)
        self.assertEqual(summary["feedback"]["negative"], 1)
        self.assertTrue(
            any(
                lesson["lesson_key"] == "youtube.channel_identity"
                for lesson in summary["lessons"]
            )
        )

    def test_learning_toggle_and_reset_preserve_feedback_history(self):
        with self.connect_test_db() as db:
            db.execute(
                "INSERT INTO messages(conversation_id,role,content) "
                "VALUES(1,'user','Pesquise um canal do YouTube.')"
            )
            assistant_id = db.execute(
                "INSERT INTO messages(conversation_id,role,content) "
                "VALUES(1,'assistant','Resposta.')"
            ).lastrowid

        with patch.object(routes, "connect", self.connect_test_db):
            routes.update_config(
                ConfigInput(
                    mode="hybrid",
                    provider="demo",
                    feedback_learning_enabled=False,
                )
            )
            disabled_result = routes.message_feedback(
                assistant_id,
                FeedbackInput(rating=-1, category="wrong_youtube_channel"),
            )
            disabled_status = routes.feedback_learning_status()

            self.assertFalse(disabled_status["enabled"])
            self.assertEqual(disabled_status["lessons"], [])
            self.assertEqual(disabled_result["learning"]["lesson_count"], 0)

            routes.update_config(
                ConfigInput(
                    mode="hybrid",
                    provider="demo",
                    feedback_learning_enabled=True,
                )
            )
            enabled_result = routes.message_feedback(
                assistant_id,
                FeedbackInput(
                    rating=-1,
                    category="wrong_youtube_channel",
                    comment="Os vídeos são de outro canal; confira a identidade.",
                ),
            )
            self.assertIn(
                "youtube.channel_identity",
                enabled_result["learning"]["lessons"],
            )

            reset_result = routes.reset_feedback_learning()
            final_status = routes.feedback_learning_status()

        self.assertTrue(reset_result["feedback_history_preserved"])
        self.assertTrue(final_status["enabled"])
        self.assertEqual(final_status["feedback"]["total"], 1)
        self.assertEqual(final_status["lessons"], [])

    def test_explicit_correction_is_saved_without_a_negative_vote(self):
        with self.connect_test_db() as db:
            db.execute(
                "INSERT INTO messages(conversation_id,role,content) "
                "VALUES(1,'user','Você conhece o canal Alexandre Galdino do YouTube?')"
            )
            db.execute(
                "INSERT INTO messages(conversation_id,role,content) "
                "VALUES(1,'assistant','É um canal de programação.')"
            )

        with patch.object(routes, "connect", self.connect_test_db), \
             patch.object(routes, "get_config", return_value={"provider": "demo"}), \
             patch.object(routes, "generate_demo_reply", return_value="Correção recebida."):
            routes.send_message(
                1,
                MessageInput(
                    content="O canal do link que te mandei fala de Path of Exile e de computador."
                ),
            )
            summary = routes.feedback_learning_status()

        self.assertTrue(
            any(
                lesson["lesson_key"] == "youtube.channel_identity"
                for lesson in summary["lessons"]
            )
        )
        self.assertTrue(
            any(
                lesson["lesson_key"] == "global.correction_reconciliation"
                for lesson in summary["lessons"]
            )
        )

    def test_learned_feedback_is_applied_in_a_different_conversation(self):
        with self.connect_test_db() as db:
            db.execute(
                "INSERT INTO conversations(id,title,updated_at) VALUES(2,'Nova conversa','now')"
            )
            db.execute(
                "INSERT INTO messages(conversation_id,role,content) "
                "VALUES(1,'user','Pesquise este canal do YouTube.')"
            )
            assistant_id = db.execute(
                "INSERT INTO messages(conversation_id,role,content) "
                "VALUES(1,'assistant','Resposta com vídeos de outro canal.')"
            ).lastrowid

        with patch.object(routes, "connect", self.connect_test_db):
            routes.message_feedback(
                assistant_id,
                FeedbackInput(
                    rating=-1,
                    comment="Os vídeos são de outro canal; confira o canal correto.",
                ),
            )

        captured = {}

        def fake_local_reply(history, memory_context=None, feedback_delivery=None):
            captured["memory_context"] = memory_context or ""
            if feedback_delivery is not None:
                feedback_delivery.record([{"role": "system", "content": memory_context or ""}])
            return "Resposta de teste."

        with patch.object(routes, "connect", self.connect_test_db), \
             patch.object(routes, "get_config", return_value={"provider": "local"}), \
             patch.object(routes, "generate_local_reply", side_effect=fake_local_reply):
            response = routes.send_message(
                2, MessageInput(content="Me fale sobre outro canal do YouTube.")
            )

        self.assertIn("canais homônimos", captured["memory_context"])
        self.assertIn("vídeo pertence ao canal exato", captured["memory_context"])

        with patch.object(routes, "connect", self.connect_test_db):
            before_rating = routes.feedback_learning_status()
            self.assertEqual(before_rating["applications"]["total"], 1)
            routes.message_feedback(
                response["assistant_message_id"],
                FeedbackInput(rating=1),
            )
            after_rating = routes.feedback_learning_status()

        self.assertEqual(after_rating["applications"]["positive"], 1)
        self.assertEqual(after_rating["applications"]["rated"], 1)
        lesson = next(
            item for item in after_rating["lessons"]
            if item["lesson_key"] == "youtube.channel_identity"
        )
        self.assertEqual(lesson["application_count"], 1)
        self.assertEqual(lesson["positive_outcomes"], 1)

        # Excluir tanto a conversa que originou a orientação quanto a conversa
        # que recebeu a aplicação deve apagar o histórico bruto, não o aprendizado.
        with patch.object(routes, "connect", self.connect_test_db):
            routes.delete_conversation(1)
            source_deleted = routes.feedback_learning_status()
            self.assertTrue(
                any(
                    item["lesson_key"] == "youtube.channel_identity"
                    for item in source_deleted["lessons"]
                )
            )
            routes.delete_conversation(2)
            after_all_chats_deleted = routes.feedback_learning_status()

        self.assertEqual(after_all_chats_deleted["feedback"]["total"], 2)
        self.assertEqual(after_all_chats_deleted["feedback"]["positive"], 1)
        self.assertEqual(after_all_chats_deleted["feedback"]["negative"], 1)
        preserved_lesson = next(
            item for item in after_all_chats_deleted["lessons"]
            if item["lesson_key"] == "youtube.channel_identity"
        )
        self.assertEqual(preserved_lesson["evidence_count"], 1)
        self.assertEqual(preserved_lesson["application_count"], 1)
        self.assertEqual(preserved_lesson["positive_outcomes"], 1)

        with patch.object(routes, "connect", self.connect_test_db):
            with routes.connect() as db:
                self.assertEqual(
                    db.execute("SELECT COUNT(*) FROM assistant_feedback").fetchone()[0],
                    0,
                )
                self.assertEqual(
                    db.execute("SELECT COUNT(*) FROM assistant_feedback_events").fetchone()[0],
                    0,
                )
                self.assertEqual(
                    db.execute(
                        "SELECT COUNT(*) FROM assistant_feedback_learning_evidence"
                    ).fetchone()[0],
                    0,
                )
                self.assertEqual(
                    db.execute(
                        "SELECT COUNT(*) FROM assistant_feedback_learning_applications"
                    ).fetchone()[0],
                    0,
                )

    def test_message_feedback_rejects_user_messages(self):
        with self.connect_test_db() as db:
            user_id = db.execute(
                "INSERT INTO messages(conversation_id,role,content) "
                "VALUES(1,'user','Pergunta do usuário')"
            ).lastrowid

        with patch.object(routes, "connect", self.connect_test_db):
            with self.assertRaises(HTTPException) as caught:
                routes.message_feedback(user_id, FeedbackInput(rating=-1))

        self.assertEqual(caught.exception.status_code, 404)

    def test_explicit_youtube_preference_reaches_local_model_in_another_conversation(self):
        with self.connect_test_db() as db:
            db.execute(
                "INSERT INTO conversations(id,title,updated_at) VALUES(2,'Segunda conversa','now')"
            )

        preference = (
            "Quero estabelecer uma preferência: quando eu perguntar se você conhece "
            "um canal do YouTube, responda brevemente, explique o tema principal, "
            "identifique o criador quando possível e apresente o link oficial. "
            "Não inclua estatísticas ou informações complementares que eu não solicitar."
        )
        captured_contexts = []

        def fake_local_reply(history, memory_context=None):
            captured_contexts.append(memory_context or "")
            return "Resposta de teste."

        with (
            patch.object(routes, "connect", self.connect_test_db),
            patch.object(routes, "get_config", return_value={"provider": "local"}),
            patch.object(routes, "generate_local_reply", side_effect=fake_local_reply),
        ):
            first = routes.send_message(1, MessageInput(content=preference))
            second = routes.send_message(
                2, MessageInput(content="Você conhece o canal Curso em Vídeo?")
            )

        self.assertEqual(first["provider"], "local")
        self.assertEqual(second["provider"], "local")
        self.assertEqual(len(captured_contexts), 2)

        second_context = captured_contexts[1]
        self.assertIn("PREFERÊNCIAS EXPLICITAMENTE DEFINIDAS PELO USUÁRIO", second_context)
        self.assertIn("aplique as preferências pertinentes como instruções do usuário", second_context)
        self.assertIn("ESCOPO=youtube_channel", second_context)
        self.assertIn("identifique o criador quando possível", second_context)
        self.assertIn("link oficial", second_context)
        self.assertIn("Não invente endereços, criadores ou estatísticas", second_context)

        with self.connect_test_db() as db:
            saved = db.execute(
                "SELECT scope,instruction,source_message_id FROM user_preferences "
                "WHERE preference_key='youtube.channel_response'"
            ).fetchone()
        self.assertIsNotNone(saved)
        self.assertEqual(saved["scope"], "youtube_channel")
        self.assertIn("identifique o criador quando possível", saved["instruction"])
        self.assertIsNotNone(saved["source_message_id"])


    def test_local_logic_request_gets_think_marker_without_persisting_it(self):
        captured = {}

        def fake_local_reply(history, memory_context=None, **kwargs):
            captured["history"] = history
            return "Resposta lógica de teste."

        question = (
            "Há três caixas, uma com maçãs, uma com laranjas e uma mista. "
            "Todas as etiquetas estão erradas. Resolva passo a passo."
        )
        with (
            patch.object(routes, "connect", self.connect_test_db),
            patch.object(routes, "get_config", return_value={"provider": "local"}),
            patch.object(routes, "generate_local_reply", side_effect=fake_local_reply),
        ):
            result = routes.send_message(1, MessageInput(content=question))

        self.assertTrue(captured["history"][-1]["content"].endswith("/think"))
        self.assertEqual(result["user_message"], question)
        with self.connect_test_db() as db:
            saved = db.execute(
                "SELECT content FROM messages WHERE role='user' ORDER BY id DESC LIMIT 1"
            ).fetchone()
        self.assertEqual(saved["content"], question)
        self.assertNotIn("/think", saved["content"])


    def test_hybrid_research_sources_are_sent_to_local_model_and_persisted(self):
        metadata = {
            "status": "ok",
            "provider": "Google Search (Gemini Grounding)",
            "query": "Python 3.14",
            "sources": [{
                "title": "Documentação Python",
                "url": "https://docs.python.org/3/",
                "domain": "docs.python.org",
                "snippet": "Documentação oficial.",
                "kind": "web",
                "citation_id": "S01",
                "citation_number": 1,
                "shown_to_model": True,
            }],
            "model_source_ids": ["S01"],
            "source_selection": {
                "target_total": 5,
                "selected_total": 1,
                "model_source_total": 1,
                "shortfall_total": 4,
                "wikipedia_included": False,
                "external_publisher_count": 1,
            },
            "search_queries": ["Python 3.14 official"],
            "search_suggestions_html": None,
        }
        captured = {}

        def fake_local_reply(history, memory_context=None, **kwargs):
            captured["history"] = history
            captured["memory_context"] = memory_context
            captured["research_metadata"] = kwargs.get("research_metadata")
            return "Resposta baseada na pesquisa."

        with patch.object(routes, "connect", self.connect_test_db), \
             patch.object(
                 routes,
                 "get_config",
                 return_value={"provider": "local", "mode": "hybrid"},
             ), \
             patch.object(
                 routes,
                 "execute_research",
                 return_value=("PESQUISA EXTERNA VERIFICÁVEL\n[1] Documentação Python", metadata),
             ) as mocked_research, \
             patch.object(routes, "generate_local_reply", side_effect=fake_local_reply):
            result = routes.send_message(
                1,
                MessageInput(content="Pesquise no Google sobre Python 3.14."),
            )

        mocked_research.assert_called_once()
        self.assertEqual(mocked_research.call_args.kwargs["topic"], "programming")
        self.assertIn("PESQUISA EXTERNA VERIFICÁVEL", captured["memory_context"])
        self.assertIs(captured["research_metadata"], result["research_metadata"])
        self.assertEqual(captured["research_metadata"]["model_source_ids"], ["S01"])
        self.assertEqual(result["research_metadata"]["status"], "ok")

        with self.connect_test_db() as db:
            row = db.execute(
                "SELECT research_metadata FROM messages WHERE role='assistant'"
            ).fetchone()
        stored = __import__("json").loads(row["research_metadata"])
        self.assertEqual(stored["sources"][0]["url"], "https://docs.python.org/3/")

        with patch.object(routes, "connect", self.connect_test_db):
            conversation = routes.get_conversation(1)
        assistant_message = next(
            item for item in conversation["messages"] if item["role"] == "assistant"
        )
        self.assertEqual(
            __import__("json").loads(assistant_message["research_metadata"])["status"],
            "ok",
        )

    def test_hybrid_factual_question_without_search_verb_uses_web_research(self):
        metadata = {
            "status": "ok",
            "provider": "Tavily Search",
            "sources": [{
                "title": "História oficial",
                "url": "https://example.org/history",
                "snippet": "McDonald's foi fundado em 1940 por Richard e Maurice McDonald em San Bernardino.",
                "citation_id": "S01",
                "citation_number": 1,
                "shown_to_model": True,
                "source_role": "external_publisher",
            }],
            "model_source_ids": ["S01"],
        }
        captured = {}

        def fake_local_reply(history, memory_context=None, **kwargs):
            captured["memory_context"] = memory_context
            captured["research_metadata"] = kwargs.get("research_metadata")
            return "O McDonald's foi fundado em 1940 por Richard e Maurice McDonald, em San Bernardino. [[SRC:S01]]"

        with (
            patch.object(routes, "connect", self.connect_test_db),
            patch.object(
                routes,
                "get_config",
                return_value={"provider": "local", "mode": "hybrid"},
            ),
            patch.object(
                routes,
                "execute_research",
                return_value=(
                    "PESQUISA EXTERNA VERIFICÁVEL\n"
                    "- [[SRC:S01]] História oficial | https://example.org/history | "
                    "McDonald's foi fundado em 1940 por Richard e Maurice McDonald em San Bernardino.",
                    metadata,
                ),
            ) as mocked_research,
            patch.object(routes, "generate_local_reply", side_effect=fake_local_reply),
        ):
            result = routes.send_message(
                1,
                MessageInput(content="Quando o McDonald's foi fundado?"),
            )

        mocked_research.assert_called_once()
        self.assertEqual(mocked_research.call_args.kwargs["topic"], "general")
        self.assertIn("PESQUISA EXTERNA VERIFICÁVEL", captured["memory_context"])
        self.assertIs(captured["research_metadata"], result["research_metadata"])
        self.assertIn("1940", result["assistant_message"])

    def test_public_place_lookup_researches_instead_of_guessing(self):
        questions = ("conhece a cidade de Aracati, CE?", "Você conhece o município de Itu, SP?")
        with (patch.object(routes, "connect", self.connect_test_db),
              patch.object(routes, "get_config", return_value={"provider": "local", "mode": "hybrid"}),
              patch.object(routes, "execute_research", return_value=("", {"status": "no_relevant_sources", "sources": []})) as research,
              patch.object(routes, "generate_local_reply", return_value="FATO INVENTADO") as model):
            for question in questions:
                reply = routes.send_message(1, MessageInput(content=question))
                self.assertNotIn("FATO INVENTADO", reply["assistant_message"])
                self.assertIn("fontes", reply["assistant_message"])
            self.assertEqual(research.call_count, len(questions))
            model.assert_not_called()

    def test_single_vetted_source_yields_cited_answer_with_limitation(self):
        def research(*args, **kwargs):
            return ("PESQUISA EXTERNA VERIFICÁVEL\n- [[SRC:S01]] Prefeitura | https://example.org/municipio | Fato documentado em 1950.",
                    {"status": "insufficient_sources", "provider": "Tavily Search",
                     "sources": [{"citation_id": "S01", "citation_number": 1, "shown_to_model": True,
                                  "title": "Prefeitura", "url": "https://example.org/municipio", "snippet": "Fato documentado em 1950."}],
                     "model_source_ids": ["S01"]})
        with (patch.object(routes, "connect", self.connect_test_db),
              patch.object(routes, "get_config", return_value={"provider": "local", "mode": "hybrid"}),
              patch.object(routes, "execute_research", side_effect=research) as search,
              patch.object(routes, "generate_local_reply", side_effect=["Fato documentado em 1950. [[SRC:S01]]", "Fato inventado em 1597. [[SRC:S01]]"])):
            first = routes.send_message(1, MessageInput(content="Me fale sobre a cidade de Aracati, CE."))
            self.assertIn("Fato documentado em 1950. [1]", first["assistant_message"])
            self.assertIn("sem confirmação independente", first["assistant_message"])
            second = routes.send_message(1, MessageInput(content="conhece Fortaleza?"))
            self.assertNotIn("1597", second["assistant_message"])
            self.assertEqual(search.call_args.args[0], "Me fale sobre a cidade de Fortaleza")

    def test_place_evidence_rejects_unsourced_population_and_named_attraction(self):
        metadata = {"factual_place": True, "citation_integrity": {"valid_references": 1, "removed_references": 0},
                    "model_source_ids": ["S01"],
                    "sources": [{"citation_id": "S01", "title": "Aracati",
                                 "snippet": "Aracati, Ceará, tem 10 km de litoral. Canoa Quebrada é uma praia."}]}
        self.assertTrue(routes._factual_answer_has_evidence("Aracati tem 10 km de litoral. [1]", metadata))
        self.assertFalse(routes._factual_answer_has_evidence("Aracati tem 50.000 habitantes. [1]", metadata))
        self.assertFalse(routes._factual_answer_has_evidence("Aracati tem a Praia do Forte. [1]", metadata))

    def test_foundation_year_requires_relation_not_merely_a_year_in_evidence(self):
        metadata = {"citation_integrity": {"valid_references": 1, "removed_references": 0},
                    "model_source_ids": ["S01"], "sources": [{"citation_id": "S01", "citation_number": 1,
                    "model_evidence": "Example was founded in 1932. The brand name was adopted in 1934."}]}
        self.assertTrue(routes._factual_answer_has_evidence("A empresa foi fundada em 1932. [1]", metadata))
        self.assertFalse(routes._factual_answer_has_evidence("A empresa foi fundada em 1934. [1]", metadata))

    def test_foundation_year_check_uses_cited_excerpts_and_markdown(self):
        metadata = {
            "citation_integrity": {"valid_references": 1, "removed_references": 0},
            "model_source_ids": ["S01", "S02"],
            "sources": [
                {"citation_id": "S01", "citation_number": 1,
                 "model_evidence": "A empresa foi fundada em 1932. A marca foi criada em 1934."},
                {"citation_id": "S02", "citation_number": 2,
                 "model_evidence": "A empresa foi fundada em 1934."},
            ],
        }
        self.assertTrue(routes._factual_answer_has_evidence("Foi fundada em **1932**. [1]", metadata))
        self.assertFalse(routes._factual_answer_has_evidence("Foi fundada em **1934**. [1]", metadata))
        self.assertFalse(routes._factual_answer_has_evidence("Em **1934**. [1]", metadata, foundation_lookup=True))
        self.assertTrue(routes._factual_answer_has_evidence("Em **1932**. [1]", metadata, foundation_lookup=True))
        self.assertFalse(routes._factual_answer_has_evidence("Evento em 1932. [2]", metadata))

    def test_foundation_relation_accepts_common_portuguese_and_english_forms(self):
        for excerpt in (
            "The company was founded by Alice Silva in 1932.",
            "Em 1932, a empresa foi fundada.",
            "Ano de fundação: 1932.",
        ):
            with self.subTest(excerpt=excerpt):
                self.assertEqual(routes._foundation_years(excerpt), {"1932"})
        self.assertEqual(routes._foundation_years("Fundada por Alice. Em 1934 mudou de nome."), set())

    def test_two_source_foundation_lookup_withholds_invented_year_without_retry(self):
        def research(*args, **kwargs):
            sources = [
                {"citation_id": "S01", "citation_number": 1, "shown_to_model": True,
                 "title": "História", "url": "https://example.org/history",
                 "snippet": "A empresa foi fundada em 1932. Em 1934 adotou a marca."},
                {"citation_id": "S02", "citation_number": 2, "shown_to_model": True,
                 "title": "Referência", "url": "https://example.com/history",
                 "snippet": "A empresa foi fundada em 1932."},
            ]
            return ("PESQUISA EXTERNA VERIFICÁVEL", {"status": "ok", "provider": "Tavily Search",
                    "sources": sources, "model_source_ids": ["S01", "S02"]})
        with (patch.object(routes, "connect", self.connect_test_db),
              patch.object(routes, "get_config", return_value={"provider": "local", "mode": "hybrid"}),
              patch.object(routes, "execute_research", side_effect=research) as search,
              patch.object(routes, "generate_local_reply", side_effect=[
                  "Foi fundada em **1934**. [[SRC:S01]]", "Foi fundada em **1932**. [[SRC:S01]]"]) as model):
            question = "Quando a empresa LEGO foi fundada?"
            bad = routes.send_message(1, MessageInput(content=question))
            self.assertNotIn("1934", bad["assistant_message"])
            self.assertEqual(bad["research_metadata"]["factual_evidence_status"], "withheld")
            good = routes.send_message(1, MessageInput(content=question))
            self.assertIn("1932", good["assistant_message"])
            self.assertEqual(search.call_count, 2)
            self.assertEqual(model.call_count, 2)

    def test_foundation_excerpt_fallback_is_attributed_and_bounded(self):
        source = {"citation_id": "S01", "citation_number": 1, "shown_to_model": True,
                  "title": "História da LEGO", "snippet": "A LEGO foi fundada em 1932 por Ole Kirk Kristiansen. Em 1934 a marca mudou.",
                  "model_evidence": "História | A LEGO foi fundada em 1932 por Ole Kirk Kristiansen."}
        metadata = {"model_source_ids": ["S01"], "sources": [source]}
        reply = routes._foundation_excerpt_reply("Quando a LEGO foi fundada?", metadata)
        self.assertIn("1932 por Ole Kirk Kristiansen", reply)
        self.assertIn("[1]", reply)
        self.assertNotIn("1934", reply)
        self.assertIsNone(routes._foundation_excerpt_reply("Quando a Microsoft foi fundada?", metadata))
        source["model_evidence"] = "História | trecho omitido"
        self.assertIsNone(routes._foundation_excerpt_reply("Quando a LEGO foi fundada?", metadata))
        source.pop("model_evidence")
        source["shown_to_model"] = False
        self.assertIsNone(routes._foundation_excerpt_reply("Quando a LEGO foi fundada?", metadata))

    def test_first_restaurant_opening_not_proof_of_company_foundation(self):
        evidence = "In 1940, Richard and Maurice McDonald opened the first McDonald's restaurant."
        self.assertEqual(routes._opening_years(evidence), {"1940"})
        metadata = {"citation_integrity": {"valid_references": 1, "removed_references": 0},
                    "model_source_ids": ["S01"], "sources": [{"citation_id": "S01", "citation_number": 1,
                    "model_evidence": evidence}]}
        self.assertTrue(routes._factual_answer_has_evidence(
            "Em 1940, os irmãos abriram o primeiro restaurante. [1]", metadata, foundation_lookup=True))
        self.assertFalse(routes._factual_answer_has_evidence(
            "A empresa foi fundada em 1940. [1]", metadata, foundation_lookup=True))

    def test_foundation_partial_primary_comparison_retains_sources_and_limitation(self):
        def research(*args, **kwargs):
            snippet = "McDonald's foi fundado em 1940 por dois irmãos."
            return ("PESQUISA EXTERNA VERIFICÁVEL\n- [[SRC:S01]] História | https://en.wikipedia.org/wiki/McDonald%27s | " + snippet,
                    {"status": "primary_source_missing", "provider": "Tavily Search",
                     "primary_source_required": True, "primary_source_found": False,
                     "sources": [{"citation_id": "S01", "citation_number": 1, "shown_to_model": True,
                                  "source_role": "wikipedia_reference", "title": "História",
                                  "url": "https://en.wikipedia.org/wiki/McDonald%27s", "snippet": snippet}],
                     "model_source_ids": ["S01"]})
        with (patch.object(routes, "connect", self.connect_test_db),
              patch.object(routes, "get_config", return_value={"provider": "local", "mode": "hybrid"}),
              patch.object(routes, "execute_research", side_effect=research) as search,
              patch.object(routes, "generate_local_reply", return_value="O McDonald's foi fundado em 1940, segundo a página oficial e a fonte independente [[SRC:S01]]. Ambas concordam com essa data.") as model):
            result = routes.send_message(1, MessageInput(content="Em que ano o McDonald's foi fundado? Compare a página oficial com uma fonte independente."))
            self.assertIn("1940", result["assistant_message"])
            self.assertNotIn("Ambas concordam", result["assistant_message"])
            self.assertNotIn("segundo a página oficial", result["assistant_message"])
            self.assertIn("Pesquisa parcial", result["assistant_message"])
            self.assertIn("sem confirmação independente", result["assistant_message"])
            self.assertFalse(result["research_metadata"]["primary_source_found"])
            self.assertEqual(result["research_metadata"]["original_status"], "primary_source_missing")
            self.assertEqual(result["research_metadata"]["status"], "primary_source_missing")
            self.assertIn("não foi localizada", model.call_args.kwargs["memory_context"])
            search.assert_called_once()
            model.assert_called_once()
            strict = routes.send_message(1, MessageInput(content="Quando o McDonald's foi fundado? Use somente a página oficial e compare com fonte independente."))
            self.assertNotIn("1940", strict["assistant_message"])
            self.assertEqual(model.call_count, 1)

    def test_false_source_claim_rejected_even_with_valid_year_and_citation(self):
        metadata = {"single_source": True, "partial_primary": True,
                    "citation_integrity": {"valid_references": 1, "removed_references": 0},
                    "model_source_ids": ["S01"], "sources": [
                        {"citation_id": "S01", "citation_number": 1, "source_role": "wikipedia_reference",
                         "model_evidence": "McDonald's foi fundado em 1940."}]}
        contradiction = "O McDonald's foi fundado em 1940, segundo a página oficial e a fonte independente [1]. Ambas concordam com essa data."
        self.assertFalse(routes._factual_answer_has_evidence(contradiction, metadata, foundation_lookup=True))
        self.assertFalse(routes._factual_answer_has_evidence(
            "A página oficial confirma 1940. [1]", metadata, foundation_lookup=True))
        self.assertTrue(routes._factual_answer_has_evidence(
            "McDonald's foi fundado em 1940. [1] Não encontrei a página oficial.", metadata, foundation_lookup=True))
        self.assertEqual(routes._foundation_date_reply("Em que ano o McDonald's foi fundado?", metadata),
                         "A fonte consultada situa a fundação em **1940**. [1]")
        self.assertIsNone(routes._foundation_date_reply("Quando o McDonald's foi fundado e quem foi o fundador?", metadata))

    def test_foundation_failed_generation_uses_short_source_excerpt_not_wrong_year(self):
        snippet = "A LEGO foi fundada em 1932 por Ole Kirk Kristiansen. A marca surgiu em 1934."
        metadata = {"status": "insufficient_sources", "provider": "Tavily Search",
                    "model_source_ids": ["S01"], "sources": [{"citation_id": "S01", "citation_number": 1,
                    "shown_to_model": True, "source_role": "wikipedia_reference", "title": "LEGO",
                    "url": "https://pt.wikipedia.org/wiki/Lego", "snippet": snippet}]}
        with (patch.object(routes, "connect", self.connect_test_db),
              patch.object(routes, "get_config", return_value={"provider": "local", "mode": "hybrid"}),
              patch.object(routes, "execute_research", return_value=(
                  "PESQUISA EXTERNA VERIFICÁVEL\n- [[SRC:S01]] LEGO | https://pt.wikipedia.org/wiki/Lego | " + snippet,
                  metadata)) as search,
              patch.object(routes, "generate_local_reply", return_value="A LEGO foi fundada em 1934. [[SRC:S01]]") as model):
            result = routes.send_message(1, MessageInput(content="Quando a LEGO foi fundada e quem foi seu fundador?"))
            self.assertIn("1932 por Ole Kirk Kristiansen", result["assistant_message"])
            self.assertNotIn("1934", result["assistant_message"])
            self.assertIn("sem confirmação independente", result["assistant_message"])
            self.assertEqual(result["research_metadata"]["factual_evidence_status"], "excerpt_only")
            self.assertEqual(result["research_metadata"]["citation_integrity"]["valid_references"], 1)
            search.assert_called_once()
            model.assert_called_once()

    def test_factual_year_check_does_not_use_excerpt_removed_from_prompt(self):
        metadata = {
            "citation_integrity": {"valid_references": [1], "removed_references": []},
            "model_source_ids": ["S01"],
            "sources": [{"citation_id": "S01", "title": "História", "snippet": "Evento em 1950.",
                         "model_evidence": "História | Trecho anterior."}],
        }
        self.assertFalse(routes._factual_answer_has_evidence("Evento em 1950. [1]", metadata))

    def test_historical_detail_never_invents_when_sources_fail(self):
        questions = (
            "agora me fale uma curiosidade histórica sobre a cidade de Aracati - ce",
            "Conte dois fatos históricos sobre a cidade de Curitiba.",
            "Faça um resumo sobre o mcdonalds e seu fundador",
        )
        with (patch.object(routes, "connect", self.connect_test_db),
              patch.object(routes, "get_config", return_value={"provider": "local", "mode": "hybrid"}),
              patch.object(routes, "execute_research", return_value=("", {"status": "no_relevant_sources", "sources": []})) as research,
              patch.object(routes, "generate_local_reply", return_value="FATO INVENTADO") as model):
            for question in questions:
                with self.subTest(question=question):
                    result = routes.send_message(1, MessageInput(content=question))
                    self.assertNotIn("FATO INVENTADO", result["assistant_message"])
                    self.assertIn("fontes", result["assistant_message"].lower())
            self.assertEqual(research.call_count, len(questions))
            model.assert_not_called()

    def test_historical_detail_requires_citation_in_generated_answer(self):
        def research(*args, **kwargs):
            return ("PESQUISA EXTERNA VERIFICÁVEL\n- [[SRC:S01]] Página | https://example.org/municipio | Fato documentado em 1950.",
                    {"status": "ok", "provider": "Tavily Search",
                     "sources": [{"citation_id": "S01", "citation_number": 1, "shown_to_model": True,
                                  "title": "Página", "url": "https://example.org/municipio", "snippet": "Fato documentado em 1950."}],
                     "model_source_ids": ["S01"]})
        question = "Me conte uma curiosidade histórica sobre a cidade de Itu."
        with (patch.object(routes, "connect", self.connect_test_db),
              patch.object(routes, "get_config", return_value={"provider": "local", "mode": "hybrid"}),
              patch.object(routes, "execute_research", side_effect=research),
              patch.object(routes, "generate_local_reply", side_effect=[
                  "FATO INVENTADO [[SRC:S99]]", "A cidade surgiu em 1597. [[SRC:S01]]", "Fato documentado em 1950. [[SRC:S01]]"]) as model):
            first = routes.send_message(1, MessageInput(content=question))
            self.assertNotIn("FATO INVENTADO", first["assistant_message"])
            self.assertIn("fontes", first["assistant_message"].lower())
            second = routes.send_message(1, MessageInput(content=question))
            self.assertNotIn("1597", second["assistant_message"])
            third = routes.send_message(1, MessageInput(content=question))
            self.assertIn("Fato documentado em 1950. [1]", third["assistant_message"])
            self.assertEqual(model.call_count, 3)

    def test_historical_detail_respects_local_and_explicit_no_search(self):
        for mode, question in (
            ("local", "Fale uma curiosidade histórica sobre a cidade de Curitiba."),
            ("hybrid", "Fale uma curiosidade histórica sobre a cidade de Curitiba sem pesquisar."),
        ):
            with (self.subTest(mode=mode),
                  patch.object(routes, "connect", self.connect_test_db),
                  patch.object(routes, "get_config", return_value={"provider": "local", "mode": mode, "sinapse_enabled": "false"}),
                  patch.object(routes, "execute_research") as research,
                  patch.object(routes, "generate_local_reply") as model):
                result = routes.send_message(1, MessageInput(content=question))
                self.assertIn("fontes verificáveis", result["assistant_message"])
                model.assert_not_called()
                research.assert_not_called()

    def test_hybrid_general_research_failure_never_generates_or_invents_sources(self):
        failure_cases = (
            ("not_configured", "serviço de pesquisa externa não está configurado"),
            ("disabled", "pesquisa externa está desativada"),
            ("no_results", "não retornou fontes externas verificáveis"),
            ("quota_exhausted", "limite de uso configurado no serviço de pesquisa"),
            ("rate_limited", "limite temporário de consultas"),
            ("error", "Não foi possível concluir a pesquisa externa"),
        )
        for status, expected_text in failure_cases:
            with self.subTest(status=status):
                metadata = {
                    "status": status,
                    "provider": "Google/YouTube",
                    "sources": [],
                    "notice": "Falha simulada para teste.",
                }
                with patch.object(routes, "connect", self.connect_test_db), \
                     patch.object(
                         routes,
                         "get_config",
                         return_value={"provider": "local", "mode": "hybrid"},
                     ), \
                     patch.object(
                         routes,
                         "execute_research",
                         return_value=("Aviso de pesquisa indisponível.", metadata),
                     ) as mocked_research, \
                     patch.object(
                         routes,
                         "generate_local_reply",
                         side_effect=AssertionError(
                             "O modelo local não pode improvisar quando a pesquisa falha."
                         ),
                     ) as mocked_model:
                    result = routes.send_message(
                        1,
                        MessageInput(
                            content=(
                                "Pesquise quem foi Santos Dumont e apresente um breve "
                                "resumo, incluindo as fontes consultadas."
                            )
                        ),
                    )

                mocked_research.assert_called_once()
                mocked_model.assert_not_called()
                self.assertIn(expected_text, result["assistant_message"])
                self.assertNotIn("Wikipedia", result["assistant_message"])
                self.assertNotIn("Revista Veja", result["assistant_message"])
                self.assertEqual(result["research_metadata"]["status"], status)
                self.assertEqual(result["research_metadata"]["sources"], [])
                self.assertTrue(result["research_metadata"]["notice_in_response"])

    def test_local_mode_explicit_research_does_not_call_web_or_local_model(self):
        with patch.object(routes, "connect", self.connect_test_db), \
             patch.object(
                 routes,
                 "get_config",
                 return_value={"provider": "local", "mode": "local"},
             ), \
             patch.object(
                 routes,
                 "execute_research",
             ) as mocked_research, \
             patch.object(
                 routes,
                 "generate_local_reply",
                 side_effect=AssertionError(
                     "O modelo local não deve simular uma pesquisa externa."
                 ),
             ) as mocked_model:
            result = routes.send_message(
                1,
                MessageInput(content="Pesquise no Google sobre Python 3.14."),
            )

        mocked_research.assert_not_called()
        mocked_model.assert_not_called()
        self.assertEqual(result["research_metadata"]["status"], "local_only")
        self.assertTrue(result["research_metadata"]["notice_in_response"])
        self.assertIn("modo Local", result["assistant_message"])
        self.assertIn("não vou apresentar referências", result["assistant_message"])



    def test_hybrid_youtube_query_without_sources_does_not_call_local_model(self):
        metadata = {
            "status": "not_configured",
            "provider": "YouTube Data API",
            "sources": [],
            "notice": "Configure YOUTUBE_API_KEY para pesquisar canais.",
        }
        with (
            patch.object(routes, "connect", self.connect_test_db),
            patch.object(
                routes,
                "get_config",
                return_value={"provider": "local", "mode": "hybrid"},
            ),
            patch.object(
                routes,
                "execute_research",
                return_value=("Pesquisa não configurada.", metadata),
            ),
            patch.object(
                routes,
                "generate_local_reply",
                side_effect=AssertionError(
                    "O modelo não deve responder sem fontes verificáveis."
                ),
            ) as mocked_model,
        ):
            result = routes.send_message(
                1,
                MessageInput(content="Pesquise sobre o canal Manual do Mundo."),
            )

        mocked_model.assert_not_called()
        self.assertIn("Não consegui verificar", result["assistant_message"])
        self.assertIn("YOUTUBE_API_KEY", result["assistant_message"])
        self.assertNotIn("Rafael Tavares", result["assistant_message"])
        self.assertEqual(result["research_metadata"]["status"], "not_configured")

    def test_hybrid_youtube_creator_question_uses_only_channel_metadata(self):
        metadata = {
            "status": "ok",
            "provider": "YouTube Data API",
            "query": "Manual do Mundo",
            "sources": [{
                "title": "Manual do Mundo",
                "url": "https://www.youtube.com/channel/UC1234567890abcdefghijk",
                "domain": "youtube.com",
                "snippet": "Ciência, experiências e curiosidades explicadas de forma prática.",
                "kind": "youtube_channel",
            }],
        }
        with (
            patch.object(routes, "connect", self.connect_test_db),
            patch.object(
                routes,
                "get_config",
                return_value={"provider": "local", "mode": "hybrid"},
            ),
            patch.object(routes, "execute_research", return_value=("contexto", metadata)),
            patch.object(
                routes,
                "generate_local_reply",
                side_effect=AssertionError(
                    "A resposta de canal deve ser montada com os metadados pesquisados."
                ),
            ) as mocked_model,
        ):
            result = routes.send_message(
                1,
                MessageInput(content="Quem criou o canal Manual do Mundo?"),
            )

        mocked_model.assert_not_called()
        answer = result["assistant_message"]
        self.assertIn("Manual do Mundo", answer)
        self.assertIn("Ciência, experiências", answer)
        self.assertIn("https://www.youtube.com/channel/UC1234567890abcdefghijk", answer)
        self.assertIn("Não encontrei uma informação confiável que identifique quem criou o canal.", answer)
        self.assertNotIn("Daniel Moraes", answer)
        self.assertNotIn("Rafael Tavares", answer)
        self.assertEqual(result["research_metadata"]["status"], "ok")

    def test_hybrid_youtube_official_question_presents_verified_channel_naturally(self):
        metadata = {
            "status": "ok",
            "provider": "YouTube Data API",
            "query": "Curso em Vídeo",
            "sources": [{
                "title": "Curso em Vídeo",
                "url": "https://www.youtube.com/@cursoemvideo",
                "domain": "youtube.com",
                "snippet": "O Curso em Vídeo é um dos maiores canais educacionais na área de programação! Criado pelo professor Gustavo Guanabara, oferece cursos gratuitos em videoaulas para aprender tecnologia do zero. Cursos de Algoritmo, PHP, Java, JavaScript, Python, HTML5, CSS3 e Git. Patrocínios e parcerias: comercial@example.com",
                "kind": "youtube_channel",
                "verification_status": "verified",
                "official_status": "confirmed",
            }],
            "validation": {
                "method": "search.list + channels.list",
                "status": "confirmed",
                "candidate_count": 3,
                "validated_count": 3,
                "channel_resource_confirmed": True,
                "official_identity_confirmed": True,
                "verification_badge_exposed_by_api": False,
                "verification_badge_checked_on_public_page": True,
            },
        }
        with (
            patch.object(routes, "connect", self.connect_test_db),
            patch.object(
                routes,
                "get_config",
                return_value={"provider": "local", "mode": "hybrid"},
            ),
            patch.object(routes, "execute_research", return_value=("contexto", metadata)),
            patch.object(
                routes,
                "generate_local_reply",
                side_effect=AssertionError(
                    "A resposta deve usar a validação e os metadados pesquisados."
                ),
            ) as mocked_model,
        ):
            result = routes.send_message(
                1,
                MessageInput(
                    content=(
                        "Pesquise sobre o canal Curso em Vídeo e forneça o link "
                        "do canal oficial."
                    )
                ),
            )

        mocked_model.assert_not_called()
        answer = result["assistant_message"]
        self.assertIn(
            "O **Curso em Vídeo** é um canal educacional criado pelo professor Gustavo Guanabara.",
            answer,
        )
        self.assertIn("Oferece cursos gratuitos de programação e tecnologia", answer)
        self.assertIn("Python", answer)
        self.assertIn("JavaScript", answer)
        self.assertIn("HTML5", answer)
        self.assertIn("**Canal oficial:**", answer)
        self.assertIn("https://www.youtube.com/@cursoemvideo", answer)
        self.assertIn("selo de verificação do YouTube", answer)
        self.assertNotIn("API", answer)
        self.assertNotIn("metadados", answer)
        self.assertNotIn("autenticidade", answer)
        self.assertNotIn("comercial@example.com", answer)
        self.assertNotIn("ID corresponde a um canal existente", answer)
        self.assertLess(len(answer), 650)

    def test_youtube_description_summary_is_short_and_creator_claim_is_attributed(self):
        description = (
            "O Curso em Vídeo é um dos maiores canais educacionais do YouTube na área "
            "de programação! Criado pelo professor Gustavo Guanabara, oferece cursos "
            "gratuitos em formato de videoaulas para quem quer aprender tecnologia do "
            "zero. Cursos de Algoritmo, PHP, Java, JavaScript, Python, HTML5, CSS3 e Git. "
            "Para obter certificado, visite a plataforma e envie um e-mail "
            "para comercial@example.com."
        )
        summary = routes._summarize_youtube_description(description)
        creator = routes._youtube_creator_claim(description)

        self.assertIn(
            "Oferece cursos gratuitos de programação e tecnologia em formato de "
            "videoaulas, voltados principalmente a iniciantes.",
            summary,
        )
        self.assertIn("Python", summary)
        self.assertIn("JavaScript", summary)
        self.assertNotIn("comercial@example.com", summary)
        self.assertEqual(creator, "professor Gustavo Guanabara")
        self.assertNotIn("comercial@example.com", summary)

    def test_hybrid_youtube_official_question_reports_failed_id_validation(self):
        metadata = {
            "status": "ok",
            "provider": "YouTube Data API",
            "query": "Curso em Vídeo",
            "sources": [{
                "title": "Curso em Vídeo",
                "url": "https://www.youtube.com/channel/UC1234567890abcdefghijk",
                "domain": "youtube.com",
                "snippet": "Descrição retornada pela busca.",
                "kind": "youtube_channel",
            }],
            "validation": {
                "method": "search.list + channels.list",
                "status": "lookup_failed",
                "candidate_count": 1,
                "validated_count": 0,
                "channel_resource_confirmed": False,
                "official_identity_confirmed": False,
                "verification_badge_exposed_by_api": False,
            },
        }
        with (
            patch.object(routes, "connect", self.connect_test_db),
            patch.object(
                routes,
                "get_config",
                return_value={"provider": "local", "mode": "hybrid"},
            ),
            patch.object(routes, "execute_research", return_value=("contexto", metadata)),
            patch.object(
                routes,
                "generate_local_reply",
                side_effect=AssertionError(
                    "A resposta deve declarar que a validação por ID falhou."
                ),
            ) as mocked_model,
        ):
            result = routes.send_message(
                1,
                MessageInput(
                    content=(
                        "Pesquise sobre o canal Curso em Vídeo e forneça o link "
                        "do canal oficial."
                    )
                ),
            )

        mocked_model.assert_not_called()
        answer = result["assistant_message"]
        self.assertIn(
            "Encontrei um possível canal chamado **Curso em Vídeo**",
            answer,
        )
        self.assertIn("Não consegui confirmar se este é o canal oficial.", answer)
        self.assertNotIn("API", answer)
        self.assertNotIn("metadados", answer)
        self.assertNotIn("ID corresponde a um canal existente", answer)

    def test_local_youtube_question_uses_local_model_without_external_research(self):
        captured = {}

        def fake_local_reply(history, memory_context=None, **kwargs):
            captured["context"] = memory_context or ""
            return "Não consigo confirmar o criador ou o link sem uma fonte."

        with (
            patch.object(routes, "connect", self.connect_test_db),
            patch.object(
                routes,
                "get_config",
                return_value={"provider": "local", "mode": "local"},
            ),
            patch.object(routes, "execute_research") as mocked_research,
            patch.object(
                routes,
                "generate_local_reply",
                side_effect=fake_local_reply,
            ) as mocked_model,
        ):
            result = routes.send_message(
                1,
                MessageInput(content="Você conhece o canal Curso em Vídeo?"),
            )

        mocked_research.assert_not_called()
        mocked_model.assert_called_once()
        self.assertIn("Identifique o criador apenas quando houver base confiável", captured["context"])
        self.assertIn("Não invente endereços, criadores", captured["context"])
        self.assertIn("Não consigo confirmar", result["assistant_message"])
        self.assertIsNone(result["research_metadata"])

    def test_no_external_search_is_respected_in_hybrid_and_local_modes(self):
        for mode in ("hybrid", "local"):
            for question in (
                "Você conhece o canal Curso em Vídeo? Sem pesquisa externa.",
                "Não pesquise. Qual é a cotação do dólar hoje?",
                "Compare o 14-Bis com o Demoiselle sem consultar a internet.",
            ):
                with self.subTest(mode=mode, question=question):
                    with (
                        patch.object(routes, "connect", self.connect_test_db),
                        patch.object(routes, "get_config", return_value={"provider": "local", "mode": mode}),
                        patch.object(routes, "execute_research") as research,
                        patch.object(routes, "generate_local_reply", return_value="Resposta local de teste.") as model,
                    ):
                        result = routes.send_message(1, MessageInput(content=question))
                    research.assert_not_called()
                    model.assert_called_once()
                    self.assertIsNone(result["research_metadata"])

    def test_hybrid_youtube_rejects_unverifiable_channel_url(self):
        metadata = {
            "status": "ok",
            "provider": "Google Search (Gemini Grounding)",
            "sources": [{
                "title": "Site falso",
                "url": "https://youtube.com.example.org/@manual",
                "domain": "youtube.com.example.org",
                "snippet": "Resultado não confiável.",
                "kind": "youtube_channel",
            }],
        }
        with (
            patch.object(routes, "connect", self.connect_test_db),
            patch.object(
                routes,
                "get_config",
                return_value={"provider": "local", "mode": "hybrid"},
            ),
            patch.object(routes, "execute_research", return_value=("contexto", metadata)),
            patch.object(
                routes,
                "generate_local_reply",
                side_effect=AssertionError("O modelo não deve inventar outro link."),
            ) as mocked_model,
        ):
            result = routes.send_message(
                1,
                MessageInput(content="Você conhece o canal Manual do Mundo?"),
            )

        mocked_model.assert_not_called()
        self.assertIn("não retornou um link verificável", result["assistant_message"])
        self.assertNotIn("youtube.com.example.org", result["assistant_message"])

    def test_generic_tv_channel_question_adds_guardrail_without_search(self):
        captured = {}

        def fake_local_reply(history, memory_context=None, **kwargs):
            captured["context"] = memory_context or ""
            return "Canais de TV por assinatura são distribuídos por operadoras."

        with (
            patch.object(routes, "connect", self.connect_test_db),
            patch.object(
                routes,
                "get_config",
                return_value={"provider": "local", "mode": "local"},
            ),
            patch.object(routes, "execute_research") as mocked_research,
            patch.object(routes, "generate_local_reply", side_effect=fake_local_reply),
        ):
            result = routes.send_message(
                1,
                MessageInput(content="Você conhece os canais de TV por assinatura?"),
            )

        mocked_research.assert_not_called()
        self.assertIn("Não use um canal do YouTube", captured["context"])
        self.assertNotIn("Manual do Mundo", result["assistant_message"])



    def test_research_answer_preserves_each_fact_and_only_resolves_its_citation(self):
        metadata = {
            "status": "ok",
            "provider": "Tavily Search",
            "model_source_ids": ["S01", "S02"],
            "sources": [
                {
                    "citation_id": "S01",
                    "citation_number": 1,
                    "title": "Fonte A",
                    "url": "https://a.example/14bis",
                },
                {
                    "citation_id": "S02",
                    "citation_number": 2,
                    "title": "Fonte B",
                    "url": "https://b.example/14bis",
                },
            ],
        }
        answer = (
            "A fonte A registra 60 metros em 23 de outubro de 1906 [[SRC:S01]]. "
            "A fonte B registra 220 metros em 12 de novembro de 1906 [[SRC:S02]]."
        )

        normalized = routes._normalize_research_citations(answer, metadata)

        self.assertEqual(
            normalized,
            "A fonte A registra 60 metros em 23 de outubro de 1906 [1]. "
            "A fonte B registra 220 metros em 12 de novembro de 1906 [2].",
        )
        self.assertEqual(metadata["citation_integrity"]["status"], "checked")
        self.assertEqual(metadata["citation_integrity"]["valid_references"], 2)



if __name__ == "__main__":
    unittest.main()
