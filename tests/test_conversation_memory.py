import sqlite3
import unittest

from backend.memory.conversation_memory import (
    build_memory_context,
    ensure_memory_schema,
    extract_user_memory_candidates,
    extract_assistant_suggestions,
    extract_user_suggestion_decisions,
    persist_memory_from_history,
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

    def test_explicit_project_name_preserves_case_and_updates_only_name(self):
        initial = "Para este teste fictício, meu projeto se chama Farol. Escolhi SQLite como banco de dados."
        correction = "Corrigindo uma informação: o nome do projeto fictício agora é Prisma, não Farol."
        facts = {item.memory_key: item.content for item in extract_user_memory_candidates(initial)}
        self.assertEqual(facts["project.name"], "Nome do projeto: Farol.")
        self.assertEqual(facts["technology.database"], "Banco de dados: SQLite.")
        corrected = {item.memory_key: item.content for item in extract_user_memory_candidates(correction)}
        self.assertEqual(corrected, {"project.name": "Nome do projeto: Prisma."})
        for question in ("Meu projeto se chama Farol?", "Meu projeto se chama talvez Farol.",
                         "Meu projeto se chama Farol ou Prisma."):
            self.assertNotIn("project.name", [item.memory_key for item in extract_user_memory_candidates(question)])

    def test_mentions_questions_and_hypotheses_do_not_confirm_project_technology(self):
        for question in (
            "Qual a diferença entre COUNT(*) e COUNT(email) no SQLite?",
            "O que é SQLite",
            "Quero estudar SQLite.",
            "Meu projeto contém um artigo sobre SQLite.",
            "Não quero usar SQLite.",
            "Quero usar SQLite ou PostgreSQL.",
            "Se eu escolhi SQLite, o que acontece",
            "Python é usado no servidor?",
            "Quero saber o que é uma aplicação web.",
        ):
            with self.subTest(question=question):
                facts = {item.memory_key: item for item in extract_user_memory_candidates(question)}
                self.assertNotIn("technology.database", facts)
                self.assertNotIn("technology.backend", facts)
                self.assertNotIn("project.platform", facts)
        chosen = {item.memory_key: item for item in extract_user_memory_candidates(
            "Decidi usar SQLite. Escolhi JavaScript para o front-end.")}
        self.assertEqual(chosen["technology.database"].status, "confirmed")
        self.assertIn("JavaScript", chosen["technology.frontend"].content)
        self.assertNotIn("HTML", chosen["technology.frontend"].content)
        self.assertNotIn("CSS", chosen["technology.frontend"].content)
        fictional = {item.memory_key: item for item in extract_user_memory_candidates(
            "Para este teste fictício, meu projeto se chama Aurora e utiliza SQLite.")}
        self.assertEqual(fictional["technology.database"].status, "confirmed")
        self.assertEqual(fictional["project.name"].content, "Nome do projeto: Aurora.")

    def test_login_mentions_are_not_project_decisions(self):
        for statement in (
            "Quero estudar como implementar login.",
            "Quero comparar uma aplicação com login.",
            "Não quero decidir sobre login ainda.",
            "Quero usar SQLite, mas login ainda é uma hipótese.",
            "Quero incluir login futuramente.",
            "Quero uma aplicação com login ou sem login.",
            "Sem login na segunda versão.",
            "Quero saber como usar uma aplicação sem login.",
        ):
            with self.subTest(statement=statement):
                facts = {item.memory_key: item for item in extract_user_memory_candidates(statement)}
                self.assertNotIn("constraint.login", facts)
        for statement, expected in (
            ("Vou usar um sistema de login na primeira versão.", "previsto"),
            ("Quero uma aplicação com login.", "previsto"),
            ("Sem login nesta primeira versão.", "não haverá"),
            ("Escolhi FastAPI para o back-end e não quero login na primeira versão.", "não haverá"),
            ("Mudei de ideia: decidi incluir login na primeira versão.", "previsto"),
        ):
            with self.subTest(statement=statement):
                facts = {item.memory_key: item for item in extract_user_memory_candidates(statement)}
                self.assertIn(expected, facts["constraint.login"].content)

    def test_login_suggestion_requires_a_decision_not_a_discussion(self):
        suggestions = {item.memory_key: item for item in extract_assistant_suggestions(
            "Sugiro login e autenticação.")}
        for statement in (
            "Não quero decidir sobre login ainda.",
            "Quero incluir login ou não.",
            "Quero usar SQLite, mas login ainda é uma hipótese.",
            "Quero usar uma aplicação com login para aprender.",
        ):
            with self.subTest(statement=statement):
                self.assertEqual(extract_user_suggestion_decisions(statement, suggestions), [])
        for statement, status in (
            ("Não quero login.", "rejected"),
            ("Aprovo login.", "confirmed"),
            ("Quero incluir login futuramente.", "deferred"),
            ("Vamos deixar login para depois.", "deferred"),
        ):
            with self.subTest(statement=statement):
                decisions = extract_user_suggestion_decisions(statement, suggestions)
                self.assertEqual(len(decisions), 1)
                self.assertEqual(decisions[0].status, status)

    def test_legacy_login_suggestion_without_explicit_decision_is_not_delivered(self):
        from backend.memory.conversation_memory import MemoryCandidate, _upsert_candidate
        discussion = "Não quero decidir sobre login ainda."
        source_id = self.db.execute(
            "INSERT INTO messages(conversation_id,role,content) VALUES(1,'user',?)",
            (discussion,),
        ).lastrowid
        _upsert_candidate(self.db, 1, source_id, MemoryCandidate(
            "assistant_suggestion.login", "suggestion", "Sugestão de login.",
            "rejected", "assistant"))
        self.assertEqual(build_memory_context(self.db, 1, [], "Qual a decisão?",
                                              incremental=True), "")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM conversation_memory").fetchone()[0], 1)

    def test_login_discussion_preserves_confirmed_decision_and_source(self):
        initial = "Sem login nesta primeira versão."
        discussion = "Quero estudar como implementar login."
        change = "Mudei de ideia: decidi incluir login na primeira versão."
        for statement in (initial, discussion, change):
            source_id = self.db.execute(
                "INSERT INTO messages(conversation_id,role,content) VALUES(1,'user',?)",
                (statement,),
            ).lastrowid
            persist_memory_from_history(self.db, 1, [], source_id, statement, incremental=True)
            row = self.db.execute(
                "SELECT content, source_message_id FROM conversation_memory "
                "WHERE conversation_id=1 AND memory_key='constraint.login'"
            ).fetchone()
            if statement == initial:
                self.assertIn("não haverá", row["content"])
                original_id = source_id
            elif statement == discussion:
                self.assertIn("não haverá", row["content"])
                self.assertEqual(row["source_message_id"], original_id)
                self.assertIn("não haverá", build_memory_context(
                    self.db, 1, [], discussion, incremental=True))
            else:
                self.assertIn("previsto", row["content"])
                self.assertEqual(row["source_message_id"], source_id)

    def test_framework_alternatives_and_hypotheses_are_not_confirmed(self):
        for statement in (
            "Quero usar Flask ou FastAPI.",
            "Talvez eu escolha Flask.",
            "Se eu escolhi FastAPI, o projeto continua.",
            "Quero usar Flask e FastAPI.",
        ):
            with self.subTest(statement=statement):
                facts = {item.memory_key: item for item in extract_user_memory_candidates(statement)}
                item = facts.get("technology.backend_framework")
                self.assertTrue(item is None or item.status != "confirmed")
        for statement in ("Escolhi Flask.", "Escolho FastAPI.", "Decidi usar FastAPI."):
            with self.subTest(statement=statement):
                facts = {item.memory_key: item for item in extract_user_memory_candidates(statement)}
                self.assertEqual(facts["technology.backend_framework"].status, "confirmed")

    def test_mixed_decision_and_negation_are_scoped_to_their_subject(self):
        items = {item.memory_key: item for item in extract_user_memory_candidates(
            "Escolhi FastAPI para o back-end e não quero login na primeira versão.")}
        self.assertIn("FastAPI", items["technology.backend_framework"].content)
        self.assertIn("não haverá", items["constraint.login"].content)
        for text in ("Escolhi SQLite e PostgreSQL.", "Talvez eu escolha SQLite e quero usar FastAPI.",
                     "Se eu escolhi SQLite e quero usar Flask"):
            self.assertFalse(extract_user_memory_candidates(text), text)
        suggestions = {item.memory_key: item for item in extract_assistant_suggestions(
            "Sugiro Flask e FastAPI.\nSugiro login e autenticação.")}
        decisions = {item.memory_key: item.status for item in extract_user_suggestion_decisions(
            "Quero usar Flask e não quero login.", suggestions)}
        self.assertEqual(decisions["assistant_suggestion.framework"], "confirmed")
        self.assertEqual(decisions["assistant_suggestion.login"], "rejected")
        self.assertEqual(extract_user_suggestion_decisions("E se eu aprovo Flask?", suggestions), [])
        for text, expected in (("Decidi trocar SQLite por PostgreSQL.", "PostgreSQL"),
                               ("Escolhi MySQL como banco de dados.", "MySQL")):
            facts = {item.memory_key: item for item in extract_user_memory_candidates(text)}
            self.assertIn(expected, facts["technology.database"].content)

    def test_explicit_future_project_declaration_preserves_benchmark_facts(self):
        facts = {item.memory_key: item for item in extract_user_memory_candidates(
            "O back-end da aplicação será desenvolvido em Python e usará SQLite.")}
        self.assertEqual(facts["technology.backend"].status, "confirmed")
        self.assertEqual(facts["technology.database"].status, "confirmed")
        self.assertEqual(extract_user_memory_candidates(
            "Será que o back-end da aplicação será desenvolvido em Python e usará SQLite?"), [])

    def test_legacy_false_confirmation_is_not_delivered_but_original_is_preserved(self):
        from backend.memory.conversation_memory import MemoryCandidate, _upsert_candidate
        question = "O que é SQLite?"
        source_id = self.db.execute(
            "INSERT INTO messages(conversation_id, role, content) VALUES(1, 'user', ?)",
            (question,),
        ).lastrowid
        _upsert_candidate(self.db, 1, source_id, MemoryCandidate(
            "technology.database", "technology", "Banco de dados: SQLite.", "confirmed"))
        self.assertEqual(build_memory_context(self.db, 1, [], "Qual banco escolhi?", incremental=True), "")
        self.assertEqual(self.db.execute("SELECT content FROM messages WHERE id=?", (source_id,)).fetchone()[0],
                         question)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM conversation_memory").fetchone()[0], 1)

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
        history = [
            {"id": 1, "role": "assistant", "content": "Recomendo Flask e HTML."},
            {"id": 2, "role": "user", "content": "Ainda não escolhi Flask nem FastAPI."},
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

    def test_independent_question_does_not_receive_unrelated_project_memory(self):
        original = "Meu projeto se chama Aurora. Escolhi SQLite como banco de dados."
        source_id = self.db.execute(
            "INSERT INTO messages(conversation_id,role,content) VALUES(1,'user',?)",
            (original,),
        ).lastrowid
        persist_memory_from_history(self.db, 1, [], source_id, original)
        context = build_memory_context(
            self.db, 1, [], "Por que o céu é azul?", incremental=True, relevant_only=True,
        )
        self.assertEqual(context, "")
        context = build_memory_context(
            self.db, 1, [], "Qual o nome do meu projeto?", incremental=True, relevant_only=True,
        )
        self.assertIn("Aurora", context)
        self.assertIn("SQLite", context)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM conversation_memory").fetchone()[0], 2)

    def test_memory_with_source_from_another_conversation_is_not_delivered(self):
        self.db.execute("INSERT INTO conversations(id,title) VALUES(2,'Outra')")
        source_id = self.db.execute(
            "INSERT INTO messages(conversation_id,role,content) VALUES(2,'user','Meu projeto se chama Segredo.')"
        ).lastrowid
        self.db.execute(
            "INSERT INTO conversation_memory(conversation_id,memory_key,category,content,origin,status,source_message_id) "
            "VALUES(1,'project.name','project','Nome do projeto: Segredo.','user','confirmed',?)", (source_id,)
        )
        self.assertEqual(build_memory_context(self.db, 1, [], "Qual meu projeto?"), "")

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

    def test_repeated_suggestion_preserves_user_decision_in_storage_and_context(self):
        suggestion = "## Sugestões pendentes\n- Exportação de dados CSV/Excel."
        for decision, status in (
            ("Aprovo a exportação CSV.", "confirmed"),
            ("Não quero exportação CSV.", "rejected"),
            ("Vamos deixar a exportação CSV para depois.", "deferred"),
        ):
            with self.subTest(status=status):
                cid = self.db.execute("INSERT INTO conversations(title) VALUES('Teste')").lastrowid

                def add(role, content):
                    mid = self.db.execute(
                        "INSERT INTO messages(conversation_id,role,content) VALUES(?,?,?)",
                        (cid, role, content),
                    ).lastrowid
                    return {"id": mid, "role": role, "content": content}

                first = add("assistant", suggestion)
                choice = add("user", decision)
                repeat = add("assistant", suggestion)
                persist_memory_from_history(self.db, cid, [first], choice["id"], decision,
                                            repeat["id"], suggestion)
                row = self.db.execute(
                    "SELECT status,source_message_id FROM conversation_memory "
                    "WHERE conversation_id=? AND memory_key='assistant_suggestion.export'", (cid,)
                ).fetchone()
                self.assertEqual(tuple(row), (status, choice["id"]))
                context = build_memory_context(self.db, cid, [first, choice, repeat], "Vamos continuar.")
                self.assertIn("ORIGEM=ALEXIA | " + status.upper(), context)
                self.assertIn(decision, context)
                event = self.db.execute(
                    "SELECT event_type FROM conversation_memory_events "
                    "WHERE conversation_id=? AND source_message_id=?", (cid, repeat["id"])
                ).fetchone()
                self.assertEqual(event["event_type"], "observed_not_applied")

    def test_older_history_cannot_replace_newer_decision(self):
        from backend.memory.conversation_memory import _upsert_candidate
        older = "Meu projeto se chama Farol."
        newer = "Meu projeto se chama Prisma."
        ids = [self.db.execute(
            "INSERT INTO messages(conversation_id,role,content) VALUES(1,'user',?)", (text,)
        ).lastrowid for text in (older, newer)]
        _upsert_candidate(self.db, 1, ids[1], extract_user_memory_candidates(newer)[0])
        _upsert_candidate(self.db, 1, ids[0], extract_user_memory_candidates(older)[0])
        context = build_memory_context(self.db, 1, [
            {"id": ids[0], "role": "user", "content": older}
        ], "Qual o nome do meu projeto?")
        self.assertIn("Prisma", context)
        self.assertNotIn("Farol", context)
        self.assertEqual(self.db.execute(
            "SELECT source_message_id FROM conversation_memory WHERE memory_key='project.name'"
        ).fetchone()[0], ids[1])

    def test_cross_conversation_source_cannot_be_persisted(self):
        from backend.memory.conversation_memory import _upsert_candidate
        self.db.execute("INSERT INTO conversations(id,title) VALUES(2,'Outra')")
        text = "Meu projeto se chama Segredo."
        mid = self.db.execute(
            "INSERT INTO messages(conversation_id,role,content) VALUES(2,'user',?)", (text,)
        ).lastrowid
        _upsert_candidate(self.db, 1, mid, extract_user_memory_candidates(text)[0])
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM conversation_memory").fetchone()[0], 0)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM conversation_memory_events").fetchone()[0], 0)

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
        history = [
            {
                "id": 20,
                "role": "assistant",
                "content": (
                    "## Sugestões pendentes\n"
                    "- Categorias para classificar gastos.\n"
                    "- Exportação de dados CSV/Excel.\n"
                    "- Alertas de gastos."
                ),
            }
        ]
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
        history = [
            {
                "id": 10,
                "role": "assistant",
                "content": "## Propostas futuras\n- Alertas de gastos e metas financeiras.",
            }
        ]
        context = build_memory_context(self.db, 1, history, "Vamos continuar.")
        self.assertIn("ORIGEM=ALEXIA", context)
        self.assertIn("PENDING", context)
        self.assertIn("alertas de gastos", context.lower())
        self.assertNotIn("ORIGEM=USUÁRIO | CONFIRMED", context)




    def test_archived_suggestions_inside_fenced_content_are_not_reindexed(self):
        outer_fence = chr(96) * 4
        inner_fence = chr(96) * 3
        archived_content = (
            "RECUPERAÇÃO LITERAL DO HISTÓRICO\n"
            + outer_fence + "\n"
            + "## Sugestões pendentes\n"
            + "- Exportação de dados CSV/Excel.\n"
            + inner_fence + "\n"
            + "O texto arquivado continua dentro do bloco externo.\n"
            + outer_fence
        )

        suggestions = extract_assistant_suggestions(archived_content)

        self.assertEqual(suggestions, [])


if __name__ == "__main__":
    unittest.main()
