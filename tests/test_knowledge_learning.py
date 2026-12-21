import copy
import sqlite3
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from offline_routes import OfflineRouteTestCase
from backend.api import routes
from backend.core.database import connect, initialize_database
from backend.memory import knowledge_learning as kl


DAY = date(2026, 12, 20)
QUESTION = "Quando a empresa LEGO foi fundada?"


def research_for(year=1932, **kwargs):
    source = dict(title="História", url="https://www.lego.com/aboutus/history",
                  snippet=f"The LEGO Group was founded in {year} by Ole Kirk Kristiansen.",
                  source_role="official_entity_domain", citation_id="S01",
                  citation_number=1, shown_to_model=True)
    source.update(kwargs)
    return dict(status="ok", provider="Tavily Search", cache_status="api",
                sources=[source], model_source_ids=["S01"])


class LearningTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        kl.ensure_learning_schema(self.db)

    def learn(self, metadata=None, day=DAY, question=QUESTION):
        return kl.learn_from_research(self.db, question, metadata or research_for(), today=day)

    def lookup(self, question=QUESTION, day=DAY):
        return kl.learned_foundation_reply(self.db, question, today=day)

    def count(self, table):
        return self.db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]

    def test_first_party_is_sufficient_and_deduplicates(self):
        self.assertEqual(self.learn(), "learned")
        self.assertIn("1932", self.lookup("Em que ano a LEGO foi fundada?"))
        self.assertEqual(self.learn(), "unchanged")
        self.assertEqual(self.count("sinapse_learned_facts"), 1)
        self.assertEqual(self.count("sinapse_learned_events"), 1)
        row = self.db.execute("SELECT category,subcategory,subject,relation FROM sinapse_learned_facts").fetchone()
        self.assertEqual(row, ("historia", "acontecimentos", "lego.com", "foundation_year"))

    def test_cache_stale_implicit_and_explicit_refresh(self):
        self.learn()
        cached = research_for(1934)
        cached["cache_status"] = "cache"
        self.assertEqual(self.learn(cached, DAY+timedelta(days=1)), "not_supported")
        self.assertIn("1932", self.lookup(day=DAY+timedelta(days=366)))
        self.assertIn("revisão", self.lookup(day=DAY+timedelta(days=366)))
        self.assertIsNone(self.lookup("Pesquise quando a LEGO foi fundada?"))
        self.assertEqual(self.learn(research_for(), DAY+timedelta(days=366),
                                    "Pesquise quando a LEGO foi fundada?"), "revalidated")

    def test_reject_unsupported_or_private_or_ambiguous(self):
        for question in (QUESTION + " e quem?", "Meu telefone é 85999991234. " + QUESTION,
                         "Quando a Python foi fundada?", "Quando meu projeto LEGO foi fundado?",
                         "Quando a LEGO e a Sony foram fundadas?", "Quando a LEGO surgiu?"):
            with self.subTest(question=question):
                self.assertEqual(self.learn(question=question), "not_supported")
        self.assertEqual(self.count("sinapse_learned_facts"), 0)

    def test_reject_untrusted_urls_snippets_and_model_text(self):
        for metadata in (
            research_for(url="https://evil.example/history"),
            research_for(url="https://lego.com.evil.example/history"),
            research_for(url="https://lego.com/history?email=test@example.org"),
            research_for(url="https://lego.com/history/rua-das-flores"),
            research_for(url="https://lego.com/history#cpf"),
            research_for(source_role="trusted_independent"),
            research_for(snippet="The LEGO Group was not founded in 1932."),
            research_for(snippet="Another company was founded in 1932. LEGO is a brand."),
            research_for(snippet="LEGO opened its first store in 1932."),
            research_for(snippet="LEGO was founded in 1932"),
            research_for(snippet="LEGO was founded in 2099."),
            research_for(snippet="LEGO was founded in 1932?", model_evidence="LEGO was founded in 1932."),
        ):
            with self.subTest(metadata=metadata):
                self.assertEqual(self.learn(metadata), "not_supported")
        self.assertEqual(self.count("sinapse_learned_events"), 0)

    def test_conflict_and_same_page_later_correction_preserves_history(self):
        self.learn()
        self.assertEqual(self.learn(research_for(1934)), "contested")
        self.assertIsNone(self.lookup())
        self.assertEqual(self.learn(research_for(1934)), "contested")
        self.assertEqual(self.count("sinapse_learned_events"), 2)
        tomorrow = DAY + timedelta(days=1)
        self.assertEqual(self.learn(research_for(1934), tomorrow), "updated")
        self.assertIn("1934", self.lookup(day=tomorrow))
        self.assertEqual(self.learn(research_for(), DAY), "older_observation")
        rows = self.db.execute("SELECT value,decision FROM sinapse_learned_events ORDER BY observed_on,value").fetchall()
        self.assertIn((1932, "accepted"), rows)
        self.assertIn((1934, "contested"), rows)
        self.assertIn((1934, "accepted"), rows)

    def test_other_page_does_not_replace_old_conflicting_fact(self):
        self.learn()
        self.assertEqual(self.learn(research_for(1934, url="https://lego.com/history"),
                                    DAY+timedelta(days=1)), "contested")
        self.assertIsNone(self.lookup(day=DAY+timedelta(days=1)))

    def test_credible_disagreement_blocks_even_official(self):
        result = research_for()
        result["sources"].append(dict(url="https://en.wikipedia.org/wiki/Lego",
                    source_role="wikipedia_reference", snippet="LEGO was founded in 1934."))
        self.assertEqual(self.learn(result), "contested")
        self.assertIsNone(self.lookup())
        self.assertEqual(self.learn(), "contested")
        self.assertEqual(self.learn(day=DAY+timedelta(days=1)), "learned")

    def test_two_official_claims_conflict(self):
        result = research_for()
        result["sources"][0]["snippet"] += " LEGO was founded in 1934."
        self.assertEqual(self.learn(result), "contested")
        self.assertEqual(self.count("sinapse_learned_facts"), 0)

    def test_transaction_rollback(self):
        self.db.commit()
        self.learn()
        self.db.rollback()
        self.assertIsNone(self.lookup())
        self.assertEqual(self.count("sinapse_learned_events"), 0)


