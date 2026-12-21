"""Full API/SQLite correction cycle with controlled evidence; no live network."""
import unittest

from offline_routes import OfflineRouteTestCase
from backend.api import routes
from backend.core.database import connect
from test_knowledge_general import anime, metadata
import test_knowledge_intake as fixtures
from test_knowledge_learning import research_for


class CorrectionCycle(OfflineRouteTestCase):
    setUp = fixtures.IntakeRouteTests.setUp
    send = fixtures.IntakeRouteTests.send
    evidence = fixtures.IntakeRouteTests.evidence
    count = fixtures.IntakeRouteTests.count

    def test_bare_contestation_revalidates_and_updates_same_day(self):
        self.evidence(anime("Anime Um"))
        question = "De qual anime é o personagem David Martinez?"
        initial = self.send(question)
        self.assertIn("Anime Um", initial["assistant_message"])
        self.evidence(anime("Anime Dois"))
        self.search.reset_mock()
        corrected = self.send("Você errou.")
        self.search.assert_called_once_with(question, topic="general", fresh=True)
        self.assertIn("Anime Dois", corrected["assistant_message"])
        self.assertEqual(corrected["research_metadata"]["learning_decision"], "updated")
        self.assertEqual(corrected["research_metadata"]["correction_of"], initial["assistant_message_id"])
        with connect(self.path) as db:
            self.assertEqual(db.execute("SELECT value,state FROM sinapse_learned_facts").fetchone()[:],
                             ('"Anime Dois"', 'verified'))
            events = db.execute("SELECT value,decision FROM sinapse_learned_events").fetchall()
            self.assertIn(('"Anime Um"', 'accepted'), [tuple(row) for row in events])
            self.assertIn(('"Anime Dois"', 'accepted'), [tuple(row) for row in events])
        routes.delete_conversation(1)
        self.search.reset_mock()
        self.assertIn("Anime Dois", self.send(question, 2)["assistant_message"])
        self.config["mode"] = "local"
        result = self.send(question, 3)
        self.assertEqual(result["source"], "sinapse")
        self.search.assert_not_called()
        self.model.assert_not_called()

    def test_false_user_correction_is_not_evidence(self):
        self.evidence(metadata("Brasil", "The capital of Brasil is Brasília.", "Brasília é a capital do Brasil."))
        self.send("Qual é a capital de Brasil?")
        result = self.send("Na verdade, a capital do Brasil é Salvador.")
        self.assertIn("Brasília", result["assistant_message"])
        self.assertNotIn("Salvador", result["assistant_message"])
        self.assertEqual(result["research_metadata"]["learning_decision"], "unchanged")
        self.assertEqual(self.count(), 1)

    def test_conflicting_sources_do_not_overwrite(self):
        self.evidence(anime("Anime Um"))
        self.send("De qual anime é o personagem David Martinez?")
        evidence = anime("Anime Dois")
        evidence["sources"][1]["snippet"] = "David Martinez é um personagem do anime Anime Três."
        self.evidence(evidence)
        result = self.send("Isso está errado.")
        self.assertEqual(result["research_metadata"]["learning_decision"], "contested")
        self.assertIn("divergentes", result["assistant_message"])
        self.config["mode"] = "local"
        self.assertNotIn("Anime Um", self.send("De qual anime é o personagem David Martinez?", 2)["assistant_message"])

    def test_local_correction_does_not_search_or_invent(self):
        self.evidence(anime("Anime Um"))
        self.send("De qual anime é o personagem David Martinez?")
        self.config["mode"] = "local"
        self.search.reset_mock()
        result = self.send("Você errou.")
        self.search.assert_not_called()
        self.model.assert_not_called()
        self.assertIn("Não consigo revalidar externamente", result["assistant_message"])
        self.assertEqual(self.count(), 1)

    def test_foundation_rechecked_same_day(self):
        self.evidence(research_for())
        self.send("A LEGO foi fundada em 1932.")
        self.evidence(research_for(1934))
        result = self.send("Você errou.")
        self.assertIn("1934", result["assistant_message"])
        self.assertEqual(result["research_metadata"]["learning_decision"], "updated")

    def test_studio_and_creator_learn_and_recover(self):
        self.evidence(metadata("Anime Aurora", "The anime Anime Aurora was animated by Studio Luar.",
                               "O anime Anime Aurora foi animado pelo Studio Luar."))
        first = self.send("O anime Anime Aurora foi animado pelo Studio Luar.")
        self.assertIn("corroboram", first["assistant_message"])
        self.assertIn("Studio Luar", first["assistant_message"])
        self.evidence(metadata("Linguagem Aurora", "The programming language Linguagem Aurora was created by Pessoa Aurora.",
                               "A linguagem de programação Linguagem Aurora foi criada por Pessoa Aurora."))
        second = self.send("A linguagem Linguagem Aurora foi criada por Pessoa Aurora.")
        self.assertIn("corroboram", second["assistant_message"])
        self.assertEqual(self.count(), 2)
        self.config["mode"] = "local"
        self.search.reset_mock()
        self.assertEqual(self.send("Qual estúdio animou o anime Anime Aurora?", 2)["source"], "sinapse")
        self.assertEqual(self.send("Quem criou a linguagem Linguagem Aurora?", 3)["source"], "sinapse")
        self.search.assert_not_called()

    def test_two_creators_learn_and_retrieve_in_new_chat(self):
        first = metadata("Python", "The programming language Python was created by Guido van Rossum.",
                         "A linguagem Python foi criada por Guido van Rossum.")
        second = metadata("Linux", "The kernel Linux was created by Linus Torvalds.",
                          "O kernel Linux foi criado por Linus Torvalds.")
        def packet(data):
            return "PESQUISA EXTERNA VERIFICÁVEL", data
        self.search.side_effect = [packet(first), packet(second)]
        result = self.send("A linguagem Python foi criada por Guido van Rossum e o Linux por Linus Torvalds.")
        self.assertIn("Guido van Rossum", result["assistant_message"])
        self.assertIn("Linus Torvalds", result["assistant_message"])
        self.assertEqual(self.count(), 2)
        self.search.reset_mock()
        self.config["mode"] = "local"
        recovered = self.send("Quem criou Python e Linux?", 2)
        self.assertEqual(recovered["source"], "sinapse")
        self.assertIn("Guido van Rossum", recovered["assistant_message"])
        self.assertIn("Linus Torvalds", recovered["assistant_message"])
        self.search.assert_not_called()

    def test_official_municipal_source_is_verified_persisted_and_reused(self):
        from test_p04_manual_report import city_evidence, URL
        context, data = city_evidence()
        data["cache_status"] = "api"
        self.search.return_value = context, data
        result = self.send("Atualize sua fonte: " + URL)
        self.assertEqual(result["research_metadata"]["learning_decision"], "learned")
        self.assertIn("capital", result["assistant_message"])
        self.assertEqual(self.count(), 1)
        self.search.reset_mock()
        self.model.assert_not_called()
        self.config["mode"] = "local"
        recovered = self.send("Fale sobre a cidade de Fortaleza, CE.", 2)
        self.assertEqual(recovered["source"], "sinapse")
        self.assertIn("capital", recovered["assistant_message"])
        self.search.assert_not_called()

    def test_official_negative_contests_previous_municipal_claim(self):
        from test_p04_manual_report import city_evidence, URL
        context, data = city_evidence()
        data["cache_status"] = "api"
        self.search.return_value = context, data
        self.send("Atualize sua fonte: " + URL)
        context, data = city_evidence()
        data["cache_status"] = "api"
        data["sources"][0]["snippet"] = "Fortaleza não é a capital do Ceará."
        self.search.return_value = context, data
        result = self.send("Atualize sua fonte: " + URL)
        self.assertEqual(result["research_metadata"]["learning_decision"], "contested")
        with connect(self.path) as db:
            self.assertEqual(db.execute("SELECT state FROM sinapse_learned_facts").fetchone()[0], "contested")

    def test_municipal_wrong_source_and_unrelated_claim_never_persist(self):
        from test_p04_manual_report import city_evidence, URL
        for wrong_url, snippet in (
                ("https://www.recife.pe.gov.br/a-cidade", "Fortaleza é a capital do Ceará."),
                (URL, "Fortaleza tem monumentos fantásticos."),
                (URL, "Fortaleza é a capital de Pernambuco.")):
            context, data = city_evidence()
            data["cache_status"] = "api"
            data["sources"][0]["url"] = wrong_url
            data["sources"][0]["snippet"] = snippet
            self.search.return_value = context, data
            self.send("Atualize sua fonte: " + URL)
            self.assertEqual(self.count(), 0)

    def test_repeated_contestation_keeps_original_target(self):
        self.evidence(anime("Anime Um"))
        previous = self.send("De qual anime é o personagem David Martinez?")
        self.evidence(anime("Anime Dois"))
        self.send("Você errou.")
        self.evidence(anime("Anime Três"))
        result = self.send("Isso está errado.")
        self.assertEqual(result["research_metadata"]["correction_of"], previous["assistant_message_id"])
        self.assertIn("Anime Três", result["assistant_message"])

    def test_private_turn_not_forwarded(self):
        self.send("Meu CPF é 123.456.789-00.")
        self.search.reset_mock()
        self.send("Você errou.")
        self.search.assert_not_called()
        self.assertEqual(self.count(), 0)

    def test_new_public_profile_revalidated_without_model_history(self):
        self.search.return_value = ("", {"status": "no_results", "sources": []})
        self.send("Quem foi Pelé?")
        self.search.reset_mock()
        self.send("Você errou.")
        self.search.assert_called_once_with("Quem foi Pelé?", topic="general", fresh=True)
        self.assertEqual(self.count(), 0)


if __name__ == "__main__":
    unittest.main()
