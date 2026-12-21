"""Synthetic evidence; regression only, not a factual web/model benchmark."""
import copy
from datetime import date, timedelta
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from offline_routes import OfflineRouteTestCase
from backend.api import routes
from backend.core.database import connect, initialize_database
from backend.memory import knowledge_general as kg
from backend.memory.knowledge_learning import ensure_learning_schema
from backend.memory.knowledge_taxonomy import CATEGORIES

DAY = date(2026, 12, 20)
QUESTION = "De qual anime é o personagem David Martinez?"


def metadata(subject, first, second):
    slug = subject.replace(" ", "_")
    return dict(status="ok", provider="Tavily Search", cache_status="api",
                model_source_ids=["S01", "S02"], sources=[
                    dict(url=f"https://en.wikipedia.org/wiki/{slug}", snippet=first,
                         source_role="wikipedia_reference", citation_id="S01",
                         citation_number=1, title="Fonte A", shown_to_model=True),
                    dict(url=f"https://www.britannica.com/topic/{slug}", snippet=second,
                         source_role="trusted_independent", citation_id="S02",
                         citation_number=2, title="Fonte B", shown_to_model=True),
                ])


def anime(work="Cyberpunk: Edgerunners"):
    return metadata("David Martinez",
                    f"David Martinez is a character in the anime {work}.",
                    f"David Martinez é um personagem do anime {work}.")


class GeneralLearningTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        ensure_learning_schema(self.db)

    def learn(self, data, text=QUESTION, day=DAY):
        question = kg.parse_question(text, allow_search=True, private=routes._private_text)
        items = kg.observations(question, data, private=routes._private_text)
        return kg.learn(self.db, question, items, today=day)

    def lookup(self, text=QUESTION, day=DAY):
        return kg.learned_reply(self.db, text, today=day, private=routes._private_text)

    def count(self, table="sinapse_learned_facts"):
        return self.db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]

    def test_catalog_coverage_and_canonical_types(self):
        seen = set()
        for cat, subcat, label, aliases in kg._TYPES:
            variants = aliases.split("|")
            if len(variants) < 2:
                continue
            subject = f"Conceito {len(seen)} {subcat.replace('_', ' ')}"
            # Test unique public subjects; no real-world assertion.
            q = f"O que é {subject}?"
            data = metadata(subject, f"{subject} is a {variants[1]}.",
                            f"{subject} é um {variants[0]}.")
            with self.subTest(cat=cat, subcat=subcat):
                # Some short bilingual sentences are intentionally too similar;
                # deliberately distinct surrounding text is required as well.
                data["sources"][0]["snippet"] += " Independent editorial context about the subject."
                data["sources"][1]["snippet"] += " Uma descrição adicional em português."
                result = self.learn(data, q)
                self.assertEqual(result, "learned")
                self.assertIn(label, self.lookup(q))
                seen.add(cat)
        self.assertEqual(seen, set(CATEGORIES))

    def test_anime_offline_and_deduplication(self):
        self.assertEqual(self.learn(anime()), "learned")
        self.assertIn("Cyberpunk: Edgerunners", self.lookup())
        self.assertEqual(self.learn(anime()), "unchanged")
        self.assertEqual(self.count(), 1)
        self.assertEqual(self.count("sinapse_learned_events"), 1)
        self.assertIsNone(self.lookup("Pesquise " + QUESTION))
        self.assertIn("revisão", self.lookup(day=DAY + timedelta(days=366)))
        self.assertEqual(self.learn(anime(), day=DAY + timedelta(days=366)), "revalidated")

    def test_capital_and_reversed_statement(self):
        data = metadata("Brasil", "The capital of Brasil is Brasília.",
                        "Brasília é a capital do Brasil.")
        self.assertEqual(self.learn(data, "Qual é a capital do Brasil?"), "learned")
        self.assertIn("Brasília", self.lookup("Qual é a capital do Brasil?"))

    def test_reject_copies_shared_publisher_and_cache(self):
        copies = anime()
        copies["sources"][1]["snippet"] = copies["sources"][0]["snippet"] + " Extra context."
        same_publisher = anime()
        same_publisher["sources"][1]["url"] = "https://pt.wikipedia.org/wiki/David_Martinez"
        cached = anime()
        cached["cache_status"] = "cache"
        for data in (copies, same_publisher, cached):
            self.assertEqual(self.learn(data), "not_supported")
        self.assertEqual(self.count(), 0)

    def test_reject_private_urls_unknown_relation_and_untrusted_sources(self):
        for suffix in ("?secret=1", "#identifier", "/rua-das-flores", "%20"):
            data = anime()
            data["sources"][0]["url"] += suffix
            self.assertEqual(self.learn(data), "not_supported")
        for snippet in ("David Martinez is not a character in the anime Cyberpunk: Edgerunners.",
                        "David Martinez is a character in the anime Cyberpunk: Edgerunners. Meu telefone: 85999991234",
                        "Another David is a character in the anime Cyberpunk: Edgerunners."):
            data = anime()
            data["sources"][0]["snippet"] = snippet
            self.assertEqual(self.learn(data), "not_supported")
        data = anime()
        data["sources"][0]["url"] = "https://evil.example/wiki/David_Martinez"
        self.assertEqual(self.learn(data), "not_supported")
        for q in ("O que é meu projeto?", "O que é CPF?", "O que é SQLite e Python?",
                  "De qual anime é o personagem David Martinez? e quem criou?"):
            self.assertIsNone(kg.parse_question(q, private=routes._private_text))
        self.assertEqual(self.count(), 0)

    def test_contest_and_later_correction(self):
        self.assertEqual(self.learn(anime()), "learned")
        alternative = anime("Anime Ficticio")
        self.assertEqual(self.learn(alternative), "contested")
        self.assertIsNone(self.lookup())
        self.assertEqual(self.learn(alternative), "contested")
        self.assertEqual(self.learn(alternative, day=DAY + timedelta(days=1)), "updated")
        self.assertIn("Anime Ficticio", self.lookup(day=DAY + timedelta(days=1)))
        self.assertEqual(self.count(), 1)
        self.assertEqual(self.count("sinapse_learned_events"), 3)

    def test_conflict_without_consensus_does_not_create_verified_fact(self):
        data = anime()
        data["sources"][0]["snippet"] = "David Martinez is a character in the anime Anime Ficticio."
        self.assertEqual(self.learn(data), "contested")
        self.assertEqual(self.count(), 0)
        self.assertEqual(self.learn(anime()), "contested")
        self.assertEqual(self.learn(anime(), day=DAY + timedelta(days=1)), "learned")

    def test_corrupted_projection_not_retrieved(self):
        self.learn(anime())
        self.db.execute("UPDATE sinapse_learned_facts SET value='\"Other Anime\"'")
        self.assertIsNone(self.lookup())

    def test_independence_rejects_identical_claim_surrounded_by_different_text(self):
        data = anime()
        data["sources"][0]["snippet"] += " Information in an entirely different paragraph."
        data["sources"][1]["snippet"] = data["sources"][0]["snippet"].split(".")[0] + ". Outro texto."
        self.assertEqual(self.learn(data), "not_supported")


