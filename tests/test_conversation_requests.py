import tempfile
import unittest
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from backend.analysis.question_analyzer import analyze_question
from backend.api import routes
from backend.core import database


class ConversationRequests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        path = Path(stack.enter_context(tempfile.TemporaryDirectory())) / "records.sqlite3"
        database.initialize_database(path)
        stack.enter_context(patch.object(routes, "connect", lambda: database.connect(path)))
        self.cfg = {"provider": "local", "mode": "hybrid", "sinapse_enabled": "false"}
        stack.enter_context(patch.object(routes, "get_config", return_value=self.cfg))
        self.search = stack.enter_context(patch.object(routes, "execute_research",
                                                       return_value=("", {"status": "no_results", "sources": []})))
        self.model = stack.enter_context(patch.object(routes, "generate_local_reply", return_value="Resposta."))
        with database.connect(path) as db:
            db.execute("INSERT INTO conversations(id,title) VALUES(1,'A'),(2,'B')")

    def local(self, text, cid=1):
        result = routes.send_message(cid, routes.MessageInput(content=text))
        self.search.assert_not_called()
        self.model.assert_not_called()
        self.assertEqual(result["source"], "application")
        self.assertIsNone(result["research_metadata"])
        return result["assistant_message"]

    def test_social_closing_not_freshness_and_acknowledgement_not_repetition(self):
        self.assertNotIn("criador", self.local("im teressante").lower())
        self.assertIn("descanso", self.local("vamos encerrar por aqui, já estou bem cansado por hoje"))
        self.assertTrue(analyze_question("Pesquise as notícias de hoje.").requires_web_search)
        self.assertTrue(analyze_question("Por hoje, qual a previsão do tempo?").requires_web_search)
        self.assertNotEqual(analyze_question("Interessante, explique melhor.").topic, "local_reply")

    def test_speaker_is_only_a_self_report_from_this_conversation(self):
        self.assertIn("não", self.local("sabe quem eu sou?").lower())
        self.assertNotIn("criador", self.local("meu nome é  João Silva").lower())
        answer = self.local("vc me conhece agora?")
        self.assertIn("João Silva", answer)
        self.assertNotIn("criador", answer.lower())
        self.assertNotIn("João", self.local("Você me conhece agora?", 2))
        self.local("Meu nome é Ana.")
        self.assertIn("Ana", self.local("qual o meu nome?"))
        self.assertNotIn("Ana", self.local("qual o meu nome?", 2))
        self.assertTrue(analyze_question("Quem é o presidente agora?").requires_web_search)


    def test_clock_integer_hour_including_midnight(self):
        with patch.object(routes, "datetime") as clock:
            for hour in (14, 0, 23):
                fixed = datetime(2026, 12, 17, hour, 30, tzinfo=timezone(timedelta(hours=-3)))
                clock.now.return_value.astimezone.return_value = fixed
                self.local("Que dia é hoje?")
                self.assertIn(f"{hour:02d}:30", self.local("e que horas?"))
                clock.now.reset_mock()
                actual = self.local("multiplique o ano atual pela hora inteira, valor em int")
                self.assertIn(f"2026 × {hour} = {2026*hour}", actual)
                clock.now.assert_called_once_with()
        self.assertNotEqual(analyze_question("Que horas são em Lisboa agora?").topic, "local_clock")
        self.assertNotEqual(analyze_question("E que horas começa o curso?").topic, "local_clock")

    def test_gpu_detected_and_unavailable(self):
        with patch.object(routes, "get_system_resources") as metrics:
            metrics.return_value = {"gpu": {"available": True, "name": "GPU de teste"}}
            self.assertIn("GPU de teste", self.local("qual a minha placa de video?"))
            metrics.return_value = {"gpu": None}
            self.assertIn("Não consegui", self.local("Qual é minha GPU?"))
        self.assertNotEqual(analyze_question("Como trocar minha placa de vídeo?").topic, "local_reply")

    def test_version_and_capabilities_follow_app_state(self):
        self.assertIn(routes.health()["version"], self.local("qual a sua verção atual?"))
        self.assertIn("Híbrido", self.local("quais as suas capacidades?"))
        self.cfg.update(mode="local", feedback_learning_enabled="false")
        answer = self.local("quais as suas limitações?")
        self.assertIn("Local", answer)
        self.assertIn("desativado", answer)
        self.assertIn("pesos", answer)
        self.assertNotEqual(analyze_question("Qual a versão atual do Python?").topic, "local_reply")


    def test_links_use_known_domains_only_in_the_same_chat(self):
        self.cfg["mode"] = "local"
        for text in ("Me fale sobre a empresa Microsoft", "resuma pf"):
            routes.send_message(1, routes.MessageInput(content=text))
        self.model.reset_mock()
        self.assertIn("microsoft.com", self.local("vc teria o link?"))
        self.assertNotIn("microsoft.com", self.local("vc teria o link?", 2))
        self.assertIn("binance.com", self.local("me forneça o link da Binance"))
        self.assertNotIn("https://", self.local("Me forneça o link da Empresaficticia"))
        self.assertNotIn("https://", self.local("vc teria o link?"))
        self.assertNotEqual(analyze_question("Me forneça o link do canal Python no YouTube").topic, "local_reply")
        self.assertTrue(analyze_question("Me fale sobre a empresa Microsoft").requires_web_search)
        self.assertFalse(analyze_question("Me fale sobre a empresa do meu irmão").requires_web_search)

    def test_dollar_value_is_a_currency_request(self):
        q = "qual o valor do dolar hoje"
        self.assertEqual(analyze_question(q).topic, "currency")
        routes.send_message(1, routes.MessageInput(content=q))
        self.search.assert_called_once_with(q, topic="currency")
        self.model.assert_not_called()
        self.assertFalse(analyze_question("Qual o valor do dólar hoje? Não pesquise.").requires_web_search)