class LearningRouteTests(OfflineRouteTestCase):
    def test_hybrid_learns_without_vote_and_offline_reuses_after_delete(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "alexia.sqlite3"
            initialize_database(path)
            with connect(path) as db:
                db.execute("INSERT INTO conversations(id,title) VALUES(1,'Primeira'),(2,'Outra')")
            config = dict(provider="local", mode="hybrid", sinapse_enabled="true",
                          feedback_learning_enabled="false")
            metadata = research_for()
            research_context = ("PESQUISA EXTERNA VERIFICÁVEL\n"
                                "- [[SRC:S01]] História | https://www.lego.com/aboutus/history | "
                                "The LEGO Group was founded in 1932 by Ole Kirk Kristiansen.")
            with (patch.object(routes, "connect", side_effect=lambda: connect(path)),
                  patch.object(routes, "get_config", return_value=config),
                  patch.object(routes, "execute_research", return_value=(research_context, copy.deepcopy(metadata))) as search,
                  patch.object(routes, "generate_local_reply", return_value="Foi fundada em 1932. [[SRC:S01]]") as model):
                first = routes.send_message(1, routes.MessageInput(content=QUESTION))
                self.assertIn("1932", first["assistant_message"])
                search.assert_called_once()
                model.assert_called_once()
                routes.delete_conversation(1)
                config["mode"] = "local"
                second = routes.send_message(2, routes.MessageInput(content="Em que ano a LEGO foi fundada?"))
                self.assertEqual(second["source"], "sinapse")
                self.assertIn("1932", second["assistant_message"])
                self.assertIn("https://www.lego.com/aboutus/history", second["assistant_message"])
                search.assert_called_once()
                model.assert_called_once()
                config["mode"] = "hybrid"
                third = routes.send_message(2, routes.MessageInput(content=QUESTION))
                self.assertEqual(third["source"], "sinapse")
                search.assert_called_once()
                model.assert_called_once()
                routes.send_message(2, routes.MessageInput(content="Pesquise quando a LEGO foi fundada?"))
                self.assertEqual(search.call_count, 2)
            with connect(path) as db:
                self.assertEqual(db.execute("SELECT COUNT(*) FROM sinapse_learned_facts").fetchone()[0], 1)
                self.assertEqual(db.execute("SELECT COUNT(*) FROM sinapse_learned_events").fetchone()[0], 1)
