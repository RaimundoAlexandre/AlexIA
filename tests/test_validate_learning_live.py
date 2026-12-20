"""No external calls. The offline phase of the live validator uses a real new process."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from backend.core import database, paths
from backend.memory import knowledge_universal as u
from backend.providers import local
from scripts import validate_learning_live as live
from test_knowledge_general import metadata


class ValidationTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        for module, field in ((paths, "DATA_DIR"), (paths, "DB_PATH"), (paths, "LOGS_DIR"),
                              (database, "DB_PATH"), (local, "LOGS_DIR")):
            guard = patch.object(module, field, getattr(module, field))
            guard.start()
            self.addCleanup(guard.stop)
        live.configure(self.folder, "hybrid")

    def test_process_recovery_and_journal_negative_control(self):
        with database.connect() as db:
            for subject, name in live.EXPECTED.items():
                plan = u.Plan(subject, "criador", "tecnologia", "programacao", "question")
                data = metadata(subject, f"{subject} foi criado por {name}.",
                                f"{name} is the original developer of {subject}.")
                out = json.dumps([dict(subject=subject, property="criador", value=name,
                                       evidence={"S01": 1, "S02": 1})])
                facts = u.verified_facts(plan, out, u.sources(data, plan=plan))
                self.assertEqual(u.persist(db, facts), ("learned",))
            self.assertTrue(live.correct(live.snapshot(db)))
        check = live.offline(self.folder)
        self.assertTrue(check["aprovado"], check)
        with database.connect() as db:
            db.execute("DELETE FROM conversations")
            db.execute("DELETE FROM sinapse_learned_events WHERE subject='linux'")
            self.assertFalse(live.correct(live.snapshot(db)))
        self.assertFalse(live.offline(self.folder)["aprovado"])

    def test_missing_key_does_not_start_model(self):
        state = dict(runtime_installed=True, model_installed=True, model_path="Qwen.gguf",
                     server_running=False)
        with patch.object(local, "get_local_status", return_value=state), \
             patch("backend.research.providers.get_research_status", return_value={"tavily_search_configured": False}), \
             patch.object(local, "ensure_local_server") as start:
            report = {}
            live.live(self.folder, report)
            self.assertEqual(report["pendencias"], ["TAVILY_API_KEY"])
            start.assert_not_called()

    def test_orchestration_with_simulated_transports(self):
        from backend.api import routes
        from backend.research import providers
        from test_learning_field import official
        state = dict(runtime_installed=True, model_installed=True, model_path="Qwen.gguf",
                     server_running=False)
        def search(query, **kw):
            providers._request_json("https://api.tavily.com/search")
            if kw.get("requested_page"):
                return "ok", official()
            topic = query.split()[0]
            name = live.EXPECTED[topic.lower()]
            return "ok", metadata(topic, f"{topic} foi criado por {name}.",
                                  f"{name} is the original developer of {topic}.")

        def propose(prompt, statement):
            local._post_server_json(8081, "/v1/chat/completions", {})
            base = dict(property="criador", category="tecnologia", subcategory="programacao")
            if statement.startswith("Python foi"):
                return json.dumps([dict(base, subject="Python", kind="statement", claimed_value="Ada Lovelace",
                                        span="Python foi criado por Ada Lovelace"),
                                   dict(base, subject="Linux", kind="statement", claimed_value="Linus Torvalds",
                                        span="Linux por Linus Torvalds.")])
            if not statement.startswith("{"):
                return json.dumps(dict(base, subject="Python", kind="question"))
            parsed = json.loads(statement)
            def fact(item):
                name = live.EXPECTED[item["subject"].lower()]
                ids = item.get("source_ids", parsed["sources"])
                return dict(subject=item["subject"], property="criador", value=name,
                            evidence={key: 1 for key in ids})
            if "items" in parsed:
                return json.dumps([dict(slot=i["slot"], facts=[fact(i)]) for i in parsed["items"]])
            return json.dumps([fact(parsed)])

        with patch.object(local, "get_local_status", return_value=state), \
             patch.object(providers, "get_research_status", return_value={"tavily_search_configured": True}), \
             patch.object(providers, "_request_json", return_value={}), \
             patch.object(local, "_post_server_json", return_value={"choices": [{}]}), \
             patch.object(routes, "execute_research", search), patch.object(routes, "propose_universal", propose), \
             patch.object(routes, "generate_local_reply", side_effect=AssertionError("unexpected fallback")):
            report = {}
            live.live(self.folder, report)
            self.assertEqual(report["resultado"], "APROVADO", report)
            self.assertEqual(report["chamadas"]["tavily"], 4)
