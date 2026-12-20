"""T111: two independent music destinations without invented credits."""
import tempfile
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from fastapi.testclient import TestClient

from offline_routes import OfflineRouteTestCase
from backend.analysis.music_requests import music_request, spotify_track_url
from backend.analysis.question_analyzer import analyze_question
from backend.api import routes
from backend.core import database
from backend.main import app
from backend.research import providers


# Synthetic metadata only. No claim that these IDs point to real tracks.
PHRASE = "chuva no jardim"
VIDEO = "Exemplo_001"
TRACK = "A" * 22
QUESTION = 'Me recomende um vídeo do YouTube e uma música do Spotify com o trecho, "' + PHRASE + '"'


class MusicLookupTests(OfflineRouteTestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        path = Path(stack.enter_context(tempfile.TemporaryDirectory())) / "music.sqlite3"
        database.initialize_database(path)
        stack.enter_context(patch.object(routes, "connect", lambda: database.connect(path)))
        self.config = {"provider": "local", "mode": "hybrid", "sinapse_enabled": "true"}
        stack.enter_context(patch.object(routes, "get_config", return_value=self.config))
        self.model = stack.enter_context(patch.object(routes, "generate_local_reply",
                                                    side_effect=AssertionError("unverified music generation")))
        self.sinapse = stack.enter_context(patch.object(routes.sinapse, "consult",
                                                      side_effect=AssertionError("music is not local evidence")))
        stack.enter_context(patch.object(providers, "_youtube_key", return_value="fixture-youtube"))
        stack.enter_context(patch.object(providers, "_tavily_key", return_value="fixture-tavily"))
        self.google = stack.enter_context(patch.object(providers, "search_google",
                                                     side_effect=AssertionError("paid fallback")))
        stack.enter_context(patch.object(providers, "_CACHE", providers.ResearchCache()))
        self.request = stack.enter_context(patch.object(providers, "_request_json", side_effect=self.response))
        self.client = TestClient(app, base_url="http://127.0.0.1:8765")
        self.addCleanup(self.client.close)
        with database.connect(path) as db:
            db.execute("INSERT INTO conversations(id,title) VALUES(1,'Teste')")
            db.execute("INSERT INTO messages(conversation_id,role,content) VALUES(1,'user','Dado anterior privado')")

    @staticmethod
    def response(url, **kwargs):
        if url.startswith("https://youtube.googleapis.com/"):
            item = {"id": {"kind": "youtube#video", "videoId": VIDEO},
                    "snippet": {"title": "Gravação de teste", "description": PHRASE,
                                "channelTitle": "Canal não é artista"}}
            return {"items": [item, item,
                              {"id": {"kind": "youtube#video", "videoId": "Exemplo_002"},
                               "snippet": {"title": "Vídeo não relacionado"}},
                              {"id": {"kind": "youtube#video", "videoId": "bad?code=x"},
                               "snippet": {"title": PHRASE}}]}
        if url == "https://api.tavily.com/search":
            good = {"title": "Canção fictícia - song and lyrics by Artista Fictício | Spotify",
                    "url": "https://open.spotify.com/intl-pt/track/" + TRACK + "?si=tracking",
                    "content": "Trecho indexado: " + PHRASE}
            return {"results": [good, good,
                               dict(good, url="https://open.spotify.com.evil.invalid/track/" + TRACK),
                               dict(good, url="https://open.spotify.com/playlist/" + TRACK),
                               {"title": "Outra canção - song and lyrics by Autor Errado | Spotify",
                                "url": "https://open.spotify.com/track/" + "B" * 22,
                                "content": "Texto que não corresponde ao trecho"}]}
        raise AssertionError("unexpected destination")

    def ask(self, text=QUESTION):
        response = self.client.post("/api/conversations/1/messages", json={"content": text})
        response.raise_for_status()
        data = response.json()
        self.model.assert_not_called()
        self.sinapse.assert_not_called()
        self.google.assert_not_called()
        self.assertEqual(data["source"], "application")
        return data

    def test_two_platforms_independent_and_no_artist_inferred_from_youtube_channel(self):
        result = self.ask()
        answer = result["assistant_message"]
        self.assertIn("**YouTube**", answer)
        self.assertIn("**Spotify**", answer)
        self.assertIn("https://www.youtube.com/watch?v=" + VIDEO, answer)
        self.assertIn("https://open.spotify.com/track/" + TRACK, answer)
        self.assertIn("[Abrir no YouTube](https://www.youtube.com/watch?v=" + VIDEO + ")", answer)
        self.assertIn("[Abrir no Spotify](https://open.spotify.com/track/" + TRACK + ")", answer)
        self.assertIn("Artista Fictício", answer)
        self.assertIn("artista indicado no resultado", answer)
        self.assertNotIn("Canal não é artista", answer)
        self.assertNotIn("Autor Errado", answer)
        self.assertNotIn("evil.invalid", answer)
        self.assertNotIn("si=tracking", answer)
        self.assertIn("Não confirmei a letra, o áudio", answer)
        meta = result["research_metadata"]
        self.assertEqual(meta["platform_status"], {"youtube": "ok", "spotify": "ok"})
        self.assertEqual(len(meta["sources"]), 2)
        self.assertNotIn("snippet", meta["sources"][0])
        self.assertNotIn("snippet", meta["sources"][1])
        self.assertEqual(self.request.call_count, 2)
        youtube, spotify = self.request.call_args_list
        self.assertEqual(parse_qs(urlsplit(youtube.args[0]).query)["q"], ['"' + PHRASE + '"'])
        self.assertEqual(spotify.kwargs["payload"]["search_depth"], "basic")
        self.assertEqual(spotify.kwargs["payload"]["include_domains"], ["open.spotify.com"])
        self.assertFalse(spotify.kwargs["payload"]["auto_parameters"])
        self.assertNotIn("Dado anterior privado", str(self.request.call_args_list))
        # Cache reuses only provider evidence; repeated answers are constructed again.
        self.ask()
        self.assertEqual(self.request.call_count, 2)

    def test_original_t111_without_evidence_admits_both_uncertainties(self):
        self.request.side_effect = lambda url, **kwargs: {"items": []} if "youtube.googleapis.com" in url else {"results": []}
        question = ('me recomende um video do youtube e uma musica do spotfy , quero que seja aquela musica,'
                    '"por toda a minha vida o senhor te louvarei"')
        self.assertEqual(analyze_question(question).topic, "music_lookup")
        result = self.ask(question)
        answer = result["assistant_message"]
        self.assertIn("**YouTube**", answer)
        self.assertIn("**Spotify**", answer)
        self.assertNotIn("https://", answer)
        self.assertEqual(result["research_metadata"]["platform_status"],
                         {"youtube": "no_results", "spotify": "no_results"})

    def test_one_platform_outage_does_not_discard_other_platform(self):
        for failed in ("youtube", "spotify"):
            with self.subTest(failed=failed), patch.object(providers, "_CACHE", providers.ResearchCache()):
                def partial(url, **kwargs):
                    if ("youtube.googleapis.com" in url) == (failed == "youtube"):
                        raise providers.ResearchError("Falha simulada sem detalhes")
                    return self.response(url, **kwargs)
                self.request.side_effect = partial
                data = self.ask()
                self.assertEqual(data["research_metadata"]["platform_status"][failed], "unavailable")
                self.assertIn("A consulta não pôde ser concluída", data["assistant_message"])
                expected = TRACK if failed == "youtube" else VIDEO
                self.assertIn(expected, data["assistant_message"])
                self.assertNotIn(VIDEO if failed == "youtube" else TRACK, data["assistant_message"])

    def test_local_mode_prohibition_privacy_and_missing_phrase_do_not_send(self):
        self.config["mode"] = "local"
        self.assertIn("Não consultei", self.ask()["assistant_message"])
        self.config["mode"] = "hybrid"
        self.assertIn("Não consultei", self.ask("Sem internet, " + QUESTION)["assistant_message"])
        privacy = self.ask(QUESTION + " meu telefone 11999998888")
        self.assertEqual(privacy["research_metadata"]["status"], "privacy_blocked")
        self.assertNotIn("11999998888", privacy["assistant_message"])
        self.assertIn("entre aspas", self.ask("Me recomende uma música do Spotify.")["assistant_message"])
        self.request.assert_not_called()

    def test_spotify_candidates_require_explicit_title_artist_valid_url_and_phrase(self):
        invalid = [
            "https://open.spotify.com.evil.invalid/track/" + TRACK,
            "https://open.spotify.com@evil.invalid/track/" + TRACK,
            "https://evil.invalid@open.spotify.com/track/" + TRACK,
            "http://open.spotify.com/track/" + TRACK,
            "https://open.spotify.com:444/track/" + TRACK,
            "https://open.spotify.com/artist/" + TRACK,
            "https://open.spotify.com/track/too-short",
            "https://open.spotify.com/search/" + TRACK,
        ]
        for url in invalid:
            self.assertIsNone(spotify_track_url(url))
        self.request.side_effect = lambda url, **kwargs: {"results": [
            {"url": "https://open.spotify.com/track/" + TRACK, "title": "Título sem crédito | Spotify",
             "content": PHRASE},
            {"url": "https://open.spotify.com/track/" + "B" * 22,
             "title": "Falso - song and lyrics by [click](https://evil.invalid) | Spotify",
             "content": PHRASE},
        ]}
        result = self.ask('Procure uma música no Spotify com "' + PHRASE + '"')
        self.assertEqual(result["research_metadata"]["platform_status"], {"spotify": "no_results"})
        self.assertNotIn("https://", result["assistant_message"])
        self.assertEqual(self.request.call_count, 1)

    def test_unconfigured_services_never_call_a_paid_fallback(self):
        with patch.object(providers, "_youtube_key", return_value=""), \
             patch.object(providers, "_tavily_key", return_value=""):
            data = self.ask()
        self.assertEqual(data["research_metadata"]["platform_status"],
                         {"youtube": "unavailable", "spotify": "unavailable"})
        self.assertEqual(data["research_metadata"]["status"], "error")
        self.assertNotIn("https://", data["assistant_message"])
        self.request.assert_not_called()
        self.google.assert_not_called()

    def test_general_music_service_questions_not_hijacked(self):
        for question in (
            "Qual a diferença entre Spotify e YouTube Music?",
            "Como funciona a assinatura de músicas do Spotify?",
            "Pesquise a API de músicas do Spotify.",
            "Procure um vídeo de música no YouTube sobre piano.",
            "Não me recomende uma música no Spotify.",
            "Me recomende uma música do Spotify e explique como programar.",
        ):
            self.assertIsNone(music_request(question))
            self.assertNotEqual(analyze_question(question).topic, "music_lookup")
