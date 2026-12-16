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


class MessagePersistenceTests(unittest.TestCase):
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

    def test_historical_answer_guardrails_remove_unsupported_nickname_anac_credit_and_career_start(self):
        metadata = {
            "status": "ok",
            "provider": "Tavily Search",
            "query": "Pesquise a história do 14-Bis e compare com o Demoiselle.",
            "sources": [{
                "title": "Santos Dumont e a Invenção do Avião — CBPF",
                "url": "https://k5wjimuivujmf4qkjnhqx0.mctic.gov.br/upd_blob/0002/2097.pdf",
                "snippet": "Santos Dumont trabalhou com balões e dirigíveis antes de projetar aviões.",
            }],
        }
        answer = (
            "O 14-Bis, também conhecido como *Le Voleur* (O Ladrão), foi um avião. "
            "O marco de 23 de outubro é o primeiro voo público bem-sucedido, conforme registrado pela ANAC. "
            "Esse voo marcou o início da carreira de Santos Dumont na aviação."
        )

        corrected = routes._apply_historical_answer_guardrails(answer, metadata)

        self.assertNotIn("Le Voleur", corrected)
        self.assertNotIn("O Ladrão", corrected)
        self.assertNotIn("ANAC", corrected)
        self.assertIn(
            "marcou uma etapa decisiva na trajetória aeronáutica de Santos Dumont",
            corrected,
        )
        self.assertIn("apelido não confirmado", metadata["citation_notice"])
        self.assertIn("nenhuma fonte da agência", metadata["citation_notice"])
        self.assertIn("começou antes de 1906", metadata["citation_notice"])

    def test_historical_answer_guardrails_remove_museum_claim_when_no_museum_source_is_present(self):
        metadata = {
            "status": "ok",
            "provider": "Tavily Search",
            "query": "Pesquise o Demoiselle de Santos Dumont.",
            "sources": [{
                "title": "Santos Dumont e a Invenção do Avião",
                "url": "https://www.gov.br/cbpf/pt-br/divulgacao-cientifica/livros/santosdumont.pdf",
                "snippet": "O Demoiselle foi um monoplano desenvolvido por Santos Dumont.",
            }],
        }
        answer = (
            "O Demoiselle era um monoplano. Além disso, era o meio de transporte pessoal "
            "preferido de Santos Dumont, conforme mencionado por fontes museológicas."
        )

        corrected = routes._apply_historical_answer_guardrails(answer, metadata)

        self.assertIn("O Demoiselle era um monoplano.", corrected)
        self.assertNotIn("transporte pessoal", corrected)
        self.assertNotIn("fontes museológicas", corrected)
        self.assertIn("nenhum museu ou página do MUSAL", metadata["citation_notice"])

    def test_historical_answer_guardrails_keep_museum_claim_when_museum_source_is_present(self):
        metadata = {
            "status": "ok",
            "provider": "Tavily Search",
            "query": "Pesquise o Demoiselle de Santos Dumont.",
            "sources": [{
                "title": "Museu Aeroespacial — Demoiselle",
                "url": "https://www2.fab.mil.br/musal/demoiselle",
                "snippet": "O Demoiselle era o meio de transporte pessoal preferido de Santos Dumont.",
            }],
        }
        answer = "O Demoiselle era o meio de transporte pessoal preferido de Santos Dumont, segundo o MUSAL."

        corrected = routes._apply_historical_answer_guardrails(answer, metadata)

        self.assertEqual(corrected, answer)
        self.assertNotIn("citation_notice", metadata)

    def test_historical_answer_guardrails_handle_anac_records_plural_and_unlinked_attributions(self):
        metadata = {
            "status": "ok",
            "provider": "Tavily Search",
            "query": "História do 14-Bis",
            "sources": [{
                "title": "Santos Dumont e a Aviação",
                "url": "https://www.gov.br/cbpf/arquivo.pdf",
                "snippet": "História do 14-Bis.",
            }],
        }
        answer = (
            "O primeiro voo público bem-sucedido ocorreu em outubro, segundo registros da ANAC. "
            "A ANAC descreve o 14-Bis como uma aeronave canard."
        )

        corrected = routes._apply_historical_answer_guardrails(answer, metadata)

        self.assertNotIn("ANAC", corrected)
        self.assertIn("nenhuma fonte da agência", metadata["citation_notice"])

    def test_historical_answer_guardrails_remove_unsupported_project_ranking_and_orphan_citation(self):
        metadata = {
            "status": "ok",
            "provider": "Tavily Search",
            "query": "Compare o 14-Bis e o Demoiselle de Santos Dumont",
            "sources": [{
                "title": "História da aviação",
                "url": "https://www.gov.br/cbpf/arquivo.pdf",
                "snippet": "O Demoiselle era um monoplano. O 14-Bis voou 220 metros em novembro.",
            }],
        }
        answer = (
            "O Demoiselle foi um projeto mais complexo e evoluído, com características distintas. "
            "O voo mais longo evidenciou a eficácia do projeto após ajustes e melhorias.\n\n"
            "[1]\n\nO Demoiselle era um monoplano."
        )

        corrected = routes._apply_historical_answer_guardrails(answer, metadata)

        self.assertNotIn("mais complexo", corrected)
        self.assertNotIn("mais evoluído", corrected)
        self.assertNotIn("evidenciou a eficácia", corrected)
        self.assertNotRegex(corrected, r"(?m)^\s*\[1\]\s*$")
        self.assertIn("O Demoiselle era um monoplano.", corrected)
        self.assertIn("comparação de complexidade/evolução", metadata["citation_notice"])
        self.assertIn("eficácia do projeto", metadata["citation_notice"])
        self.assertIn("marcador numérico isolado", metadata["citation_notice"])

    def test_historical_answer_guardrails_keep_anac_attribution_when_anac_source_is_present(self):
        metadata = {
            "status": "ok",
            "provider": "Tavily Search",
            "query": "História do 14-Bis",
            "sources": [{
                "title": "ANAC — Introdução à Aviação",
                "url": "https://www.gov.br/anac/pt-br/documentos/introducao.pdf",
                "snippet": "Primeiro voo público bem-sucedido de um avião movido a motor a gasolina.",
            }],
        }
        answer = "Foi o primeiro voo público bem-sucedido, conforme registrado pela ANAC."

        corrected = routes._apply_historical_answer_guardrails(answer, metadata)

        self.assertEqual(corrected, answer)
        self.assertNotIn("citation_notice", metadata)

    def test_historical_answer_guardrails_do_not_change_unrelated_queries(self):
        metadata = {
            "status": "ok",
            "provider": "Tavily Search",
            "query": "Le Voleur: história de um romance",
            "sources": [],
        }
        answer = "Le Voleur também é o título de uma obra."

        self.assertEqual(
            routes._apply_historical_answer_guardrails(answer, metadata),
            answer,
        )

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
                FeedbackInput(rating=-1, category="wrong_youtube_channel"),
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

        def fake_local_reply(history, memory_context=None):
            captured["memory_context"] = memory_context or ""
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


    def test_historical_answer_guardrails_correct_canard_aileron_confusion(self):
        metadata = {
            "status": "ok",
            "provider": "Tavily Search",
            "query": "Pesquise a história do 14-Bis e compare com o Demoiselle.",
            "sources": [{
                "title": "14-bis — INCAER",
                "url": "https://www2.fab.mil.br/incaer/ideias-22.pdf",
                "snippet": (
                    "O canard é o leme horizontal na parte dianteira. Após o voo de "
                    "23 de outubro foi introduzido um aileron para controlar a inclinação lateral."
                ),
            }],
        }
        answer = (
            "O 14-Bis tinha configuração canard, ou seja, a superfície de controle "
            "(ailerons) estava localizada na parte dianteira da asa."
        )

        corrected = routes._apply_historical_answer_guardrails(answer, metadata)

        self.assertIn("plano horizontal de controle à frente", corrected)
        self.assertIn("os ailerons eram superfícies distintas", corrected)
        self.assertIn("inclinação lateral", corrected)
        self.assertNotIn("superfície de controle (ailerons)", corrected)
        self.assertIn(
            "confusão entre o plano canard dianteiro e os ailerons",
            metadata["citation_notice"],
        )

    def test_historical_answer_guardrails_remove_improvement_inference_from_longer_flight(self):
        metadata = {
            "status": "ok",
            "provider": "Tavily Search",
            "query": "Pesquise a história do 14-Bis e compare com o Demoiselle.",
            "sources": [{
                "title": "Santos Dumont e a Invenção do Avião — CBPF",
                "url": "https://www.gov.br/cbpf/pt-br/divulgacao-cientifica/livros/santosdumont.pdf",
                "snippet": "Em 12 de novembro, o 14-Bis percorreu 220 metros em 21 segundos.",
            }],
        }
        answer = (
            "O voo de 12 de novembro foi mais longo, percorrendo 220 metros em 21 segundos, "
            "o que indicou melhorias no projeto."
        )

        corrected = routes._apply_historical_answer_guardrails(answer, metadata)

        self.assertEqual(
            corrected,
            "O voo de 12 de novembro foi mais longo, percorrendo 220 metros em 21 segundos.",
        )
        self.assertIn(
            "conclusão de melhoria/causalidade",
            metadata["citation_notice"],
        )


    def test_historical_guardrail_corrects_demoiselle_creator_with_source_citation(self):
        metadata = {
            "status": "ok",
            "provider": "Tavily Search",
            "query": "Compare o 14-Bis e o Demoiselle.",
            "model_source_ids": ["S02"],
            "sources": [{
                "citation_id": "S02",
                "citation_number": 2,
                "title": "Demoiselle — Santos-Dumont",
                "url": "https://example.org/demoiselle",
                "snippet": "O Demoiselle foi projetado por Alberto Santos-Dumont em 1907.",
                "shown_to_model": True,
            }],
        }
        answer = (
            "### **Demoiselle (Antoine de Saint-Exupéry):**\n"
            "O monoplano tinha características próprias."
        )

        corrected = routes._apply_historical_answer_guardrails(answer, metadata)
        corrected = routes._normalize_research_citations(corrected, metadata)

        self.assertIn("Demoiselle (Santos-Dumont [2])", corrected)
        self.assertNotIn("Saint-Exupéry", corrected)
        self.assertIn("Santos-Dumont", corrected)

    def test_historical_guardrail_removes_wrong_demoiselle_creator_without_evidence(self):
        metadata = {
            "status": "ok",
            "provider": "Tavily Search",
            "query": "Compare o 14-Bis e o Demoiselle.",
            "model_source_ids": [],
            "sources": [],
        }
        answer = "### **Demoiselle (Antoine de Saint-Exupéry):**\nUm monoplano."
        corrected = routes._apply_historical_answer_guardrails(answer, metadata)

        self.assertIn("Demoiselle", corrected)
        self.assertNotIn("Saint-Exupéry", corrected)
        self.assertIn("atribuição foi omitida", metadata["citation_notice"])

    def test_historical_guardrail_keeps_demoiselle_controls_out_of_14bis_section(self):
        metadata = {
            "status": "ok",
            "provider": "Tavily Search",
            "query": "Compare o 14-Bis e o Demoiselle.",
            "sources": [],
        }
        answer = (
            "### 14-Bis\n"
            "- O 14-Bis usava aileron octogonal.\n"
            "- Cauda em junta universal controlava profundor e leme.\n"
            "- A torção das asas controlava o rolamento.\n"
            "### Demoiselle\n"
            "- A junta universal na cauda controlava profundor e leme.\n"
            "- A torção das asas controlava o rolamento."
        )

        corrected = routes._apply_historical_answer_guardrails(answer, metadata)

        bis_section, demo_section = corrected.split("### Demoiselle", 1)
        self.assertIn("aileron octogonal", bis_section)
        self.assertNotIn("junta universal", bis_section)
        self.assertNotIn("torção das asas", bis_section)
        self.assertIn("junta universal", demo_section)
        self.assertIn("torção das asas", demo_section)
        self.assertIn("misturar as duas aeronaves", metadata["citation_notice"])


    def test_historical_guardrail_explains_60_and_220_m_as_separate_november_trials(self):
        metadata = {
            "status": "ok",
            "provider": "Tavily Search",
            "query": "Compare o 14-Bis e o Demoiselle.",
            "model_source_ids": ["S02"],
            "sources": [{
                "citation_id": "S02",
                "citation_number": 2,
                "title": "INCAER — cronologia dos voos",
                "url": "https://www2.fab.mil.br/incaer/ideias-22.pdf",
                "snippet": (
                    "Em 12 de novembro houve vários ensaios. Um voo percorreu 60 metros; "
                    "no último ensaio o 14-Bis percorreu 220 metros em 21 segundos."
                ),
                "shown_to_model": True,
            }],
        }
        answer = (
            "Há discrepâncias nas distâncias do voo de novembro: uma fonte diz 60 metros, "
            "enquanto outra afirma 220 metros."
        )

        corrected = routes._apply_historical_answer_guardrails(answer, metadata)
        corrected = routes._normalize_research_citations(corrected, metadata)

        self.assertIn("ensaios diferentes", corrected)
        self.assertIn("último voo", corrected)
        self.assertIn("[2]", corrected)
        self.assertNotIn("discrepâncias", corrected)

    def test_historical_guardrail_removes_unverified_november_distance_conflict(self):
        metadata = {
            "status": "ok",
            "provider": "Tavily Search",
            "query": "História do 14-Bis em 12 de novembro.",
            "model_source_ids": ["S01", "S02"],
            "sources": [
                {
                    "citation_id": "S01",
                    "citation_number": 1,
                    "title": "Fonte A",
                    "url": "https://example.org/a",
                    "snippet": "O voo percorreu 60 metros.",
                },
                {
                    "citation_id": "S02",
                    "citation_number": 2,
                    "title": "Fonte B",
                    "url": "https://example.net/b",
                    "snippet": "O voo final percorreu 220 metros.",
                },
            ],
        }
        answer = (
            "As fontes apresentam divergência sobre o voo de novembro: "
            "uma registra 60 metros e outra 220 metros."
        )

        corrected = routes._apply_historical_answer_guardrails(answer, metadata)

        self.assertNotIn("divergência", corrected)
        self.assertIn("sequência dos ensaios", metadata["citation_notice"])

    def test_historical_guardrail_removes_unsupported_absolute_first_flight_claim(self):
        metadata = {
            "status": "ok",
            "provider": "Tavily Search",
            "query": "História do 14-Bis.",
            "sources": [{
                "title": "História aeronáutica",
                "url": "https://example.org/aviacao",
                "snippet": "O 14-Bis voou em 23 de outubro de 1906.",
            }],
        }
        answer = (
            "O voo de 23 de outubro não é considerado o primeiro voo absoluto, "
            "porque a fonte menciona voos distintos."
        )

        corrected = routes._apply_historical_answer_guardrails(answer, metadata)

        self.assertNotIn("primeiro voo absoluto", corrected)
        self.assertIn("primeiro voo absoluto foi removida", metadata["citation_notice"])


    def test_historical_guardrails_ignore_sources_not_sent_to_the_model(self):
        metadata = {
            "status": "ok",
            "provider": "Tavily Search",
            "query": "Compare o 14-Bis e o Demoiselle.",
            "model_source_ids": ["S01"],
            "sources": [
                {
                    "citation_id": "S01",
                    "citation_number": 1,
                    "title": "14-Bis",
                    "url": "https://example.org/14-bis",
                    "snippet": "O 14-Bis era um biplano canard.",
                    "shown_to_model": True,
                },
                {
                    "citation_id": "S02",
                    "citation_number": 2,
                    "title": "Demoiselle — Santos-Dumont — MUSAL",
                    "url": "https://musal.example.org/demoiselle",
                    "snippet": (
                        "O Demoiselle foi projetado por Alberto Santos-Dumont. "
                        "Era seu meio de transporte pessoal preferido."
                    ),
                    "shown_to_model": False,
                },
            ],
        }
        answer = (
            "### **Demoiselle (Antoine de Saint-Exupéry):**\n"
            "O Demoiselle era o transporte pessoal preferido de Santos-Dumont, "
            "segundo o MUSAL."
        )

        corrected = routes._apply_historical_answer_guardrails(answer, metadata)

        self.assertNotIn("Saint-Exupéry", corrected)
        self.assertNotIn("MUSAL", corrected)
        self.assertNotIn("Santos-Dumont", corrected)
        self.assertIn("atribuição foi omitida", metadata["citation_notice"])
        self.assertIn("nenhum museu", metadata["citation_notice"])


    def test_historical_guardrail_replaces_aircraft_section_without_source_coverage(self):
        metadata = {
            "status": "ok",
            "provider": "Tavily Search",
            "query": "Compare o 14-Bis e o Demoiselle.",
            "model_source_ids": ["S01"],
            "sources": [{
                "citation_id": "S01",
                "citation_number": 1,
                "title": "14-Bis — ANAC",
                "url": "https://www.gov.br/anac/14-bis",
                "snippet": "O 14-Bis era um biplano canard.",
                "shown_to_model": True,
            }],
            "source_selection": {
                "subject_coverage": {
                    "14-Bis": True,
                    "Demoiselle": False,
                }
            },
        }
        answer = (
            "### **14-Bis (Santos-Dumont):**\n"
            "O 14-Bis era um biplano canard.\n"
            "### **Demoiselle (Antoine de Saint-Exupéry):**\n"
            "O Demoiselle era um monoplano com junta universal na cauda e torção das asas.\n"
            "### **Conclusão:**\n"
            "O 14-Bis e o Demoiselle diferem nos mecanismos de controle."
        )

        corrected = routes._apply_historical_answer_guardrails(answer, metadata)

        self.assertIn("O 14-Bis era um biplano canard", corrected)
        self.assertIn("### Demoiselle", corrected)
        self.assertIn("As fontes selecionadas não contêm evidências suficientes", corrected)
        self.assertNotIn("Antoine de Saint-Exupéry", corrected)
        self.assertNotIn("junta universal", corrected)
        self.assertNotIn("torção das asas", corrected)
        self.assertNotIn("diferem nos mecanismos de controle", corrected)
        self.assertIn("Afirmações sobre Demoiselle foram omitidas", metadata["citation_notice"])


if __name__ == "__main__":
    unittest.main()