class GeneralRouteTest(OfflineRouteTestCase):
    def test_anime_discovery_and_offline_after_deletion(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "alexia.sqlite3"
            initialize_database(path)
            with connect(path) as db:
                db.execute("INSERT INTO conversations(id,title) VALUES(1,'Primeira'),(2,'Outra')")
            config = dict(provider="local", mode="hybrid", sinapse_enabled="true",
                          feedback_learning_enabled="false")
            data = anime()
            context = "PESQUISA EXTERNA VERIFICÁVEL\n" + "\n".join(
                f"[[SRC:{s['citation_id']}]] {s['snippet']}" for s in data["sources"])
            with (patch.object(routes, "connect", side_effect=lambda: connect(path)),
                  patch.object(routes, "get_config", return_value=config),
                  patch.object(routes, "execute_research", return_value=(context, copy.deepcopy(data))) as search,
                  patch.object(routes, "generate_local_reply", return_value="Resposta simulada") as model):
                first = routes.send_message(1, routes.MessageInput(content=QUESTION))
                self.assertIn("Cyberpunk: Edgerunners", first["assistant_message"])
                search.assert_called_once()
                model.assert_not_called()
                routes.delete_conversation(1)
                config["mode"] = "local"
                second = routes.send_message(2, routes.MessageInput(content=QUESTION))
                self.assertEqual(second["source"], "sinapse")
                self.assertIn("Cyberpunk: Edgerunners", second["assistant_message"])
                search.assert_called_once()
                model.assert_not_called()

    def test_type_is_delivered_to_qwen_without_research_or_second_generation(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "alexia.sqlite3"
            initialize_database(path)
            with connect(path) as db:
                db.execute("INSERT INTO conversations(id,title) VALUES(1,'Primeira'),(2,'Outra')")
            config = dict(provider="local", mode="hybrid", sinapse_enabled="true",
                          feedback_learning_enabled="false")
            data = metadata("SQLite", "SQLite is a database.", "SQLite é um banco de dados.")
            context = "PESQUISA EXTERNA VERIFICÁVEL\n" + "\n".join(
                f"[[SRC:{s['citation_id']}]] {s['snippet']}" for s in data["sources"])
            with (patch.object(routes, "connect", side_effect=lambda: connect(path)),
                  patch.object(routes, "get_config", return_value=config),
                  patch.object(routes, "execute_research", return_value=(context, copy.deepcopy(data))) as search,
                  patch.object(routes, "generate_local_reply", return_value="Um banco de dados. [[SRC:S01]]") as model):
                routes.send_message(1, routes.MessageInput(content="Pesquise o que é SQLite?"))
                search.assert_called_once()
                model.assert_called_once()
                self.assertIn("Classificação pública corroborada", model.call_args.kwargs["memory_context"])
                config["mode"] = "local"
                routes.send_message(2, routes.MessageInput(content="O que é SQLite?"))
                self.assertEqual(model.call_count, 2)
                search.assert_called_once()
                self.assertIn("Classificação pública verificada", model.call_args.kwargs["local_evidence"])

    def test_contested_fact_does_not_fall_back_to_qwen_offline(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "alexia.sqlite3"
            initialize_database(path)
            with connect(path) as db:
                db.execute("INSERT INTO conversations(id,title) VALUES(1,'Outra')")
                question = kg.parse_question(QUESTION)
                self.assertEqual(kg.learn(db, question, kg.observations(question, anime())), "learned")
                self.assertEqual(kg.learn(db, question, kg.observations(question, anime("Outro Anime"))),
                                 "contested")
            config = dict(provider="local", mode="local", sinapse_enabled="true",
                          feedback_learning_enabled="false")
            with (patch.object(routes, "connect", side_effect=lambda: connect(path)),
                  patch.object(routes, "get_config", return_value=config),
                  patch.object(routes, "execute_research") as search,
                  patch.object(routes, "generate_local_reply") as model):
                result = routes.send_message(1, routes.MessageInput(content=QUESTION))
                self.assertIn("divergentes", result["assistant_message"])
                search.assert_not_called()
                model.assert_not_called()

    def test_disabled_sinapse_does_not_trigger_implicit_search(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "alexia.sqlite3"
            initialize_database(path)
            with connect(path) as db:
                db.execute("INSERT INTO conversations(id,title) VALUES(1,'Outra')")
            config = dict(provider="local", mode="hybrid", sinapse_enabled="false",
                          feedback_learning_enabled="false")
            with (patch.object(routes, "connect", side_effect=lambda: connect(path)),
                  patch.object(routes, "get_config", return_value=config),
                  patch.object(routes, "execute_research") as search,
                  patch.object(routes, "generate_local_reply", return_value="Resposta do modelo") as model):
                routes.send_message(1, routes.MessageInput(content=QUESTION))
                search.assert_not_called()
                model.assert_called_once()
