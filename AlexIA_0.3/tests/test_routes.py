import sqlite3
import tempfile
import threading
import time
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException

from backend.api import routes
from backend.api.routes import (
    FeedbackInput,
    MessageInput,
    ResearchInput,
    ResearchReadInput,
)
from backend.research.youtube_provider import ChannelInfo
from backend.providers.local import LocalModelError
from backend.providers.generation_queue import (
    GenerationQueueFull,
    GenerationQueueShuttingDown,
)
from backend.memory.conversation_memory import ensure_memory_schema
from backend.learning.store import ensure_learning_schema


class MessagePersistenceTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test.sqlite3"
        db = sqlite3.connect(self.db_path)
        try:
            db.executescript("""
                CREATE TABLE conversations (id INTEGER PRIMARY KEY, title TEXT, updated_at TEXT);
                CREATE TABLE messages (id INTEGER PRIMARY KEY AUTOINCREMENT, conversation_id INTEGER, role TEXT, content TEXT, created_at TEXT NOT NULL DEFAULT 'now', generation_status TEXT NOT NULL DEFAULT 'completed', generation_error TEXT, FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE);
                INSERT INTO conversations(id,title,updated_at) VALUES(1,'Teste','now');
            """)
            ensure_memory_schema(db)
            ensure_learning_schema(db)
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

    def test_successful_demo_response_persists_both_messages(self):
        with patch.object(routes, "connect", self.connect_test_db), \
             patch.object(routes, "get_config", return_value={"provider": "demo"}), \
             patch.object(routes, "generate_demo_reply", return_value="Resposta de teste"):
            result = routes.send_message(1, MessageInput(content="Olá"))
        self.assertEqual(result["assistant_message"], "Resposta de teste")
        self.assertIsInstance(result["user_message_id"], int)
        self.assertIsInstance(result["assistant_message_id"], int)
        self.assertEqual(self.message_count(), 2)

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

    def test_local_generations_from_different_conversations_follow_global_fifo_queue(self):
        with self.connect_test_db() as db:
            db.execute(
                "INSERT INTO conversations(id,title,updated_at) VALUES(2,'Segunda conversa','now')"
            )

        first_started = threading.Event()
        release_first = threading.Event()
        execution_order = []
        worker_errors = []

        def fake_local_reply(history, memory_context=None, **kwargs):
            content = history[-1]["content"]
            execution_order.append(content)
            if content == "primeira":
                first_started.set()
                if not release_first.wait(timeout=4):
                    raise RuntimeError("O teste não liberou a primeira geração.")
            return f"Resposta: {content}"

        def send(conversation_id, content):
            try:
                routes.send_message(conversation_id, MessageInput(content=content))
            except Exception as exc:
                worker_errors.append(exc)

        with patch.object(routes, "connect", self.connect_test_db), \
             patch.object(routes, "get_config", return_value={"provider": "local"}), \
             patch.object(routes, "generate_local_reply", side_effect=fake_local_reply):
            first_worker = threading.Thread(target=send, args=(1, "primeira"))
            first_worker.start()
            self.assertTrue(first_started.wait(timeout=2))

            second_worker = threading.Thread(target=send, args=(2, "segunda"))
            second_worker.start()

            deadline = time.monotonic() + 2
            status = routes.local_queue_status(2)
            while time.monotonic() < deadline and status["state"] != "queued":
                time.sleep(0.01)
                status = routes.local_queue_status(2)

            self.assertEqual(status["state"], "queued")
            self.assertEqual(status["position"], 1)
            self.assertEqual(execution_order, ["primeira"])

            with self.assertRaises(HTTPException) as caught:
                routes.delete_conversation(2)
            self.assertEqual(caught.exception.status_code, 409)

            release_first.set()
            first_worker.join(timeout=4)
            second_worker.join(timeout=4)

        self.assertFalse(first_worker.is_alive())
        self.assertFalse(second_worker.is_alive())
        self.assertEqual(worker_errors, [])
        self.assertEqual(execution_order, ["primeira", "segunda"])
        self.assertEqual(routes.local_queue_status(2)["state"], "idle")

    def test_local_model_cannot_be_stopped_while_a_generation_is_active_or_waiting(self):
        with patch.object(routes.local_generation_queue, "begin_shutdown", return_value=False), \
             patch.object(routes, "stop_local_server") as stop_server:
            with self.assertRaises(HTTPException) as caught:
                routes.local_stop()

        self.assertEqual(caught.exception.status_code, 409)
        stop_server.assert_not_called()

    def test_full_local_generation_queue_returns_http_429(self):
        with patch.object(routes, "get_config", return_value={"provider": "local"}), \
             patch.object(
                 routes.local_generation_queue,
                 "enqueue",
                 side_effect=GenerationQueueFull("fila cheia"),
             ):
            with self.assertRaises(HTTPException) as caught:
                routes.send_message(1, MessageInput(content="Aguardar"))

        self.assertEqual(caught.exception.status_code, 429)

    def test_local_generation_is_rejected_while_model_shutdown_is_reserved(self):
        with patch.object(routes, "get_config", return_value={"provider": "local"}), \
             patch.object(
                 routes.local_generation_queue,
                 "enqueue",
                 side_effect=GenerationQueueShuttingDown("encerrando"),
             ):
            with self.assertRaises(HTTPException) as caught:
                routes.send_message(1, MessageInput(content="Aguardar"))

        self.assertEqual(caught.exception.status_code, 503)

    def test_shutdown_reservation_is_released_when_stopping_model_fails(self):
        with patch.object(routes, "stop_local_server", side_effect=RuntimeError("falha simulada")):
            with self.assertRaisesRegex(RuntimeError, "falha simulada"):
                routes.local_stop()

        self.assertFalse(routes.local_generation_queue.is_busy())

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

        request = f"Analise as mensagens #{first} e #{second} e compare o conteúdo entre elas."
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

    def test_search_rejects_queries_shorter_than_two_characters(self):
        with patch.object(routes, "connect", self.connect_test_db):
            with self.assertRaises(HTTPException) as caught:
                routes.search_messages(q="a")
        self.assertEqual(caught.exception.status_code, 422)

    def test_message_feedback_route_persists_rating(self):
        with self.connect_test_db() as db:
            assistant_id = db.execute(
                "INSERT INTO messages(conversation_id,role,content) "
                "VALUES(1,'assistant','Resposta para avaliar')"
            ).lastrowid

        with patch.object(routes, "connect", self.connect_test_db):
            result = routes.message_feedback(
                assistant_id, FeedbackInput(rating=1, comment="Boa resposta.")
            )

        self.assertTrue(result["saved"])
        self.assertEqual(result["rating"], 1)
        with self.connect_test_db() as db:
            saved = db.execute(
                "SELECT rating,comment FROM assistant_feedback "
                "WHERE assistant_message_id=?",
                (assistant_id,),
            ).fetchone()
        self.assertEqual(saved["rating"], 1)
        self.assertEqual(saved["comment"], "Boa resposta.")

    def test_learning_preferences_can_be_listed_and_removed(self):
        with self.connect_test_db() as db:
            db.execute(
                "INSERT INTO learned_preferences("
                "preference_hash,content,source_conversation_id,source_message_id"
                ") VALUES('pref-hash','Prefiro exemplos práticos.',1,1)"
            )

        with patch.object(routes, "connect", self.connect_test_db):
            preferences = routes.learning_preferences()
            result = routes.delete_learning_preference(preferences[0]["id"])
            remaining = routes.learning_preferences()

        self.assertEqual(len(preferences), 1)
        self.assertEqual(preferences[0]["content"], "Prefiro exemplos práticos.")
        self.assertTrue(result["deleted"])
        self.assertEqual(remaining, [])

    def test_research_pipeline_passes_sources_to_local_model_and_persists_metrics(self):
        sources = [{
            "id": 1,
            "title": "Documentação do FastAPI",
            "source": "fastapi.tiangolo.com",
            "url": "https://fastapi.tiangolo.com/",
            "published": None,
            "snippet": "FastAPI é um framework web para Python.",
            "backend": "google",
        }]
        payload = {
            "scope": "web",
            "backend": "google",
            "results": sources,
            "backend_metrics": [
                {"backend": "auto", "result_count": 0, "success": False, "latency_ms": 12},
                {"backend": "google", "result_count": 1, "success": True, "latency_ms": 27},
            ],
        }
        captured = {}

        def fake_local_reply(history, memory_context=None, research_context=None, **kwargs):
            captured["research_context"] = research_context
            return "Resposta baseada nas fontes consultadas."

        with (
            patch.object(routes, "connect", self.connect_test_db),
            patch.object(routes, "get_config", return_value={"provider": "local"}),
            patch.object(routes, "search_web", return_value=payload),
            patch.object(routes, "enrich_research_results", side_effect=lambda items, scope, max_pages=2: items),
            patch.object(routes, "generate_local_reply", side_effect=fake_local_reply),
        ):
            result = routes.send_message(
                1, MessageInput(content="Pesquise a documentação do FastAPI")
            )

        self.assertEqual(result["source"], "research")
        self.assertIn("fastapi.tiangolo.com", captured["research_context"])
        self.assertIn("https://fastapi.tiangolo.com/", result["assistant_message"])
        with self.connect_test_db() as db:
            events = db.execute(
                "SELECT provider,success,latency_ms FROM research_events ORDER BY id"
            ).fetchall()
        self.assertEqual(
            [(row["provider"], row["success"], row["latency_ms"]) for row in events],
            [("ddgs:auto", 0, 12), ("ddgs:google", 1, 27)],
        )

    def test_latest_channel_video_uses_backend_lookup_and_skips_local_model(self):
        channel_url = "https://www.youtube.com/@alexandregaldino5508"
        with self.connect_test_db() as db:
            db.execute(
                "INSERT INTO messages(conversation_id,role,content) VALUES(1,'user',?)",
                (f"Este é meu canal: {channel_url}",),
            )

        latest = routes.LatestVideo(
            channel_id="UC" + "a" * 22,
            channel_title="Alexandre Galdino",
            channel_handle="/@alexandregaldino5508",
            video_id="abcdefghijk",
            title="Como Importar uma Build Planner no Path of Exile 2",
            url="https://www.youtube.com/watch?v=abcdefghijk",
            published_at="2026-07-14",
        )
        captured = {}

        def fake_lookup(target):
            captured["target"] = target
            return latest

        with (
            patch.object(routes, "connect", self.connect_test_db),
            patch.object(routes, "get_config", return_value={"provider": "local"}),
            patch.object(routes, "fetch_latest_video", side_effect=fake_lookup),
            patch.object(routes, "generate_local_reply") as generate,
            patch.object(routes, "search_web") as generic_search,
        ):
            result = routes.send_message(
                1,
                MessageInput(content="Qual foi o último vídeo do meu canal?"),
            )
            generate.assert_not_called()
            generic_search.assert_not_called()

        self.assertEqual(captured["target"], channel_url)
        self.assertIn("Como Importar uma Build Planner", result["assistant_message"])
        self.assertIn("14/07/2026", result["assistant_message"])
        self.assertIn("https://www.youtube.com/watch?v=abcdefghijk", result["assistant_message"])

    def test_explicit_channel_research_uses_youtube_html_provider(self):
        channel = ChannelInfo(
            channel_id="UC" + "a" * 22,
            title="Alexandre Galdino",
            handle="/@alexandregaldino5508",
            url="https://www.youtube.com/@alexandregaldino5508",
            description="Canal pessoal com vídeos sobre jogos e tecnologia.",
        )
        captured = {}

        def fake_lookup(target):
            captured["target"] = target
            return channel

        question = "Consegue pesquisar pra mim o canal Alexandre Galdino no YT?"
        with (
            patch.object(routes, "connect", self.connect_test_db),
            patch.object(routes, "get_config", return_value={"provider": "local"}),
            patch.object(routes, "fetch_channel_info", side_effect=fake_lookup),
            patch.object(routes, "fetch_latest_video") as latest_lookup,
            patch.object(routes, "generate_local_reply") as generate,
            patch.object(routes, "search_web") as generic_search,
        ):
            result = routes.send_message(1, MessageInput(content=question))

        self.assertEqual(captured["target"], "Alexandre Galdino")
        latest_lookup.assert_not_called()
        generate.assert_not_called()
        generic_search.assert_not_called()
        self.assertIn("Alexandre Galdino", result["assistant_message"])
        self.assertIn("Canal pessoal com vídeos sobre jogos e tecnologia.", result["assistant_message"])
        self.assertIn(channel.url, result["assistant_message"])

    def test_ambiguous_channel_search_asks_user_to_choose_without_fabricating(self):
        candidates = [
            {
                "title": "Alexandre Galdino",
                "url": "https://www.youtube.com/@alexandregaldino5508",
                "channel_id": "UC" + "a" * 22,
            },
            {
                "title": "Alexandre Galdino",
                "url": "https://www.youtube.com/@AlexandreGaldino-SiloPrime",
                "channel_id": "UC" + "b" * 22,
            },
        ]
        failure = routes.YouTubeLookupError(
            "Há mais de um canal com esse nome.",
            reason="ambiguous_channel",
            candidates=candidates,
        )
        question = "Consegue pesquisar pra mim o canal Alexandre Galdino no YT?"
        with (
            patch.object(routes, "connect", self.connect_test_db),
            patch.object(routes, "get_config", return_value={"provider": "local"}),
            patch.object(routes, "fetch_channel_info", side_effect=failure),
            patch.object(routes, "generate_local_reply") as generate,
            patch.object(routes, "search_web") as generic_search,
        ):
            result = routes.send_message(1, MessageInput(content=question))

        generate.assert_not_called()
        generic_search.assert_not_called()
        self.assertIn("Qual deles é o correto?", result["assistant_message"])
        self.assertIn(candidates[0]["url"], result["assistant_message"])
        self.assertIn(candidates[1]["url"], result["assistant_message"])

    def test_latest_channel_video_can_be_requested_by_name_without_a_link(self):
        latest = routes.LatestVideo(
            channel_id="UC" + "a" * 22,
            channel_title="Alexandre Galdino",
            channel_handle="/@alexandregaldino5508",
            video_id="abcdefghijk",
            title="Como Importar uma Build Planner no Path of Exile 2",
            url="https://www.youtube.com/watch?v=abcdefghijk",
            published_at="2026-07-14",
        )
        captured = {}

        def fake_lookup(target):
            captured["target"] = target
            return latest

        with (
            patch.object(routes, "connect", self.connect_test_db),
            patch.object(routes, "get_config", return_value={"provider": "local"}),
            patch.object(routes, "fetch_latest_video", side_effect=fake_lookup),
            patch.object(routes, "generate_local_reply") as generate,
            patch.object(routes, "search_web") as generic_search,
        ):
            result = routes.send_message(
                1,
                MessageInput(
                    content="Qual foi o último vídeo do canal Alexandre Galdino?"
                ),
            )
            generate.assert_not_called()
            generic_search.assert_not_called()

        self.assertEqual(captured["target"], "Alexandre Galdino")
        self.assertIn("Como Importar uma Build Planner", result["assistant_message"])
        self.assertIn("https://www.youtube.com/watch?v=abcdefghijk", result["assistant_message"])

    def test_research_pipeline_persists_all_attempts_when_search_fails(self):
        failure_metrics = [
            {"backend": "auto", "result_count": 0, "success": False, "latency_ms": 14},
            {"backend": "google", "result_count": 0, "success": False, "latency_ms": 29},
            {"backend": "bing", "result_count": 0, "success": False, "latency_ms": 33},
        ]
        failure = routes.ResearchError(
            "Nenhum mecanismo conseguiu concluir a pesquisa.",
            backend_metrics=failure_metrics,
            scope="web",
            category="programacao",
            requested_backend="auto",
        )
        with (
            patch.object(routes, "connect", self.connect_test_db),
            patch.object(routes, "get_config", return_value={"provider": "local"}),
            patch.object(routes, "search_web", side_effect=failure),
            patch.object(routes, "generate_local_reply") as generate,
        ):
            routes.send_message(
                1, MessageInput(content="Pesquise documentação Python")
            )
            generate.assert_not_called()

        with self.connect_test_db() as db:
            events = db.execute(
                "SELECT provider,success,latency_ms FROM research_events ORDER BY id"
            ).fetchall()
        self.assertEqual(
            [(row["provider"], row["success"], row["latency_ms"]) for row in events],
            [
                ("ddgs:auto", 0, 14),
                ("ddgs:google", 0, 29),
                ("ddgs:bing", 0, 33),
            ],
        )

    def test_learning_tool_performance_does_not_join_global_feedback_to_each_backend(self):
        with self.connect_test_db() as db:
            assistant_id = db.execute(
                "INSERT INTO messages(conversation_id,role,content) "
                "VALUES(1,'assistant','Resposta avaliada')"
            ).lastrowid
            routes.record_research_event(
                db, 1, 11, assistant_id, "programacao", "ddgs:google", 4, True, 300
            )
            db.execute(
                "INSERT INTO assistant_feedback("
                "conversation_id,assistant_message_id,rating,comment"
                ") VALUES(1,?,-1,'Resposta geral ruim')",
                (assistant_id,),
            )

        with patch.object(routes, "connect", self.connect_test_db):
            metrics = routes.learning_tool_performance(category="programacao")

        self.assertEqual(len(metrics), 1)
        self.assertEqual(metrics[0]["success_rate"], 1.0)
        self.assertNotIn("average_user_rating", metrics[0])
        self.assertNotIn("rated_answers", metrics[0])

    def test_research_search_blocks_personal_identifiers(self):
        with patch.object(
            routes,
            "search_web",
            side_effect=AssertionError("A busca externa não deve ser chamada."),
        ):
            with self.assertRaises(HTTPException) as caught:
                routes.research_search(
                    ResearchInput(query="Pesquise meu CPF 123.456.789-00")
                )
        self.assertEqual(caught.exception.status_code, 422)
        self.assertIn("não enviou", caught.exception.detail)

    def test_research_read_blocks_personal_data_in_url(self):
        with patch.object(
            routes,
            "read_web_page",
            side_effect=AssertionError("A página externa não deve ser lida."),
        ):
            with self.assertRaises(HTTPException) as caught:
                routes.research_read(
                    ResearchReadInput(url="https://example.com/?email=alex@example.com")
                )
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
            "Recupere a mensagem #72 diretamente do banco de dados desta conversa. "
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


if __name__ == "__main__":
    unittest.main()
