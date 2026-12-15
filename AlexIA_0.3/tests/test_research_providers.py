import json
import os
import unittest
from io import BytesIO
from urllib.error import HTTPError
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from backend.research import providers


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def read(self):
        return json.dumps(self.payload, ensure_ascii=False).encode("utf-8")


class ResearchProviderTests(unittest.TestCase):
    def setUp(self):
        providers._CACHE.clear()
        self.env = patch.dict(os.environ, {}, clear=True)
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_private_data_is_detected_without_blocking_generic_cpf_questions(self):
        self.assertTrue(providers.query_contains_personal_data(
            "Meu CPF é 123.456.789-09"
        ))
        self.assertTrue(providers.query_contains_personal_data(
            "Meu e-mail é alex@example.com"
        ))
        self.assertFalse(providers.query_contains_personal_data(
            "Explique o que significa CPF."
        ))

    def test_youtube_search_uses_official_channel_filter_and_official_link(self):
        payload = {
            "items": [{
                "id": {"kind": "youtube#channel", "channelId": "UC123ABC"},
                "snippet": {
                    "title": "Curso em Vídeo",
                    "description": "Canal de ensino de tecnologia e programação.",
                },
            }]
        }
        with patch.object(providers, "_youtube_key", return_value="fake-key"), \
             patch.object(providers.urllib.request, "urlopen", return_value=FakeResponse(payload)) as mocked:
            result = providers.search_youtube_channels(
                "Você conhece o canal Curso em Vídeo?"
            )

        self.assertEqual(result.provider, "YouTube Data API")
        self.assertEqual(len(result.sources), 1)
        self.assertEqual(
            result.sources[0]["url"],
            "https://www.youtube.com/channel/UC123ABC",
        )
        request = mocked.call_args.args[0]
        query = parse_qs(urlparse(request.full_url).query)
        self.assertEqual(query["type"], ["channel"])
        self.assertEqual(query["q"], ["Curso em Vídeo"])
        self.assertNotIn("fake-key", json.dumps(result.metadata()))

    def test_youtube_results_do_not_guess_creator_identity(self):
        payload = {
            "items": [{
                "id": {"channelId": "UC123"},
                "snippet": {
                    "title": "Canal Exemplo",
                    "description": "Conteúdo sobre programação.",
                },
            }]
        }
        with patch.object(providers, "_youtube_key", return_value="fake-key"), \
             patch.object(providers.urllib.request, "urlopen", return_value=FakeResponse(payload)):
            result = providers.search_youtube_channels("Canal Exemplo")
        self.assertNotIn("creator", result.sources[0])
        self.assertIn("não confirmam", result.summary)

    def test_google_search_reads_grounding_sources_queries_and_suggestions(self):
        payload = {
            "status": "completed",
            "steps": [
                {
                    "type": "google_search_call",
                    "arguments": {"queries": ["Python official documentation"]},
                },
                {
                    "type": "google_search_result",
                    "result": [{
                        "title": "Python documentation",
                        "uri": "https://docs.python.org/3/",
                        "snippet": "Official Python documentation.",
                        "search_suggestions": "<div>Google Search suggestions</div>",
                    }],
                },
                {
                    "type": "model_output",
                    "content": [{
                        "text": "A documentação oficial descreve Python.",
                        "annotations": [{
                            "type": "url_citation",
                            "url_citation": {
                                "title": "Python documentation",
                                "url": "https://docs.python.org/3/",
                            },
                        }],
                    }],
                },
            ],
        }
        with patch.object(providers, "_gemini_key", return_value="fake-key"), \
             patch.object(providers, "_gemini_search_enabled", return_value=True), \
             patch.object(providers.urllib.request, "urlopen", return_value=FakeResponse(payload)) as mocked:
            result = providers.search_google("Pesquise no Google sobre Python.")

        self.assertEqual(result.provider, "Google Search (Gemini Grounding)")
        self.assertTrue(result.sources)
        self.assertEqual(result.sources[0]["url"], "https://docs.python.org/3/")
        self.assertIn("Python official documentation", result.search_queries)
        self.assertEqual(
            result.search_suggestions_html,
            "<div>Google Search suggestions</div>",
        )
        request = mocked.call_args.args[0]
        self.assertTrue(request.full_url.endswith("/v1beta/interactions"))
        body = json.loads(request.data.decode("utf-8"))
        self.assertEqual(body["tools"], [{"type": "google_search"}])
        self.assertEqual(request.get_header("Api-revision"), "2026-05-20")
        self.assertNotIn("fake-key", json.dumps(result.metadata()))

    def test_google_parser_rejects_non_https_source_links(self):
        payload = {
            "steps": [{
                "type": "google_search_result",
                "result": [
                    {"title": "HTTP", "uri": "http://example.com"},
                    {"title": "Invalid", "uri": "javascript:alert(1)"},
                    {"title": "HTTPS", "uri": "https://example.com/page"},
                ],
            }]
        }
        result = providers._extract_google_result(payload, "consulta")
        self.assertEqual(len(result.sources), 1)
        self.assertEqual(result.sources[0]["url"], "https://example.com/page")

    def test_personal_query_is_blocked_before_external_request(self):
        with patch.object(providers, "_youtube_key", return_value="fake-key"), \
             patch.object(providers, "_gemini_key", return_value="fake-key"), \
             patch.object(providers.urllib.request, "urlopen") as mocked:
            context, metadata = providers.execute_research(
                "Pesquise meu CPF 123.456.789-09",
                topic="general",
            )
        mocked.assert_not_called()
        self.assertEqual(metadata["status"], "privacy_blocked")
        self.assertIn("bloqueada", context.casefold())

    def test_explicit_authorization_allows_a_sensitive_query_to_reach_provider(self):
        payload = {"items": [{
            "id": {"channelId": "UC789"},
            "snippet": {"title": "Canal de teste", "description": "Descrição"},
        }]}
        with patch.object(providers, "_youtube_key", return_value="fake-key"), \
             patch.object(providers.urllib.request, "urlopen", return_value=FakeResponse(payload)) as mocked:
            _, metadata = providers.execute_research(
                "AUTORIZO PESQUISA EXTERNA: Pesquise sobre meu CPF 123.456.789-09",
                topic="youtube_channel",
            )
        mocked.assert_called_once()
        self.assertEqual(metadata["status"], "ok")
        query = parse_qs(urlparse(mocked.call_args.args[0].full_url).query)
        self.assertIn("meu CPF", query["q"][0])

    def test_google_search_is_disabled_by_default_even_when_key_exists(self):
        with patch.object(providers, "_gemini_key", return_value="fake-key"), \
             patch.object(providers, "_gemini_search_enabled", return_value=False), \
             patch.object(providers.urllib.request, "urlopen") as mocked:
            context, metadata = providers.execute_research(
                "Pesquise no Google sobre Python.",
                topic="general",
            )

        mocked.assert_not_called()
        self.assertEqual(metadata["status"], "disabled")
        self.assertIn("não foi concluída", context)
        self.assertIn("desativada", metadata["notice"])

    def test_missing_google_key_is_reported_without_failing_local_response(self):
        with patch.object(providers, "_gemini_key", return_value=""):
            context, metadata = providers.execute_research(
                "Pesquise no Google sobre Python",
                topic="general",
            )
        self.assertEqual(metadata["status"], "not_configured")
        self.assertIn("não foi concluída", context)

    def test_research_status_never_exposes_credential_values(self):
        with patch.object(providers, "_load_dotenv"), \
             patch.dict(os.environ, {
                 "GEMINI_API_KEY": "gemini-secret",
                 "YOUTUBE_API_KEY": "youtube-secret",
                 "GEMINI_SEARCH_ENABLED": "true",
             }, clear=True):
            status = providers.get_research_status()
        serialized = json.dumps(status)
        self.assertTrue(status["google_search_configured"])
        self.assertTrue(status["google_search_enabled"])
        self.assertTrue(status["youtube_api_configured"])
        self.assertNotIn("gemini-secret", serialized)
        self.assertNotIn("youtube-secret", serialized)
        self.assertFalse(status["credential_values_exposed"])

    def test_http_quota_error_is_returned_without_provider_response_body(self):
        error = HTTPError(
            "https://example.invalid",
            429,
            "Too Many Requests",
            {},
            BytesIO(b"private provider details"),
        )
        with patch.object(
            providers.urllib.request,
            "urlopen",
            side_effect=error,
        ):
            with self.assertRaisesRegex(
                providers.ResearchError,
                "cota ou o limite",
            ):
                providers._request_json("https://example.invalid")


    def test_youtube_api_failure_falls_back_to_google_search(self):
        fallback = providers.ResearchResult(
            provider="Google Search (Gemini Grounding)",
            query="site:youtube.com Curso em Vídeo canal oficial",
            summary="Resultado oficial encontrado.",
            sources=({
                "title": "Curso em Vídeo",
                "url": "https://www.youtube.com/channel/UC123",
                "domain": "youtube.com",
                "snippet": "Canal de ensino.",
                "kind": "web",
            },),
        )
        with patch.object(providers, "_youtube_key", return_value="youtube-key"), \
             patch.object(providers, "_gemini_key", return_value="gemini-key"), \
             patch.object(
                 providers,
                 "search_youtube_channels",
                 side_effect=providers.ResearchError("Chave do YouTube recusada."),
             ) as youtube_search, \
             patch.object(
                 providers,
                 "_gemini_search_enabled",
                 return_value=True,
             ), \
             patch.object(
                 providers,
                 "search_google",
                 return_value=fallback,
             ) as google_search:
            context, metadata = providers.execute_research(
                "Você conhece o canal Curso em Vídeo?",
                topic="youtube_channel",
            )

        youtube_search.assert_called_once()
        google_search.assert_called_once()
        self.assertIn("site:youtube.com", google_search.call_args.args[0])
        self.assertEqual(metadata["status"], "ok")
        self.assertIn("Curso em Vídeo", context)


if __name__ == "__main__":
    unittest.main()
