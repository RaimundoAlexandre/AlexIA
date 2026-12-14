import sqlite3
import unittest
from unittest.mock import patch

from backend.memory.conversation_memory import (
    build_memory_context,
    ensure_memory_schema,
    extract_user_memory_candidates,
    extract_general_user_statements,
    extract_assistant_suggestions,
    extract_user_suggestion_decisions,
    persist_memory_from_history,
    sync_conversation_memory,
)


class ConversationMemoryTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.executescript("""
            CREATE TABLE conversations (
                id INTEGER PRIMARY KEY,
                title TEXT NOT NULL,
                updated_at TEXT
            );
            CREATE TABLE messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id INTEGER NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
            );
            INSERT INTO conversations(id, title) VALUES(1, 'Projeto');
        """)
        ensure_memory_schema(self.db)

    def tearDown(self):
        self.db.close()

    def test_extracts_explicit_project_decisions_and_login_restriction(self):
        message = (
            "Estou planejando desenvolver um aplicativo de controle de gastos pessoais.\n"
            "Quero que seja uma aplicação web, Python no back-end e SQLite como banco de dados.\n"
            "Sem sistema de login nesta primeira versão."
        )
        facts = {item.memory_key: item for item in extract_user_memory_candidates(message)}

        self.assertEqual(facts["project.platform"].status, "confirmed")
        self.assertEqual(facts["technology.backend"].status, "confirmed")
        self.assertEqual(facts["technology.database"].status, "confirmed")
        self.assertEqual(facts["constraint.login"].status, "confirmed")
        self.assertIn("não haverá sistema de login", facts["constraint.login"].content)

    def test_unapproved_frontend_and_framework_remain_pending(self):
        message = (
            "Eu não escolhi HTML, CSS ou JavaScript para o front-end. "
            "Também não escolhi entre Flask e FastAPI."
        )
        facts = {item.memory_key: item for item in extract_user_memory_candidates(message)}

        self.assertEqual(facts["technology.frontend"].status, "pending")
        self.assertEqual(facts["technology.backend_framework"].status, "pending")
        self.assertNotIn("confirmado", facts["technology.frontend"].content.lower())

    def test_future_humor_personality_proposal_is_deferred(self):
        message = (
            "Interpretação de humor e personalidade é uma proposta interessante, "
            "mas quero decidir isso em outro momento; não acho necessário agora."
        )
        facts = {item.memory_key: item for item in extract_user_memory_candidates(message)}
        self.assertEqual(facts["future.mood_personality"].status, "deferred")

    def test_assistant_suggestions_are_tracked_with_assistant_origin(self):
        assistant_text = "Recomendo Flask e HTML."
        user_text = "Ainda não escolhi Flask nem FastAPI."
        assistant_id = self.db.execute(
            "INSERT INTO messages(conversation_id, role, content) VALUES(1, 'assistant', ?)",
            (assistant_text,),
        ).lastrowid
        user_id = self.db.execute(
            "INSERT INTO messages(conversation_id, role, content) VALUES(1, 'user', ?)",
            (user_text,),
        ).lastrowid
        history = [
            {"id": assistant_id, "role": "assistant", "content": assistant_text},
            {"id": user_id, "role": "user", "content": user_text},
        ]
        context = build_memory_context(self.db, 1, history, "Vamos comparar as opções.")
        self.assertIn("ORIGEM=ALEXIA", context)
        self.assertIn("AlexIA apresentou Flask", context)
        self.assertIn("ORIGEM=USUÁRIO", context)
        self.assertNotIn("Framework Python confirmado", context)

        suggestions = extract_assistant_suggestions(
            "## Sugestões pendentes\n- Exportação de dados CSV/Excel."
        )
        export_suggestion = next(
            item for item in suggestions
            if item.memory_key == "assistant_suggestion.export"
        )
        self.assertEqual(export_suggestion.origin, "assistant")
        self.assertEqual(export_suggestion.status, "pending")

    def test_backfills_old_user_history_and_persists_message_source(self):
        original = (
            "Quero uma aplicação web com Python no back-end e SQLite. "
            "Sem login nesta primeira versão."
        )
        cursor = self.db.execute(
            "INSERT INTO messages(conversation_id, role, content) VALUES(1, 'user', ?)",
            (original,),
        )
        source_id = cursor.lastrowid
        history = [{"id": source_id, "role": "user", "content": original}]

        context = build_memory_context(self.db, 1, history, "Vamos continuar.")
        self.assertIn("Back-end: Python", context)
        self.assertIn("Banco de dados: SQLite", context)
        self.assertIn("não haverá sistema de login", context)

        persist_memory_from_history(self.db, 1, history, source_id, original)
        row = self.db.execute(
            "SELECT origin, status, source_message_id FROM conversation_memory "
            "WHERE conversation_id=1 AND memory_key='constraint.login'"
        ).fetchone()
        self.assertEqual(row["origin"], "user")
        self.assertEqual(row["status"], "confirmed")
        self.assertEqual(row["source_message_id"], source_id)

    def test_memory_is_scoped_to_its_conversation(self):
        self.db.execute("INSERT INTO conversations(id, title) VALUES(2, 'Outra conversa')")
        message = "Quero uma aplicação web com Python no back-end."
        candidates = extract_user_memory_candidates(message)
        from backend.memory.conversation_memory import _upsert_candidate
        for candidate in candidates:
            _upsert_candidate(self.db, 1, None, candidate)

        context = build_memory_context(self.db, 2, [], "Olá.")
        self.assertEqual(context, "")

    def test_explicit_framework_choice_replaces_pending_state(self):
        pending = extract_user_memory_candidates(
            "Ainda não escolhi entre Flask e FastAPI."
        )
        selected = extract_user_memory_candidates(
            "Não escolhi Flask; decidi usar FastAPI."
        )
        pending_framework = next(
            item for item in pending if item.memory_key == "technology.backend_framework"
        )
        selected_framework = next(
            item for item in selected if item.memory_key == "technology.backend_framework"
        )

        self.assertEqual(pending_framework.status, "pending")
        self.assertEqual(selected_framework.status, "confirmed")
        self.assertIn("FastAPI", selected_framework.content)

    def test_explicit_login_change_replaces_previous_restriction(self):
        original = extract_user_memory_candidates(
            "Sem sistema de login nesta primeira versão."
        )
        updated = extract_user_memory_candidates(
            "Mudei de ideia: decidi incluir login na primeira versão."
        )
        original_login = next(
            item for item in original if item.memory_key == "constraint.login"
        )
        updated_login = next(
            item for item in updated if item.memory_key == "constraint.login"
        )

        self.assertIn("não haverá", original_login.content)
        self.assertIn("previsto", updated_login.content)


    def test_memory_events_preserve_each_source_and_status_transition(self):
        assistant_text = "## Sugestões\n- Recomendo Flask para o back-end."
        pending_text = "Ainda não escolhi entre Flask e FastAPI."
        confirmed_text = "Decidi usar FastAPI."
        assistant_id = self.db.execute(
            "INSERT INTO messages(conversation_id, role, content) VALUES(1, 'assistant', ?)",
            (assistant_text,),
        ).lastrowid
        pending_id = self.db.execute(
            "INSERT INTO messages(conversation_id, role, content) VALUES(1, 'user', ?)",
            (pending_text,),
        ).lastrowid
        confirmed_id = self.db.execute(
            "INSERT INTO messages(conversation_id, role, content) VALUES(1, 'user', ?)",
            (confirmed_text,),
        ).lastrowid
        history = [
            {"id": assistant_id, "role": "assistant", "content": assistant_text},
            {"id": pending_id, "role": "user", "content": pending_text},
        ]

        persist_memory_from_history(
            self.db, 1, history, confirmed_id, confirmed_text
        )

        assistant_events = self.db.execute(
            "SELECT origin, status, source_message_id, evidence_type "
            "FROM conversation_memory_events WHERE memory_key='assistant_suggestion.framework' "
            "ORDER BY id"
        ).fetchall()
        user_events = self.db.execute(
            "SELECT origin, status, source_message_id, evidence_type "
            "FROM conversation_memory_events WHERE memory_key='technology.backend_framework' "
            "ORDER BY id"
        ).fetchall()
        self.assertEqual(
            [
                (row["origin"], row["status"], row["source_message_id"], row["evidence_type"])
                for row in assistant_events
            ],
            [
                ("assistant", "pending", assistant_id, "assistant_suggestion_rule"),
                ("assistant", "confirmed", confirmed_id, "user_decision_rule"),
            ],
        )
        self.assertEqual(
            [(row["origin"], row["status"], row["source_message_id"]) for row in user_events],
            [("user", "pending", pending_id), ("user", "confirmed", confirmed_id)],
        )
        self.assertTrue(all(row["evidence_type"] for row in assistant_events + user_events))

        current = self.db.execute(
            "SELECT status, source_message_id FROM conversation_memory "
            "WHERE memory_key='technology.backend_framework'"
        ).fetchone()
        self.assertEqual(current["status"], "confirmed")
        self.assertEqual(current["source_message_id"], confirmed_id)

    def test_user_can_approve_reject_or_defer_a_known_assistant_suggestion(self):
        suggestions = extract_assistant_suggestions(
            "## Sugestões pendentes\n- Exportação de dados CSV/Excel."
        )
        available = {item.memory_key: item for item in suggestions}

        approved = extract_user_suggestion_decisions(
            "Aprovo a exportação CSV.", available
        )
        rejected = extract_user_suggestion_decisions(
            "Não quero exportação CSV.", available
        )
        deferred = extract_user_suggestion_decisions(
            "Vamos deixar a exportação CSV para depois.", available
        )

        self.assertEqual(approved[0].status, "confirmed")
        self.assertEqual(rejected[0].status, "rejected")
        self.assertEqual(deferred[0].status, "deferred")
        self.assertTrue(all(item.origin == "assistant" for item in approved + rejected + deferred))

    def test_user_approval_is_audited_against_the_user_message(self):
        assistant_text = "## Sugestões pendentes\n- Exportação de dados CSV/Excel."
        approval_text = "Aprovo a exportação CSV."
        assistant_id = self.db.execute(
            "INSERT INTO messages(conversation_id, role, content) VALUES(1, 'assistant', ?)",
            (assistant_text,),
        ).lastrowid
        approval_id = self.db.execute(
            "INSERT INTO messages(conversation_id, role, content) VALUES(1, 'user', ?)",
            (approval_text,),
        ).lastrowid
        history = [{"id": assistant_id, "role": "assistant", "content": assistant_text}]

        persist_memory_from_history(
            self.db, 1, history, approval_id, approval_text
        )

        current = self.db.execute(
            "SELECT origin, status, source_message_id FROM conversation_memory "
            "WHERE memory_key='assistant_suggestion.export'"
        ).fetchone()
        self.assertEqual(current["origin"], "assistant")
        self.assertEqual(current["status"], "confirmed")
        self.assertEqual(current["source_message_id"], approval_id)

        event = self.db.execute(
            "SELECT evidence_type, source_message_id FROM conversation_memory_events "
            "WHERE memory_key='assistant_suggestion.export' AND status='confirmed'"
        ).fetchone()
        self.assertEqual(event["evidence_type"], "user_decision_rule")
        self.assertEqual(event["source_message_id"], approval_id)

        context = build_memory_context(
            self.db,
            1,
            history + [{"id": approval_id, "role": "user", "content": approval_text}],
            "Vamos continuar.",
        )
        self.assertIn("ORIGEM=ALEXIA | CONFIRMED", context)
        self.assertIn("ATOR=USUÁRIO", context)
        self.assertIn("Aprovo a exportação CSV", context)

    def test_memory_context_includes_original_message_evidence(self):
        source_text = "Quero uma aplicação web com Python no back-end e SQLite."
        source_id = self.db.execute(
            "INSERT INTO messages(conversation_id, role, content) VALUES(1, 'user', ?)",
            (source_text,),
        ).lastrowid
        context = build_memory_context(
            self.db,
            1,
            [{"id": source_id, "role": "user", "content": source_text}],
            "Vamos continuar.",
        )
        self.assertIn(f"mensagem #{source_id}", context)
        self.assertIn("EVIDÊNCIA=", context)
        self.assertIn("ATOR=USUÁRIO", context)
        self.assertIn("Quero uma aplicação web", context)

    def test_assistant_factual_mentions_are_not_recorded_as_suggestions(self):
        suggestions = extract_assistant_suggestions(
            "Flask é um framework web Python. HTML é uma linguagem de marcação."
        )
        self.assertEqual(suggestions, [])

    def test_memory_context_prioritizes_evidence_relevant_to_current_question(self):
        assistant_text = (
            "## Sugestões pendentes\n"
            "- Categorias para classificar gastos.\n"
            "- Exportação de dados CSV/Excel.\n"
            "- Alertas de gastos."
        )
        assistant_id = self.db.execute(
            "INSERT INTO messages(conversation_id, role, content) VALUES(1, 'assistant', ?)",
            (assistant_text,),
        ).lastrowid
        history = [{"id": assistant_id, "role": "assistant", "content": assistant_text}]
        context = build_memory_context(
            self.db,
            1,
            history,
            "Verifique a proposta de exportação CSV.",
        )
        context_lines = context.splitlines()
        export_record = next(
            index for index, line in enumerate(context_lines)
            if line.endswith("AlexIA mencionou exportação de dados, por exemplo CSV/Excel.")
        )
        categories_record = next(
            index for index, line in enumerate(context_lines)
            if line.endswith("AlexIA sugeriu classificar gastos por categorias.")
        )
        self.assertLess(export_record, categories_record)

    def test_context_labels_assistant_ideas_as_unapproved_suggestions(self):
        assistant_text = "## Propostas futuras\n- Alertas de gastos e metas financeiras."
        assistant_id = self.db.execute(
            "INSERT INTO messages(conversation_id, role, content) VALUES(1, 'assistant', ?)",
            (assistant_text,),
        ).lastrowid
        history = [{"id": assistant_id, "role": "assistant", "content": assistant_text}]
        context = build_memory_context(self.db, 1, history, "Vamos continuar.")
        self.assertIn("ORIGEM=ALEXIA", context)
        self.assertIn("PENDING", context)
        self.assertIn("alertas de gastos", context.lower())
        self.assertNotIn("ORIGEM=USUÁRIO | CONFIRMED", context)

    def test_memory_progress_processes_only_messages_after_last_checkpoint(self):
        first_text = "Quero uma aplicação web com Python no back-end e SQLite."
        first_id = self.db.execute(
            "INSERT INTO messages(conversation_id, role, content) VALUES(1, 'user', ?)",
            (first_text,),
        ).lastrowid

        self.assertEqual(sync_conversation_memory(self.db, 1), first_id)
        first_record = self.db.execute(
            "SELECT content, source_message_id FROM conversation_memory "
            "WHERE conversation_id=1 AND memory_key='technology.backend'"
        ).fetchone()
        self.assertEqual(first_record["source_message_id"], first_id)

        with patch(
            "backend.memory.conversation_memory.extract_user_memory_candidates",
            wraps=extract_user_memory_candidates,
        ) as extraction:
            self.assertEqual(sync_conversation_memory(self.db, 1), first_id)
            extraction.assert_not_called()

        second_text = "Sem sistema de login nesta primeira versão."
        second_id = self.db.execute(
            "INSERT INTO messages(conversation_id, role, content) VALUES(1, 'user', ?)",
            (second_text,),
        ).lastrowid
        with patch(
            "backend.memory.conversation_memory.extract_user_memory_candidates",
            wraps=extract_user_memory_candidates,
        ) as extraction:
            self.assertEqual(sync_conversation_memory(self.db, 1), second_id)
            self.assertEqual(extraction.call_count, 1)

        progress = self.db.execute(
            "SELECT last_processed_message_id FROM conversation_memory_progress "
            "WHERE conversation_id=1"
        ).fetchone()
        self.assertEqual(progress["last_processed_message_id"], second_id)
        login_record = self.db.execute(
            "SELECT status, source_message_id FROM conversation_memory "
            "WHERE conversation_id=1 AND memory_key='constraint.login'"
        ).fetchone()
        self.assertEqual(login_record["status"], "confirmed")
        self.assertEqual(login_record["source_message_id"], second_id)



    def test_incremental_sync_keeps_assistant_suggestions_for_later_user_decisions(self):
        assistant_text = "## Sugestões pendentes\n- Exportação de dados CSV/Excel."
        assistant_id = self.db.execute(
            "INSERT INTO messages(conversation_id, role, content) VALUES(1, 'assistant', ?)",
            (assistant_text,),
        ).lastrowid

        self.assertEqual(sync_conversation_memory(self.db, 1), assistant_id)
        pending = self.db.execute(
            "SELECT status, origin, source_message_id FROM conversation_memory "
            "WHERE conversation_id=1 AND memory_key='assistant_suggestion.export'"
        ).fetchone()
        self.assertEqual(pending["status"], "pending")
        self.assertEqual(pending["origin"], "assistant")
        self.assertEqual(pending["source_message_id"], assistant_id)

        approval_text = "Aprovo a exportação CSV."
        approval_id = self.db.execute(
            "INSERT INTO messages(conversation_id, role, content) VALUES(1, 'user', ?)",
            (approval_text,),
        ).lastrowid
        self.assertEqual(sync_conversation_memory(self.db, 1), approval_id)

        confirmed = self.db.execute(
            "SELECT status, origin, source_message_id FROM conversation_memory "
            "WHERE conversation_id=1 AND memory_key='assistant_suggestion.export'"
        ).fetchone()
        self.assertEqual(confirmed["status"], "confirmed")
        self.assertEqual(confirmed["origin"], "assistant")
        self.assertEqual(confirmed["source_message_id"], approval_id)

        events = self.db.execute(
            "SELECT status, origin, source_message_id FROM conversation_memory_events "
            "WHERE conversation_id=1 AND memory_key='assistant_suggestion.export' "
            "ORDER BY id"
        ).fetchall()
        self.assertEqual(
            [(row["status"], row["origin"], row["source_message_id"]) for row in events],
            [
                ("pending", "assistant", assistant_id),
                ("confirmed", "assistant", approval_id),
            ],
        )


    def test_general_memory_extracts_explicit_preferences_across_topics(self):
        message = "Prefiro respostas diretas, mas com explicações detalhadas quando o assunto é programação."
        candidates = extract_general_user_statements(message)

        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0].category, "user_preference")
        self.assertEqual(candidates[0].origin, "user")
        self.assertEqual(candidates[0].status, "confirmed")
        self.assertIn(message, candidates[0].content)

    def test_general_memory_extracts_decisions_and_constraints(self):
        message = (
            "Decidi usar Python para os scripts de automação. "
            "O sistema não pode enviar dados privados sem autorização."
        )
        candidates = extract_general_user_statements(message)
        by_category = {item.category: item for item in candidates}

        self.assertIn("user_decision", by_category)
        self.assertIn("user_constraint", by_category)
        self.assertIn("Python", by_category["user_decision"].content)
        self.assertIn("dados privados", by_category["user_constraint"].content)

    def test_general_memory_ignores_questions_and_uncertain_statements(self):
        messages = [
            "Você prefere usar Python ou JavaScript?",
            "Ainda não decidi se prefiro respostas curtas.",
            "Talvez eu escolha outro banco de dados.",
            "Não sei se gosto desse formato.",
        ]
        for message in messages:
            with self.subTest(message=message):
                self.assertEqual(extract_general_user_statements(message), [])

    def test_general_memory_is_persisted_with_original_user_evidence(self):
        statement = "Prefiro manter os dados privados no computador local."
        message_id = self.db.execute(
            "INSERT INTO messages(conversation_id, role, content) VALUES(1, 'user', ?)",
            (statement,),
        ).lastrowid

        sync_conversation_memory(self.db, 1)
        row = self.db.execute(
            "SELECT category, content, origin, status, source_message_id "
            "FROM conversation_memory WHERE conversation_id=1 "
            "AND category='user_preference'"
        ).fetchone()

        self.assertIsNotNone(row)
        self.assertEqual(row["origin"], "user")
        self.assertEqual(row["status"], "confirmed")
        self.assertEqual(row["source_message_id"], message_id)
        self.assertIn(statement, row["content"])

    def test_latest_explicit_preference_is_prioritized_when_statements_conflict(self):
        older_text = "Prefiro respostas detalhadas."
        newer_text = "Prefiro respostas curtas."
        older_id = self.db.execute(
            "INSERT INTO messages(conversation_id, role, content) VALUES(1, 'user', ?)",
            (older_text,),
        ).lastrowid
        newer_id = self.db.execute(
            "INSERT INTO messages(conversation_id, role, content) VALUES(1, 'user', ?)",
            (newer_text,),
        ).lastrowid

        sync_conversation_memory(self.db, 1)
        context = build_memory_context(
            self.db,
            1,
            [
                {"id": older_id, "role": "user", "content": older_text},
                {"id": newer_id, "role": "user", "content": newer_text},
            ],
            "Como devo responder?",
        )

        short_position = context.index("Preferência declarada: Prefiro respostas curtas.")
        detailed_position = context.index("Preferência declarada: Prefiro respostas detalhadas.")
        self.assertLess(short_position, detailed_position)


    def test_compact_evidence_keeps_all_facts_from_one_long_message(self):
        original = (
            "Estou planejando desenvolver um aplicativo de controle de gastos pessoais.\n"
            "Quero que seja uma aplicação web, Python no back-end e SQLite como banco de dados.\n"
            "Sem sistema de login nesta primeira versão."
        )
        message_id = self.db.execute(
            "INSERT INTO messages(conversation_id, role, content) VALUES(1, 'user', ?)",
            (original,),
        ).lastrowid

        context = build_memory_context(self.db, 1, [], "Vamos continuar.")
        self.assertIn("Banco de dados: SQLite", context)
        self.assertIn("Back-end: Python", context)
        self.assertIn("não haverá sistema de login", context)
        self.assertIn(f"mensagem #{message_id}", context)
        self.assertEqual(context.count("Estou planejando desenvolver um aplicativo"), 1)

    def test_current_user_preference_overrides_an_older_conflicting_preference(self):
        old_text = "Prefiro respostas detalhadas."
        old_id = self.db.execute(
            "INSERT INTO messages(conversation_id, role, content) VALUES(1, 'user', ?)",
            (old_text,),
        ).lastrowid
        sync_conversation_memory(self.db, 1)

        current_text = "Prefiro respostas curtas."
        context = build_memory_context(
            self.db,
            1,
            [{"id": old_id, "role": "user", "content": old_text}],
            current_text,
        )

        self.assertLess(
            context.index("Preferência declarada: Prefiro respostas curtas."),
            context.index("Preferência declarada: Prefiro respostas detalhadas."),
        )




if __name__ == "__main__":
    unittest.main()
