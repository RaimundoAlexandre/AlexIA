import json
import os
import urllib.error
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

    def test_cache_separates_tavily_topics_and_bypasses_current_results(self):
        result = providers.ResearchResult(
            "Tavily Search", "Python", "", sources=({"url": "https://example.org/"},)
        )
        with (patch.object(providers, "_tavily_key", return_value="test"),
              patch.object(providers, "_request_json", return_value={}) as request,
              patch.object(providers, "_extract_tavily_result", return_value=result)):
            for topic in ("general", "general", "programming", "programming",
                          "currency", "currency", "current_information", "current_information"):
                providers.search_tavily("Python", topic=topic)
        self.assertEqual(request.call_count, 6)
        self.assertEqual(len(providers._CACHE), 2)

    def test_authorized_research_bypasses_existing_cache_and_does_not_store(self):
        result = providers.ResearchResult(
            "Tavily Search", "Python", "", sources=({"url": "https://example.org/"},)
        )
        with (patch.object(providers, "_tavily_key", return_value="test"),
              patch.object(providers, "_request_json", return_value={}) as request,
              patch.object(providers, "_extract_tavily_result", return_value=result)):
            providers.search_tavily("Python")
            providers.search_tavily("AUTORIZO PESQUISA EXTERNA: Python")
            providers.search_tavily("AUTORIZO PESQUISA EXTERNA: consulta privada")
            cached = providers.search_tavily("Python")
        self.assertEqual(request.call_count, 3)
        self.assertEqual(len(providers._CACHE), 1)
        self.assertEqual(cached.cache_status, "cache")

    def test_empty_tavily_result_does_not_prevent_new_attempt(self):
        result = providers.ResearchResult("Tavily Search", "Python", "")
        with (patch.object(providers, "_tavily_key", return_value="test"),
              patch.object(providers, "_request_json", return_value={}) as request,
              patch.object(providers, "_extract_tavily_result", return_value=result)):
            providers.search_tavily("Python")
            providers.search_tavily("Python")
        self.assertEqual(request.call_count, 2)
        self.assertEqual(len(providers._CACHE), 0)

    def test_google_cache_distinguishes_model_and_bypasses_current_topic(self):
        result = providers.ResearchResult(
            "Google Search (Gemini Grounding)", "Python", "", sources=({"url": "https://example.org/"},)
        )
        with (patch.object(providers, "_gemini_key", return_value="test"),
              patch.object(providers, "_gemini_search_enabled", return_value=True),
              patch.object(providers, "_request_json", return_value={}) as request,
              patch.object(providers, "_extract_google_result", return_value=result)):
            with patch.dict(os.environ, {"GEMINI_SEARCH_MODEL": "model-a"}):
                providers.search_google("Python")
                providers.search_google("Python")
            with patch.dict(os.environ, {"GEMINI_SEARCH_MODEL": "model-b"}):
                providers.search_google("Python")
                providers.search_google("Python", topic="current_information")
                providers.search_google("Python", topic="current_information")
        self.assertEqual(request.call_count, 4)
        self.assertEqual(len(providers._CACHE), 2)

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

    def test_youtube_handle_url_uses_direct_channels_list_lookup(self):
        channel_payload = {
            "items": [{
                "id": "UC1234567890123456789012",
                "snippet": {
                    "title": "Alexandre Galdino",
                    "description": "Canal pessoal com conteúdos variados.",
                    "customUrl": "@alexandregaldino5508",
                },
            }]
        }
        with (
            patch.object(providers, "_youtube_key", return_value="fake-key"),
            patch.object(
                providers,
                "_youtube_channel_page_verification",
                side_effect=AssertionError("A consulta direta não deve fazer uma busca adicional."),
            ),
            patch.object(
                providers.urllib.request,
                "urlopen",
                return_value=FakeResponse(channel_payload),
            ) as mocked,
        ):
            result = providers.search_youtube_channels(
                "Você conhece o canal https://www.youtube.com/@alexandregaldino5508/?"
            )

        self.assertEqual(result.query, "@alexandregaldino5508")
        self.assertEqual(len(result.sources), 1)
        self.assertEqual(result.sources[0]["title"], "Alexandre Galdino")
        self.assertEqual(
            result.sources[0]["url"],
            "https://www.youtube.com/@alexandregaldino5508",
        )
        self.assertEqual(result.sources[0]["handle"], "@alexandregaldino5508")
        self.assertEqual(result.sources[0]["validation_status"], "confirmed_by_channels_list")
        self.assertEqual(mocked.call_count, 1)

        request = mocked.call_args.args[0]
        params = parse_qs(urlparse(request.full_url).query)
        self.assertEqual(urlparse(request.full_url).path, "/youtube/v3/channels")
        self.assertEqual(params["forHandle"], ["@alexandregaldino5508"])
        self.assertNotIn("q", params)
        self.assertNotIn("type", params)

        validation = result.metadata()["validation"]
        self.assertEqual(validation["method"], "channels.list direct")
        self.assertTrue(validation["channel_resource_confirmed"])
        self.assertFalse(validation["official_identity_confirmed"])
        self.assertFalse(validation["verification_badge_checked_on_public_page"])

    def test_youtube_bare_handle_uses_direct_channels_list_lookup(self):
        channel_payload = {
            "items": [{
                "id": "UC1234567890123456789012",
                "snippet": {
                    "title": "Canal Alexandre",
                    "description": "Descrição pública do canal.",
                    "customUrl": "@alexandregaldino5508",
                },
            }]
        }
        with (
            patch.object(providers, "_youtube_key", return_value="fake-key"),
            patch.object(
                providers.urllib.request,
                "urlopen",
                return_value=FakeResponse(channel_payload),
            ) as mocked,
        ):
            result = providers.search_youtube_channels(
                "Você conhece o canal @alexandregaldino5508?"
            )

        self.assertEqual(result.query, "@alexandregaldino5508")
        self.assertEqual(len(result.sources), 1)
        self.assertEqual(mocked.call_count, 1)
        params = parse_qs(urlparse(mocked.call_args.args[0].full_url).query)
        self.assertEqual(params["forHandle"], ["@alexandregaldino5508"])

    def test_youtube_channel_id_url_uses_direct_id_lookup(self):
        channel_id = "UC1234567890123456789012"
        channel_payload = {
            "items": [{
                "id": channel_id,
                "snippet": {
                    "title": "Canal pelo ID",
                    "description": "Metadados retornados pelo ID.",
                },
            }]
        }
        with (
            patch.object(providers, "_youtube_key", return_value="fake-key"),
            patch.object(
                providers.urllib.request,
                "urlopen",
                return_value=FakeResponse(channel_payload),
            ) as mocked,
        ):
            result = providers.search_youtube_channels(
                f"https://www.youtube.com/channel/{channel_id}"
            )

        self.assertEqual(result.query, channel_id)
        self.assertEqual(len(result.sources), 1)
        params = parse_qs(urlparse(mocked.call_args.args[0].full_url).query)
        self.assertEqual(params["id"], [channel_id])
        self.assertNotIn("forHandle", params)

    def test_youtube_locator_does_not_treat_video_urls_or_email_addresses_as_channels(self):
        self.assertIsNone(
            providers._extract_youtube_channel_locator(
                "https://www.youtube.com/watch?v=video123"
            )
        )
        self.assertIsNone(
            providers._extract_youtube_channel_locator(
                "contato@example.com"
            )
        )
        self.assertIsNone(
            providers._extract_youtube_channel_locator(
                "https://youtube.com.evil.example/@canalvalido"
            )
        )

    def test_direct_locator_checks_the_whole_host_and_not_a_url_substring(self):
        for text in ("https://notyoutube.com/@Canal_001", "notyoutube.com/@Canal_001",
                     "https://outra.example/youtube.com/@Canal_001",
                     "https://outra.example/?next=https://youtube.com/@Canal_001",
                     "https://usuario@youtube.com/@Canal_001",
                     "https://canal.youtube.com/@Canal_001", "ftp://youtube.com/@Canal_001"):
            with self.subTest(text=text):
                self.assertIsNone(providers._extract_youtube_channel_locator(text))
        for text in ("Canal (youtube.com/@Canal_001).", "https://m.youtube.com/@Canal_001/videos",
                     "www.youtube.com/@Canal_001", "Conhece @Canal_001?"):
            with self.subTest(text=text):
                self.assertEqual(providers._extract_youtube_channel_locator(text)["value"], "@Canal_001")

    def test_youtube_search_confirms_channel_id_and_returns_public_metadata(self):
        search_payload = {
            "items": [{
                "id": {"kind": "youtube#channel", "channelId": "UC123ABC"},
                "snippet": {
                    "title": "Curso em Vídeo",
                    "description": "Descrição inicial da busca.",
                },
            }]
        }
        channel_payload = {
            "items": [{
                "id": "UC123ABC",
                "snippet": {
                    "title": "Curso em Vídeo",
                    "description": "Canal de ensino de tecnologia e programação.",
                    "customUrl": "@cursoemvideo",
                    "publishedAt": "2013-05-10T12:00:00Z",
                    "country": "BR",
                },
            }]
        }
        with patch.object(providers, "_youtube_key", return_value="fake-key"), \
             patch.object(providers, "_youtube_channel_page_verification", return_value=True), \
             patch.object(
                 providers.urllib.request, "urlopen",
                 side_effect=[
                     FakeResponse(search_payload),
                     FakeResponse(channel_payload),
                 ],
            ) as mocked:
            result = providers.search_youtube_channels(
                "Você conhece o canal Curso em Vídeo?"
            )

        self.assertEqual(result.provider, "YouTube Data API")
        self.assertEqual(len(result.sources), 1)
        source = result.sources[0]
        self.assertEqual(source["title"], "Curso em Vídeo")
        self.assertEqual(
            source["url"],
            "https://www.youtube.com/@cursoemvideo",
        )
        self.assertEqual(source["handle"], "@cursoemvideo")
        self.assertEqual(source["verification_status"], "verified")
        self.assertEqual(source["official_status"], "confirmed")
        self.assertEqual(source["published_at"], "2013-05-10T12:00:00Z")
        self.assertEqual(source["validation_status"], "confirmed_by_channels_list")
        self.assertEqual(len(mocked.call_args_list), 2)

        search_request = mocked.call_args_list[0].args[0]
        search_query = parse_qs(urlparse(search_request.full_url).query)
        self.assertEqual(urlparse(search_request.full_url).path, "/youtube/v3/search")
        self.assertEqual(search_query["type"], ["channel"])
        self.assertEqual(search_query["q"], ["Curso em Vídeo"])

        detail_request = mocked.call_args_list[1].args[0]
        detail_query = parse_qs(urlparse(detail_request.full_url).query)
        self.assertEqual(urlparse(detail_request.full_url).path, "/youtube/v3/channels")
        self.assertEqual(detail_query["part"], ["snippet"])
        self.assertEqual(detail_query["id"], ["UC123ABC"])

        validation = result.metadata()["validation"]
        self.assertTrue(validation["channel_resource_confirmed"])
        self.assertEqual(validation["validated_count"], 1)
        self.assertTrue(validation["official_identity_confirmed"])
        self.assertFalse(validation["verification_badge_exposed_by_api"])
        self.assertTrue(validation["verification_badge_checked_on_public_page"])
        self.assertNotIn("fake-key", json.dumps(result.metadata()))

    def test_youtube_exact_title_match_filters_unrelated_candidates(self):
        search_payload = {
            "items": [
                {
                    "id": {"channelId": "UCEXACT"},
                    "snippet": {
                        "title": "Curso em Vídeo",
                        "description": "Descrição da busca.",
                    },
                },
                {
                    "id": {"channelId": "UCGRAMMAR"},
                    "snippet": {
                        "title": "GramáticaEmVídeo - Prof. Fábio Alves",
                        "description": "Conteúdo de gramática.",
                    },
                },
                {
                    "id": {"channelId": "UCCUTS"},
                    "snippet": {
                        "title": "CursoemVideo Cortes",
                        "description": "Cortes de outro canal.",
                    },
                },
            ]
        }
        channel_payload = {
            "items": [
                {
                    "id": "UCEXACT",
                    "snippet": {
                        "title": "Curso em Vídeo",
                        "description": "Cursos de programação e tecnologia.",
                    },
                },
                {
                    "id": "UCGRAMMAR",
                    "snippet": {
                        "title": "GramáticaEmVídeo - Prof. Fábio Alves",
                        "description": "Conteúdo de gramática.",
                    },
                },
                {
                    "id": "UCCUTS",
                    "snippet": {
                        "title": "CursoemVideo Cortes",
                        "description": "Cortes de outro canal.",
                    },
                },
            ]
        }
        with patch.object(
            providers, "_youtube_key", return_value="fake-key"
        ), patch.object(
            providers, "_youtube_channel_page_verification", return_value=None
        ), patch.object(
            providers.urllib.request, "urlopen",
            side_effect=[
                FakeResponse(search_payload),
                FakeResponse(channel_payload),
            ],
        ):
            result = providers.search_youtube_channels("Curso em Vídeo")

        self.assertEqual(len(result.sources), 1)
        self.assertEqual(result.sources[0]["title"], "Curso em Vídeo")
        self.assertEqual(
            result.sources[0]["url"],
            "https://www.youtube.com/channel/UCEXACT",
        )
        self.assertEqual(result.sources[0]["validation_status"], "confirmed_by_channels_list")
        self.assertIn("título corresponde exatamente", result.summary)
        self.assertIn("não foi possível confirmar um selo", result.summary)
        self.assertEqual(result.metadata()["validation"]["candidate_count"], 3)
        self.assertEqual(result.metadata()["validation"]["validated_count"], 3)

    def test_youtube_results_do_not_claim_official_identity(self):
        search_payload = {
            "items": [{
                "id": {"channelId": "UC123"},
                "snippet": {
                    "title": "Canal Exemplo",
                    "description": "Descrição inicial.",
                },
            }]
        }
        channel_payload = {
            "items": [{
                "id": "UC123",
                "snippet": {
                    "title": "Canal Exemplo",
                    "description": "Conteúdo sobre programação.",
                },
            }]
        }
        with patch.object(providers, "_youtube_key", return_value="fake-key"), \
             patch.object(providers, "_youtube_channel_page_verification", return_value=None), \
             patch.object(
                 providers.urllib.request, "urlopen",
                 side_effect=[
                     FakeResponse(search_payload),
                     FakeResponse(channel_payload),
                 ],
            ):
            result = providers.search_youtube_channels("Canal Exemplo")
        self.assertNotIn("creator", result.sources[0])
        self.assertEqual(result.sources[0]["official_status"], "not_confirmed")
        self.assertFalse(result.metadata()["validation"]["official_identity_confirmed"])
        self.assertIn("não foi possível confirmar", result.summary)

    def test_youtube_channel_details_failure_keeps_candidates_unverified(self):
        search_payload = {
            "items": [{
                "id": {"channelId": "UC123"},
                "snippet": {
                    "title": "Canal Exemplo",
                    "description": "Descrição da busca.",
                },
            }]
        }
        with patch.object(providers, "_youtube_key", return_value="fake-key"), \
             patch.object(
                 providers.urllib.request, "urlopen",
                 side_effect=[
                     FakeResponse(search_payload),
                     urllib.error.URLError("offline"),
                 ],
            ):
            result = providers.search_youtube_channels("Canal Exemplo")

        self.assertEqual(len(result.sources), 1)
        self.assertEqual(result.sources[0]["validation_status"], "not_completed")
        self.assertEqual(result.metadata()["validation"]["status"], "lookup_failed")
        self.assertFalse(result.metadata()["validation"]["channel_resource_confirmed"])
        self.assertIn("não pôde confirmar", result.summary)

    def test_youtube_title_matching_ignores_accents_case_and_punctuation(self):
        self.assertEqual(
            providers._normalize_channel_title("  CURSO-em VÍDEO! "),
            "cursoemvideo",
        )

    def test_youtube_results_do_not_guess_creator_identity(self):
        search_payload = {
            "items": [{
                "id": {"channelId": "UC123"},
                "snippet": {
                    "title": "Canal Exemplo",
                    "description": "Descrição inicial.",
                },
            }]
        }
        channel_payload = {
            "items": [{
                "id": "UC123",
                "snippet": {
                    "title": "Canal Exemplo",
                    "description": "Conteúdo sobre programação.",
                },
            }]
        }
        with patch.object(providers, "_youtube_key", return_value="fake-key"), \
             patch.object(providers, "_youtube_channel_page_verification", return_value=None), \
             patch.object(
                 providers.urllib.request, "urlopen",
                 side_effect=[
                     FakeResponse(search_payload),
                     FakeResponse(channel_payload),
                 ],
             ):
            result = providers.search_youtube_channels("Canal Exemplo")
        self.assertNotIn("creator", result.sources[0])
        self.assertEqual(result.sources[0]["official_status"], "not_confirmed")
        self.assertFalse(result.metadata()["validation"]["official_identity_confirmed"])
        self.assertIn("não foi possível confirmar", result.summary)

    def test_youtube_page_parser_detects_legacy_verified_badge(self):
        payload = {
            "metadata": {
                "channelMetadataRenderer": {"externalId": "UC123ABC"}
            },
            "header": {
                "c4TabbedHeaderRenderer": {
                    "badges": [{
                        "metadataBadgeRenderer": {
                            "style": "BADGE_STYLE_TYPE_VERIFIED"
                        }
                    }]
                }
            },
        }
        html = "var ytInitialData = " + json.dumps(payload) + ";</script>"

        self.assertIs(
            providers._parse_youtube_channel_verification(html, "UC123ABC"),
            True,
        )

    def test_youtube_page_parser_detects_current_header_verified_badge(self):
        payload = {
            "metadata": {
                "channelMetadataRenderer": {"externalId": "UC123ABC"}
            },
            "header": {
                "pageHeaderRenderer": {
                    "content": {
                        "pageHeaderViewModel": {
                            "title": {
                                "dynamicTextViewModel": {
                                    "text": {
                                        "attachmentRuns": [{
                                            "element": {
                                                "type": {
                                                    "imageType": {
                                                        "image": {
                                                            "sources": [{
                                                                "clientResource": {
                                                                    "imageName": "CHECK_CIRCLE_FILLED"
                                                                }
                                                            }]
                                                        }
                                                    }
                                                }
                                            }
                                        }]
                                    }
                                }
                            }
                        }
                    }
                }
            },
        }
        html = "var ytInitialData = " + json.dumps(payload) + ";</script>"

        self.assertIs(
            providers._parse_youtube_channel_verification(html, "UC123ABC"),
            True,
        )

    def test_youtube_page_parser_returns_false_when_recognized_header_has_no_badge(self):
        payload = {
            "metadata": {
                "channelMetadataRenderer": {"externalId": "UC123ABC"}
            },
            "header": {"c4TabbedHeaderRenderer": {"badges": []}},
        }
        html = "var ytInitialData = " + json.dumps(payload) + ";</script>"

        self.assertIs(
            providers._parse_youtube_channel_verification(html, "UC123ABC"),
            False,
        )

    def test_youtube_page_parser_fails_closed_for_mismatched_channel_id(self):
        payload = {
            "metadata": {
                "channelMetadataRenderer": {"externalId": "UCSOMEONEELSE"}
            },
            "header": {
                "c4TabbedHeaderRenderer": {
                    "badges": [{
                        "metadataBadgeRenderer": {
                            "style": "BADGE_STYLE_TYPE_VERIFIED"
                        }
                    }]
                }
            },
        }
        html = "var ytInitialData = " + json.dumps(payload) + ";</script>"

        self.assertIsNone(
            providers._parse_youtube_channel_verification(html, "UC123ABC")
        )

    def test_youtube_page_parser_checks_current_header_after_empty_legacy_badges(self):
        title = {
            "dynamicTextViewModel": {
                "text": {
                    "attachmentRuns": [{
                        "element": {
                            "type": {
                                "imageType": {
                                    "image": {
                                        "sources": [{
                                            "clientResource": {
                                                "imageName": "CHECK_CIRCLE_FILLED"
                                            }
                                        }]
                                    }
                                }
                            }
                        }
                    }]
                }
            }
        }
        payload = {
            "metadata": {
                "channelMetadataRenderer": {"externalId": "UC123ABC"}
            },
            "header": {
                "c4TabbedHeaderRenderer": {"badges": []},
                "pageHeaderRenderer": {
                    "content": {
                        "pageHeaderViewModel": {"title": title}
                    }
                },
            },
        }
        html = "var ytInitialData = " + json.dumps(payload) + ";</script>"

        self.assertIs(
            providers._parse_youtube_channel_verification(html, "UC123ABC"),
            True,
        )

    def test_youtube_channel_page_verification_fetches_public_youtube_page(self):
        payload = {
            "metadata": {
                "channelMetadataRenderer": {"externalId": "UC123ABC"}
            },
            "header": {
                "c4TabbedHeaderRenderer": {
                    "badges": [{
                        "metadataBadgeRenderer": {
                            "style": "BADGE_STYLE_TYPE_VERIFIED"
                        }
                    }]
                }
            },
        }
        html = (
            "var ytInitialData = " + json.dumps(payload) + ";</script>"
        ).encode("utf-8")

        class FakePageResponse:
            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc_value, traceback):
                return False

            def geturl(self):
                return "https://www.youtube.com/channel/UC123ABC"

            def read(self, size):
                return html[:size]

        with patch.object(
            providers.urllib.request, "urlopen", return_value=FakePageResponse()
        ) as mocked:
            result = providers._youtube_channel_page_verification("UC123ABC")

        self.assertIs(result, True)
        request = mocked.call_args.args[0]
        self.assertEqual(
            request.full_url,
            "https://www.youtube.com/channel/UC123ABC",
        )
        self.assertEqual(mocked.call_args.kwargs["timeout"], 8)

    def test_youtube_channel_page_verification_rejects_external_redirect(self):
        class FakeExternalResponse:
            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc_value, traceback):
                return False

            def geturl(self):
                return "https://example.com/channel/UC123ABC"

            def read(self, size):
                raise AssertionError("External redirects must be rejected before reading.")

        with patch.object(
            providers.urllib.request, "urlopen", return_value=FakeExternalResponse()
        ):
            self.assertIsNone(
                providers._youtube_channel_page_verification("UC123ABC")
            )

    def test_youtube_page_parser_returns_unknown_for_unrecognized_layout(self):
        self.assertIsNone(
            providers._parse_youtube_channel_verification(
                "var ytInitialData = {}; </script>",
                "UC123ABC",
            )
        )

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

    def test_general_google_query_normalization_removes_only_request_prefix(self):
        cases = (
            ("Pesquise quem foi Santos Dumont.", "quem foi Santos Dumont"),
            ("Procure informações sobre a história do Brasil.", "informações sobre a história do Brasil"),
            ("Você poderia pesquisar a história da internet?", "história da internet"),
            ("Quero que você pesquise sobre a NASA.", "NASA"),
            (
                "Pesquise a história oficial da LEGO: ano de fundação, fundador e página institucional, comparando com uma fonte independente.",
                "história oficial da LEGO: ano de fundação, fundador e página institucional, comparando com uma fonte independente",
            ),
            ("Faça uma pesquisa sobre energia solar.", "energia solar"),
            ("Pesquise no Google sobre Python.", "Python"),
            ("Por favor, busque na internet fontes sobre astronomia.", "fontes sobre astronomia"),
        )
        for question, expected in cases:
            with self.subTest(question=question):
                query, authorized = providers._prepare_query(question)
                self.assertFalse(authorized)
                self.assertEqual(query, expected)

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

    def test_tavily_extractor_reports_raw_and_unreadable_candidate_counts(self):
        result = providers._extract_tavily_result({
            "results": [
                {
                    "title": "Página válida",
                    "url": "https://example.org/lego-history",
                    "content": "A história da empresa começou em 1932.",
                },
                {
                    "title": "Página sem HTTPS",
                    "url": "http://example.org/lego-history",
                    "content": "Conteúdo que não será aceito.",
                },
                {
                    "title": "Página sem conteúdo",
                    "url": "https://example.org/empty",
                    "content": "",
                },
            ],
            "usage": {"credits": 1},
        }, "história da LEGO")

        self.assertEqual(len(result.sources), 1)
        self.assertEqual(result.raw_candidate_total, 3)
        self.assertEqual(result.unreadable_candidate_total, 2)
        self.assertEqual(result.metadata()["raw_candidate_total"], 3)

    def test_prepare_query_removes_leading_article_after_search_verb(self):
        query, authorized = providers._prepare_query(
            "Pesquise a história oficial da LEGO: ano de fundação, fundador."
        )

        self.assertFalse(authorized)
        self.assertEqual(
            query,
            "história oficial da LEGO: ano de fundação, fundador",
        )

    def test_tavily_pdf_title_that_is_only_a_url_gets_a_neutral_document_label(self):
        pdf_url = "https://k5wjimuivujmf4qkjnhqx0.mctic.gov.br/upd_blob/0002/2097.pdf"
        result = providers._extract_tavily_result({
            "results": [{
                "title": pdf_url,
                "url": pdf_url,
                "content": "Trecho histórico sobre o 14-Bis.",
            }],
            "usage": {"credits": 1},
        }, "14-Bis Santos Dumont")

        self.assertEqual(len(result.sources), 1)
        self.assertEqual(result.sources[0]["title"], "Documento PDF — mctic.gov.br")
        self.assertNotEqual(result.sources[0]["title"], pdf_url)

    def test_explicit_fresh_tavily_search_bypasses_cache(self):
        data = {"results": [{"title": "Brasil", "url": "https://pt.wikipedia.org/wiki/Brasil",
                              "content": "Brasília é a capital do Brasil."}], "usage": {"credits": 1}}
        with patch.object(providers, "_tavily_key", return_value="tavily-secret"), patch.object(
                providers.urllib.request, "urlopen", return_value=FakeResponse(data)) as request:
            query = "Qual é a capital do Brasil?"
            providers.search_tavily(query)
            self.assertEqual(providers.search_tavily(query).cache_status, "cache")
            self.assertEqual(providers.search_tavily(query, fresh=True).cache_status, "api")
            self.assertEqual(request.call_count, 2)

    def test_portuguese_wikipedia_preferred_and_api_excluded(self):
        sources = (
            {"url": "https://ja.wikipedia.org/wiki/Pele", "title": "Pelé", "snippet": "Pelé", "score": .99},
            {"url": "https://en.wikipedia.org/api/rest_v1/page/summary/Pele", "title": "Pelé",
             "snippet": "Pelé foi jogador.", "score": 1.0},
            {"url": "https://pt.wikipedia.org/wiki/Pele", "title": "Pelé", "snippet": "Pelé foi jogador.", "score": .7},
        )
        selected, _ = providers._select_research_sources(sources, "Quem foi Pelé?")
        self.assertEqual([source["url"] for source in selected], ["https://pt.wikipedia.org/wiki/Pele"])

    def test_tavily_search_uses_basic_one_credit_and_normalizes_sources(self):
        payload = {
            "query": "who was Santos Dumont",
            "results": [
                {
                    "title": "HTTP result",
                    "url": "http://example.org/not-secure",
                    "content": "This result must be rejected.",
                },
                {
                    "title": "Museu do Amanhã",
                    "url": "https://museudoamanha.org.br/santos-dumont",
                    "content": "Trecho resumido da busca.",
                    "raw_content": "# Museu do Amanhã\n\nSantos Dumont foi um pioneiro da aviação brasileira.\n\nO conteúdo completo da página foi extraído.",
                    "published_date": "2024-05-01",
                },
                {
                    "title": "Duplicate",
                    "url": "https://museudoamanha.org.br/santos-dumont",
                    "content": "Duplicated source must be ignored.",
                },
            ],
            "usage": {"credits": 1},
            "request_id": "req-tavily-123",
        }
        with patch.object(providers, "_tavily_key", return_value="tavily-secret"), \
             patch.object(
                 providers.urllib.request,
                 "urlopen",
                 return_value=FakeResponse(payload),
             ) as mocked:
            result = providers.search_tavily(
                "Pesquise quem foi Santos Dumont."
            )
            cached = providers.search_tavily(
                "Pesquise quem foi Santos Dumont."
            )

        body = json.loads(mocked.call_args.args[0].data.decode("utf-8"))
        self.assertEqual(body["country"], "brazil")
        self.assertEqual(body["language"], "pt")
        self.assertEqual(result.provider, "Tavily Search")
        self.assertEqual(result.query, "quem foi Santos Dumont")
        self.assertEqual(len(result.sources), 1)
        self.assertEqual(
            result.sources[0]["url"],
            "https://museudoamanha.org.br/santos-dumont",
        )
        self.assertIn("Trecho resumido da busca.", result.sources[0]["snippet"])
        self.assertIn("Santos Dumont foi um pioneiro da aviação brasileira.", result.sources[0]["snippet"])
        self.assertNotIn("O conteúdo completo da página foi extraído.", result.sources[0]["snippet"])
        self.assertNotIn("\n", result.sources[0]["snippet"])
        self.assertEqual(result.sources[0]["content_type"], "page")
        self.assertEqual(result.sources[0]["published_at"], "2024-05-01")
        self.assertEqual(result.metadata()["usage"], {"credits": 1})
        self.assertEqual(result.metadata()["request_id"], "req-tavily-123")
        self.assertEqual(result.metadata()["cache_status"], "api")
        self.assertEqual(cached.metadata()["cache_status"], "cache")
        self.assertEqual(cached.sources, result.sources)
        self.assertEqual(mocked.call_count, 1)

        request = mocked.call_args.args[0]
        self.assertEqual(request.full_url, "https://api.tavily.com/search")
        self.assertEqual(request.get_header("Authorization"), "Bearer tavily-secret")
        body = json.loads(request.data.decode("utf-8"))
        self.assertIn("quem foi Santos Dumont", body["query"])
        self.assertEqual(body["query"], "quem foi Santos Dumont")
        self.assertEqual(body["search_depth"], "basic")
        self.assertEqual(body["max_results"], 8)
        self.assertNotIn("chunks_per_source", body)
        self.assertFalse(body["auto_parameters"])
        self.assertFalse(body["include_answer"])
        self.assertEqual(body["include_raw_content"], "markdown")
        self.assertTrue(body["include_usage"])
        self.assertTrue(body["safe_search"])
        self.assertEqual(body["topic"], "general")
        self.assertEqual(body["language"], "pt")
        self.assertEqual(body["country"], "brazil")
        self.assertNotIn("exclude_domains", body)
        self.assertEqual(body["include_domains"], ["wikipedia.org"])
        self.assertEqual(body["include_domains_mode"], "prefer")
        self.assertNotIn("tavily-secret", json.dumps(result.metadata()))

    def test_tavily_currency_topic_uses_finance_without_domain_overrides(self):
        payload = {
            "results": [{
                "title": "Banco Central do Brasil",
                "url": "https://www.bcb.gov.br/",
                "content": "Informações oficiais sobre moedas e câmbio.",
                "score": 0.94,
            }],
            "usage": {"credits": 1},
        }
        with patch.object(providers, "_tavily_key", return_value="tavily-key"), \
             patch.object(
                 providers.urllib.request,
                 "urlopen",
                 return_value=FakeResponse(payload),
             ) as mocked:
            result = providers.search_tavily("cotação do dólar", topic="currency")

        body = json.loads(mocked.call_args.args[0].data.decode("utf-8"))
        self.assertEqual(body["topic"], "finance")
        self.assertEqual(body["max_results"], 4)
        self.assertNotIn("include_domains", body)
        self.assertNotIn("include_domains_mode", body)
        self.assertNotIn("country", body)
        self.assertEqual(result.sources[0]["score"], 0.94)

    def test_tavily_research_requests_eight_candidates_for_factual_queries(self):
        payload = {
            "results": [{"title": "Fonte", "url": "https://example.org", "content": "Conteúdo."}],
            "usage": {"credits": 1},
        }
        with patch.object(providers, "_tavily_key", return_value="tavily-key"), \
             patch.object(
                 providers.urllib.request,
                 "urlopen",
                 return_value=FakeResponse(payload),
             ) as mocked:
            providers.search_tavily(
                "Compare detalhadamente os impactos e as diferenças entre duas tecnologias."
            )
        body = json.loads(mocked.call_args.args[0].data.decode("utf-8"))
        self.assertEqual(body["max_results"], 8)

    def test_tavily_current_information_uses_news_search_topic(self):
        payload = {
            "results": [{
                "title": "Notícia",
                "url": "https://example.org/news",
                "content": "Informação recente.",
            }],
            "usage": {"credits": 1},
        }
        with patch.object(providers, "_tavily_key", return_value="tavily-key"), \
             patch.object(
                 providers.urllib.request,
                 "urlopen",
                 return_value=FakeResponse(payload),
             ) as mocked:
            providers.search_tavily("notícias atuais", topic="current_information")

        body = json.loads(mocked.call_args.args[0].data.decode("utf-8"))
        self.assertEqual(body["topic"], "news")
        self.assertEqual(body["max_results"], 4)

    def test_tavily_missing_key_fails_before_network_request(self):
        with patch.object(providers, "_tavily_key", return_value=""), \
             patch.object(providers.urllib.request, "urlopen") as mocked:
            with self.assertRaisesRegex(
                providers.ResearchError,
                "TAVILY_API_KEY",
            ):
                providers.search_tavily("Pesquise sobre Santos Dumont.")
        mocked.assert_not_called()

    def test_execute_research_prefers_tavily_over_explicitly_enabled_google(self):
        result = providers.ResearchResult(
            provider="Tavily Search",
            query="quem foi Santos Dumont",
            summary="",
            sources=(
                {
                    "title": "Agência Brasil",
                    "url": "https://agenciabrasil.ebc.com.br/santos-dumont",
                    "domain": "agenciabrasil.ebc.com.br",
                    "snippet": "Santos Dumont foi um pioneiro da aviação brasileira.",
                    "kind": "web",
                },
                {
                    "title": "Santos Dumont — Wikipédia",
                    "url": "https://pt.wikipedia.org/wiki/Santos_Dumont",
                    "domain": "pt.wikipedia.org",
                    "snippet": "Alberto Santos Dumont foi um pioneiro da aviação.",
                    "kind": "web",
                },
            ),
            search_queries=("quem foi Santos Dumont",),
            usage={"credits": 1},
            request_id="req-tavily-123",
        )
        with patch.object(providers, "_tavily_key", return_value="tavily-key"), \
             patch.object(providers, "_gemini_key", return_value="gemini-key"), \
             patch.object(providers, "_gemini_search_enabled", return_value=True), \
             patch.object(providers, "search_tavily", return_value=result) as tavily, \
             patch.object(providers, "search_google") as google:
            context, metadata = providers.execute_research(
                "Pesquise quem foi Santos Dumont.",
                topic="general",
            )

        tavily.assert_called_once_with(
            "Pesquise quem foi Santos Dumont.",
            topic="general",
        )
        google.assert_not_called()
        self.assertEqual(metadata["provider"], "Tavily Search")
        self.assertEqual(metadata["usage"], {"credits": 1})
        self.assertIn("Agência Brasil", context)
        self.assertIn("https://agenciabrasil.ebc.com.br/santos-dumont", context)

    def test_tavily_quota_exhaustion_does_not_fall_back_to_google(self):
        with patch.object(providers, "_tavily_key", return_value="tavily-key"), \
             patch.object(providers, "_gemini_key", return_value="gemini-key"), \
             patch.object(providers, "_gemini_search_enabled", return_value=True), \
             patch.object(
                 providers,
                 "search_tavily",
                 side_effect=providers.ResearchError(
                     "O limite de uso configurado na conta do serviço de pesquisa foi atingido."
                 ),
             ), \
             patch.object(providers, "search_google") as google:
            context, metadata = providers.execute_research(
                "Pesquise quem foi Santos Dumont.",
                topic="general",
            )

        google.assert_not_called()
        self.assertEqual(metadata["status"], "quota_exhausted")
        self.assertEqual(metadata["provider"], "Tavily Search")
        self.assertIn("nem invente resultados", context)

    def test_tavily_http_plan_limit_is_returned_without_provider_body(self):
        error = HTTPError(
            "https://api.tavily.com/search",
            432,
            "Usage limit",
            {},
            BytesIO(b"private tavily account details"),
        )
        with patch.object(
            providers.urllib.request,
            "urlopen",
            side_effect=error,
        ):
            with self.assertRaisesRegex(
                providers.ResearchError,
                "limite de uso configurado",
            ):
                providers._request_json("https://api.tavily.com/search")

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
        search_payload = {"items": [{
            "id": {"channelId": "UC789"},
            "snippet": {"title": "Canal de teste", "description": "Descrição"},
        }]}
        channel_payload = {"items": [{
            "id": "UC789",
            "snippet": {"title": "Canal de teste", "description": "Descrição atual"},
        }]}
        with patch.object(providers, "_youtube_key", return_value="fake-key"), \
             patch.object(
                 providers.urllib.request, "urlopen",
                 side_effect=[
                     FakeResponse(search_payload),
                     FakeResponse(channel_payload),
                 ],
             ) as mocked:
            _, metadata = providers.execute_research(
                "AUTORIZO PESQUISA EXTERNA: Pesquise sobre meu CPF 123.456.789-09",
                topic="youtube_channel",
            )
        self.assertEqual(mocked.call_count, 2)
        self.assertEqual(metadata["status"], "ok")
        query = parse_qs(urlparse(mocked.call_args_list[0].args[0].full_url).query)
        self.assertIn("meu CPF", query["q"][0])

    def test_google_search_is_disabled_by_default_even_when_key_exists(self):
        with patch.object(providers, "_tavily_key", return_value=""), \
             patch.object(providers, "_gemini_key", return_value="fake-key"), \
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
        with patch.object(providers, "_tavily_key", return_value=""), \
             patch.object(providers, "_gemini_key", return_value=""), \
             patch.object(providers, "_gemini_search_enabled", return_value=False), \
             patch.object(providers.urllib.request, "urlopen") as mocked:
            context, metadata = providers.execute_research(
                "Pesquise no Google sobre Python",
                topic="general",
            )
        mocked.assert_not_called()
        self.assertEqual(metadata["status"], "not_configured")
        self.assertIn("não foi concluída", context)

    def test_research_status_never_exposes_credential_values(self):
        with patch.object(providers, "_load_dotenv"), \
             patch.dict(os.environ, {
                 "TAVILY_API_KEY": "tavily-secret",
                 "GEMINI_API_KEY": "gemini-secret",
                 "YOUTUBE_API_KEY": "youtube-secret",
                 "GEMINI_SEARCH_ENABLED": "true",
             }, clear=True):
            status = providers.get_research_status()
        serialized = json.dumps(status)
        self.assertTrue(status["tavily_search_configured"])
        self.assertTrue(status["google_search_configured"])
        self.assertTrue(status["google_search_enabled"])
        self.assertTrue(status["youtube_api_configured"])
        self.assertNotIn("tavily-secret", serialized)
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
                "limite temporário de requisições",
            ):
                providers._request_json("https://example.invalid")


    def test_youtube_api_failure_falls_back_to_google_search(self):
        fallback = providers.ResearchResult(
            provider="Google Search (Gemini Grounding)",
            query="site:youtube.com Curso em Vídeo canal oficial",
            summary="Resultado oficial encontrado.",
            sources=({
                "title": "Curso em Vídeo",
                "url": "https://www.youtube.com/channel/UC1234567890abcdefghijkl",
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
        self.assertEqual(metadata["sources"][0]["title"], "Curso em Vídeo")
        self.assertIn("youtube.com/channel/", metadata["sources"][0]["url"])
        self.assertIn("não confirmam, por si só", context)


    def test_youtube_query_normalization_handles_common_request_phrasings(self):
        cases = (
            ("Você conhece o canal Curso em Vídeo?", "Curso em Vídeo"),
            ("Pesquise sobre o canal Curso em Vídeo.", "Curso em Vídeo"),
            ("Quem criou o canal Curso em Vídeo?", "Curso em Vídeo"),
            ("Fale um pouco sobre o canal do YouTube Curso em Vídeo.", "Curso em Vídeo"),
            ("O que você sabe sobre o canal Curso em Vídeo?", "Curso em Vídeo"),
            ("Quem é o criador do canal Curso em Vídeo?", "Curso em Vídeo"),
            ("Me conte sobre o canal Curso em Vídeo.", "Curso em Vídeo"),
            ("Me conte sobre o canal Canal Nostalgia.", "Canal Nostalgia"),
            ("Canal Nostalgia", "Canal Nostalgia"),
            (
                "Pesquise sobre o canal Curso em Vídeo e forneça o link do canal oficial, "
                "explicando brevemente seu conteúdo.",
                "Curso em Vídeo",
            ),
            (
                "Pesquise sobre o canal Manual do Mundo e explique quem são os criadores.",
                "Manual do Mundo",
            ),
            (
                "Me fale sobre o canal Ciência Todo Dia, apresentando o conteúdo principal.",
                "Ciência Todo Dia",
            ),
        )
        for question, expected in cases:
            with self.subTest(question=question):
                query, authorized = providers._prepare_query(question, youtube=True)
                self.assertFalse(authorized)
                self.assertEqual(query, expected)

    def test_youtube_fallback_accepts_only_channel_pages_and_normalizes_urls(self):
        candidates = (
            {"title": "Canal A", "url": "https://www.youtube.com/@canala/videos?view=0"},
            {"title": "Canal B", "url": "https://youtube.com/channel/UC1234567890abcdefghijkl?feature=shared"},
            {"title": "Vídeo", "url": "https://www.youtube.com/watch?v=abc123"},
            {"title": "Busca", "url": "https://www.youtube.com/results?search_query=Canal"},
            {"title": "Site falso", "url": "https://youtube.com.example.org/@canal"},
            {"title": "URL com credenciais", "url": "https://usuario@youtube.com/@canalfalso"},
            {"title": "Porta inválida", "url": "https://youtube.com:bad/@canalfalso"},
            {"title": "ID de canal inválido", "url": "https://youtube.com/channel/UC"},
        )
        result = providers.ResearchResult(
            provider="Google Search (Gemini Grounding)",
            query="site:youtube.com canal",
            summary="Texto genérico que não deve ser reaproveitado.",
            sources=candidates,
        )

        filtered = providers._youtube_fallback_channels(result)

        self.assertEqual(
            [source["url"] for source in filtered.sources],
            [
                "https://www.youtube.com/@canala",
                "https://www.youtube.com/channel/UC1234567890abcdefghijkl",
            ],
        )
        self.assertTrue(all(source["kind"] == "youtube_channel" for source in filtered.sources))
        self.assertIn("não confirmam", filtered.summary)
        self.assertNotIn("Texto genérico", filtered.summary)

    def test_youtube_fallback_rejects_results_without_a_channel_url(self):
        result = providers.ResearchResult(
            provider="Google Search (Gemini Grounding)",
            query="site:youtube.com Canal Exemplo",
            summary="O Google encontrou um vídeo.",
            sources=({
                "title": "Vídeo do canal",
                "url": "https://www.youtube.com/watch?v=abc123",
                "domain": "youtube.com",
                "snippet": "Página de vídeo.",
                "kind": "web",
            },),
        )

        filtered = providers._youtube_fallback_channels(result)

        self.assertEqual(filtered.sources, ())
        self.assertIn("não retornou um endereço verificável", filtered.summary)

    def test_youtube_research_does_not_present_video_search_as_channel(self):
        video_result = providers.ResearchResult(
            provider="Google Search (Gemini Grounding)",
            query="site:youtube.com \"Canal Exemplo\" canal oficial",
            summary="O Google encontrou um vídeo sobre o assunto.",
            sources=({
                "title": "Vídeo",
                "url": "https://www.youtube.com/watch?v=video123",
                "domain": "youtube.com",
                "snippet": "Vídeo relacionado.",
                "kind": "web",
            },),
        )
        with patch.object(providers, "_youtube_key", return_value=""), \
             patch.object(providers, "_gemini_key", return_value="fake-key"), \
             patch.object(providers, "_gemini_search_enabled", return_value=True), \
             patch.object(providers, "search_google", return_value=video_result):
            context, metadata = providers.execute_research(
                "Pesquise sobre o canal Canal Exemplo.",
                topic="youtube_channel",
            )

        self.assertEqual(metadata["status"], "no_results")
        self.assertEqual(metadata["sources"], [])
        self.assertIn("não encontrou resultados suficientes", context)



    def test_safe_url_rejects_malformed_authority_without_raising(self):
        self.assertIsNone(providers._safe_url("https://[invalid"))
        self.assertIsNone(providers._safe_url("https://youtube.com:bad/@channel"))
        self.assertIsNone(providers._safe_url("http://youtube.com/@channel"))




    def test_youtube_api_does_not_accept_generic_google_api_key(self):
        with patch.object(providers, "_load_dotenv"), \
             patch.dict(os.environ, {"GOOGLE_API_KEY": "generic-google-key"}, clear=True):
            self.assertEqual(providers._youtube_key(), "")
            status = providers.get_research_status()

        self.assertFalse(status["youtube_api_configured"])
        self.assertFalse(status["google_search_configured"])

    def test_gemini_key_does_not_replace_youtube_data_api_key(self):
        with patch.object(providers, "_load_dotenv"), \
             patch.dict(os.environ, {"GEMINI_API_KEY": "gemini-key"}, clear=True):
            self.assertEqual(providers._youtube_key(), "")
            with self.assertRaisesRegex(
                providers.ResearchError,
                "chave da YouTube Data API não está configurada",
            ):
                providers.search_youtube_channels("Curso em Vídeo")


    def test_official_source_detector_recognizes_institutional_history_requests(self):
        queries = (
            "Pesquise a história oficial do McDonald's.",
            "Pesquise histórias oficiais de empresas.",
            "Inclua a página institucional do McDonald's.",
            "Consulte o site institucional da empresa.",
            "Compare com a página oficial da empresa.",
            "Use the official company history and institutional page.",
        )
        for query in queries:
            with self.subTest(query=query):
                self.assertTrue(providers._query_requests_official_source(query))

        self.assertFalse(
            providers._query_requests_official_source(
                "Compare a informação com uma fonte independente."
            )
        )

    def test_official_domain_suggestions_are_conservative_and_normalize_brand_names(self):
        lego = providers._suggest_official_domains(
            "Pesquise a história oficial da LEGO: ano de fundação, fundador e página institucional."
        )
        mcdonalds = providers._suggest_official_domains(
            "Pesquise a história oficial do McDonald's e compare com uma fonte independente."
        )
        ordinary = providers._suggest_official_domains(
            "Explique como funciona a fabricação de brinquedos."
        )

        self.assertIn("lego.com", lego)
        self.assertIn("mcdonalds.com", mcdonalds)
        self.assertEqual(ordinary, ())

    def test_official_source_search_uses_more_basic_results_without_more_credits(self):
        payload = {
            "results": [{
                "title": "História oficial",
                "url": "https://corporate.mcdonalds.com/us/en-us/about-us/history.html",
                "content": "Em 1940, os irmãos Dick e Mac McDonald abriram um restaurante.",
                "score": 0.8,
            }],
            "usage": {"credits": 1},
        }
        with patch.object(providers, "_tavily_key", return_value="tavily-secret"), \
             patch.object(
                 providers.urllib.request,
                 "urlopen",
                 return_value=FakeResponse(payload),
             ) as mocked:
            result = providers.search_tavily(
                "Pesquise em que ano o McDonald's foi fundado e compare com uma fonte oficial."
            )

        body = json.loads(mocked.call_args.args[0].data.decode("utf-8"))
        self.assertEqual(body["search_depth"], "basic")
        self.assertEqual(body["max_results"], 8)
        self.assertIn("fonte oficial", body["query"])
        self.assertNotIn("official company history institutional page", body["query"])
        self.assertEqual(body["include_domains"], ["mcdonalds.com", "wikipedia.org"])
        self.assertNotIn("site:mcdonalds.com", body["query"])
        self.assertEqual(mocked.call_count, 1)
        self.assertEqual(body["include_domains_mode"], "prefer")
        self.assertNotIn("country", body)
        self.assertNotIn("language", body)
        self.assertEqual(result.metadata()["usage"], {"credits": 1})

    def test_official_topical_match_recognizes_documentation_but_rejects_wrong_topic(self):
        official_docs = {
            "title": "Lexical analysis — Python 3 documentation",
            "url": "https://docs.python.org/3/reference/lexical_analysis.html",
            "snippet": "Formatted string literals, also known as f-strings, are supported by Python.",
        }
        unrelated_docs = {
            "title": "The math module — Python documentation",
            "url": "https://docs.python.org/3/library/math.html",
            "snippet": "The math module provides access to mathematical functions.",
        }
        homepage = {
            "title": "Welcome to Python.org",
            "url": "https://www.python.org/",
            "snippet": "The official home of the Python Programming Language.",
        }
        query = "Pesquise a documentação oficial de f-strings em Python."

        self.assertTrue(providers._official_topical_page_match(official_docs, query))
        self.assertFalse(providers._official_topical_page_match(unrelated_docs, query))
        self.assertFalse(providers._official_topical_page_match(homepage, query))

    def test_official_history_selection_rejects_brand_homepage_and_prefers_relevant_page(self):
        sources = (
            {
                "title": "Home | Official LEGO Shop US",
                "url": "https://www.lego.com/en-us",
                "snippet": "Shop LEGO sets, toys and gifts for children and adults.",
                "score": 0.99,
            },
            {
                "title": "The LEGO Group History",
                "url": "https://www.lego.com/en-us/aboutus/lego-group/the-lego-group-history",
                "snippet": "The LEGO Group was founded in 1932 by Ole Kirk Kristiansen.",
                "score": 0.82,
            },
            {
                "title": "The Lego Group",
                "url": "https://en.wikipedia.org/wiki/The_Lego_Group",
                "snippet": "The Lego company was founded in 1932 by Ole Kirk Christiansen.",
                "score": 0.94,
            },
            {
                "title": "Ole Christiansen",
                "url": "https://lemelson.mit.edu/resources/ole-christiansen",
                "snippet": "He set up his own business in Billund in 1932 and made wooden toys.",
                "score": 0.84,
            },
        )
        query = "Pesquise a história oficial da LEGO, fundador e ano de fundação."

        selected, _ = providers._select_research_sources(sources, query, max_sources=4)

        self.assertEqual(len(selected), 2)
        official = next(source for source in selected if source["url"].startswith("https://www.lego.com/"))
        self.assertEqual(
            official["url"],
            "https://www.lego.com/en-us/aboutus/lego-group/the-lego-group-history",
        )
        self.assertTrue(official["official_domain_match"])
        self.assertTrue(official["official_page_match"])
        self.assertEqual(official["source_role"], "official_entity_domain")

        # The homepage shares the LEGO publisher with the historical page and
        # must not be selected as a duplicate source.
        self.assertFalse(
            any(source["url"] == "https://www.lego.com/en-us" for source in selected)
        )

        self.assertIn("wikipedia.org", selected[1]["url"])
        self.assertFalse(any("mit.edu" in source["url"] for source in selected))

    def test_source_selection_prioritizes_matching_official_domain_and_rejects_feeds_and_quizzes(self):
        sources = (
            {
                "title": "Arquivo de picles - FoodBiz",
                "url": "https://foodbizbrasil.com/tag/picles/feed",
                "snippet": "Conteúdo relacionado ao McDonald's e à história dos restaurantes.",
                "score": 0.99,
            },
            {
                "title": "Quiz de O que veio primeiro? - Questionários e Testes",
                "url": "https://kiquo.com/pt/o-que-veio-primeiro",
                "snippet": "McDonald's foi fundado em 1940 pelos irmãos Richard e Maurice McDonald.",
                "score": 0.95,
            },
            {
                "title": "Our History",
                "url": "https://corporate.mcdonalds.com/us/en-us/about-us/history.html",
                "snippet": "In 1940, brothers Dick and Mac McDonald opened a restaurant in San Bernardino.",
                "score": 0.72,
            },
            {
                "title": "McDonald's Founded in 1940",
                "url": "https://www.loc.gov/item/today-in-history/may-15/",
                "snippet": "Richard and Maurice McDonald opened their first restaurant in 1940.",
                "score": 0.86,
            },
        )

        selected, candidate_total = providers._select_research_sources(
            sources,
            "Pesquise quando o McDonald's foi fundado, comparando com uma fonte oficial.",
            max_sources=4,
        )

        self.assertEqual(candidate_total, 4)
        self.assertEqual(len(selected), 2)
        self.assertEqual(
            selected[0]["url"],
            "https://corporate.mcdonalds.com/us/en-us/about-us/history.html",
        )
        self.assertTrue(selected[0]["official_domain_match"])
        self.assertEqual(selected[0]["source_role"], "official_entity_domain")
        self.assertEqual(
            selected[1]["url"],
            "https://www.loc.gov/item/today-in-history/may-15/",
        )
        self.assertFalse(selected[1]["official_domain_match"])
        self.assertNotIn("foodbizbrasil.com", [source["url"] for source in selected])
        self.assertNotIn("kiquo.com", [source["url"] for source in selected])

    def test_public_place_single_search_prefers_institutional_and_independent_sources(self):
        query = "Conhece a cidade de Aracati, CE?"
        payload = {"results": [
            {"title":"Aracati", "url":"https://cidades.ibge.gov.br/brasil/ce/aracati/panorama",
             "content":"Aracati é um município do Ceará.", "score":0.9},
            {"title":"Aracati", "url":"https://pt.wikipedia.org/wiki/Aracati",
             "content":"Aracati é um município brasileiro do Ceará.", "score":0.8},
            {"title":"Aracatu", "url":"https://pt.wikipedia.org/wiki/Aracatu",
             "content":"Aracatu é um município da Bahia.", "score":0.99},
        ], "usage":{"credits":1}}
        with (patch.object(providers, "_tavily_key", return_value="test"),
              patch.object(providers.urllib.request, "urlopen", return_value=FakeResponse(payload)) as request):
            context, metadata = providers.execute_research(query, topic="general")
        request.assert_called_once()
        body = json.loads(request.call_args.args[0].data.decode("utf-8"))
        self.assertEqual(body["include_domains"], ["ibge.gov.br", "gov.br", "wikipedia.org"])
        self.assertEqual(body["include_domains_mode"], "prefer")
        self.assertEqual(metadata["status"], "ok")
        self.assertEqual([source["url"] for source in metadata["sources"]],
                         ["https://cidades.ibge.gov.br/brasil/ce/aracati/panorama", "https://pt.wikipedia.org/wiki/Aracati"])
        self.assertIn("[[SRC:S01]]", context)

    def test_place_qualifier_and_bare_state_target_same_municipality(self):
        source = {"title": "Aracati", "url": "https://aracati.ce.gov.br/omunicipio.php",
                  "snippet": "Informações sobre o município de Aracati."}
        for query in ("conhece a cidade Aracati também no ceara?", "Aracati, CE"):
            self.assertTrue(providers._research_source_matches_query(source, query))
            self.assertFalse(providers._research_source_matches_query(
                {"title": "Aracati", "url": "https://example.org/aracati", "snippet": "Município da Bahia."}, query))
        payload = {"results":[{"title": "Aracati", "url": source["url"], "content": source["snippet"], "score": .9}]}
        with (patch.object(providers, "_tavily_key", return_value="test"),
              patch.object(providers.urllib.request, "urlopen", return_value=FakeResponse(payload)) as request):
            providers.execute_research("conhece a cidade Aracati também no Ceará?", topic="general")
        body = json.loads(request.call_args.args[0].data.decode("utf-8"))
        self.assertEqual(body["query"], "aracati ceara município prefeitura informações gerais localização")
        request.assert_called_once()

    def test_place_overview_prefers_municipal_page_over_specialist_report(self):
        query = "quero que me fale um pouco sobre a Cidade de Fortaleza CE"
        sources = (
            {"title": "PLANO DE MANEJO DE FAUNA SILVESTRE", "url": "https://urbanismoemeioambiente.fortaleza.ce.gov.br/plano.pdf",
             "snippet": "Fortaleza, Ceará, contém vegetação litorânea.", "score": .98},
            {"title": "A Cidade", "url": "https://www.fortaleza.ce.gov.br/a-cidade",
             "snippet": "Fortaleza é a capital do Ceará.", "score": .70},
            {"title": "Fortaleza", "url": "https://pt.wikipedia.org/wiki/Fortaleza",
             "snippet": "Fortaleza é um município do Ceará.", "score": .88},
        )
        selected, _ = providers._select_research_sources(sources, query)
        self.assertEqual([item["url"] for item in selected], [sources[1]["url"], sources[2]["url"]])
        self.assertEqual(selected[0]["source_role"], "official_entity_domain")

    def test_requested_municipal_page_is_scoped_and_exact(self):
        official = "https://www.fortaleza.ce.gov.br/a-cidade"
        for returned in (official, "https://www.fortaleza.ce.gov.br/agenda"):
            with self.subTest(returned=returned):
                payload = {"results":[{"title": "<u>A Cidade</u>", "url": returned, "content": "Fortaleza é a capital do Ceará.", "score": .9}]}
                with (patch.object(providers, "_tavily_key", return_value="test"),
                      patch.object(providers, "cache_allowed", return_value=False),
                      patch.object(providers.urllib.request, "urlopen", return_value=FakeResponse(payload)) as request):
                    context, metadata = providers.execute_research("Me fale sobre a cidade de Fortaleza, CE",
                                                                   topic="general", requested_page=official)
                request.assert_called_once()
                body = json.loads(request.call_args.args[0].data.decode("utf-8"))
                self.assertIn("site:www.fortaleza.ce.gov.br/a-cidade", body["query"])
                if returned == official:
                    self.assertEqual(metadata["sources"][0]["title"], "A Cidade")
                    self.assertEqual(metadata["sources"][0]["url"], official)
                else:
                    self.assertEqual(metadata["sources"], [])
                    self.assertEqual(metadata["status"], "no_results")

    def test_public_place_relevance_requires_name_and_explicit_state(self):
        query = "Conhece a cidade de Itu, SP?"
        self.assertTrue(providers._research_source_matches_query(
            {"title":"Itu", "url":"https://example.org/itu", "snippet":"Município de São Paulo."}, query))
        self.assertFalse(providers._research_source_matches_query(
            {"title":"Institucional", "url":"https://example.org/institucional", "snippet":"São Paulo."}, query))
        self.assertFalse(providers._research_source_matches_query(
            {"title":"Itu", "url":"https://example.org/itu", "snippet":"Município do Ceará."}, query))

    def test_historical_query_discourse_does_not_penalize_relevant_page(self):
        query = "Agora me fale uma curiosidade histórica sobre a cidade de Aracati - CE."
        relevant = {"title": "Aracati", "url": "https://example.org/aracati",
                    "snippet": "A cidade de Aracati, no Ceará, tem um centro histórico."}
        unrelated = {"title": "Aracatu", "url": "https://example.org/aracatu",
                     "snippet": "A cidade de Aracatu possui história local."}
        self.assertTrue(providers._research_source_matches_query(relevant, query))
        self.assertFalse(providers._research_source_matches_query(unrelated, query))

    def test_research_relevance_rejects_unrelated_wikipedia_article_about_same_brand(self):
        query = (
            "Pesquise a história oficial da LEGO: ano de fundação, fundador "
            "e página institucional, comparando com uma fonte independente."
        )
        unrelated = {
            "title": "LEGO Indiana Jones — Wikipédia",
            "url": "https://pt.wikipedia.org/wiki/LEGO_Indiana_Jones",
            "snippet": (
                "LEGO Indiana Jones é uma linha de brinquedos baseada na franquia "
                "de filmes Indiana Jones."
            ),
            "score": 0.99,
        }
        relevant = {
            "title": "The LEGO Group",
            "url": "https://en.wikipedia.org/wiki/The_Lego_Group",
            "snippet": (
                "The LEGO Group is a Danish toy company founded in 1932 "
                "by Ole Kirk Christiansen."
            ),
            "score": 0.80,
        }

        self.assertFalse(providers._research_source_matches_query(unrelated, query))
        self.assertTrue(providers._research_source_matches_query(relevant, query))
        self.assertFalse(providers._official_topical_page_match(unrelated, query))

    def test_execute_research_does_not_accept_irrelevant_wikipedia_as_second_source(self):
        result = providers.ResearchResult(
            provider="Tavily Search",
            query="história oficial LEGO fundação fundador",
            summary="",
            sources=(
                {
                    "title": "LEGO Indiana Jones — Wikipédia",
                    "url": "https://pt.wikipedia.org/wiki/LEGO_Indiana_Jones",
                    "snippet": (
                        "LEGO Indiana Jones é uma linha de brinquedos baseada "
                        "na franquia de filmes Indiana Jones."
                    ),
                    "score": 0.99,
                },
                {
                    "title": "Lego: A história por trás da criação do popular brinquedo",
                    "url": (
                        "https://www1.folha.uol.com.br/ilustrada/2023/12/"
                        "lego-a-historia-por-tras-da-criacao-do-popular-brinquedo.shtml"
                    ),
                    "snippet": (
                        "A reportagem informa que a LEGO foi fundada em 1932 "
                        "por Ole Kirk Christiansen."
                    ),
                    "score": 0.80,
                },
            ),
        )
        with (
            patch.object(providers, "_tavily_key", return_value="tavily-key"),
            patch.object(providers, "search_tavily", return_value=result),
        ):
            context, metadata = providers.execute_research(
                "Pesquise a história oficial da LEGO: ano de fundação, fundador "
                "e página institucional, comparando com uma fonte independente.",
                topic="general",
            )

        self.assertEqual(metadata["status"], "primary_source_missing")
        self.assertEqual(len(metadata["sources"]), 1)
        self.assertIn("folha.uol.com.br", metadata["sources"][0]["url"])
        self.assertNotIn("LEGO_Indiana_Jones", context)
        self.assertEqual(metadata["irrelevant_source_total"], 1)
        self.assertFalse(metadata["official_source_found"])
        self.assertFalse(metadata["primary_source_found"])

    def test_foundation_followup_only_after_missing_relation_and_reuses_cache(self):
        question = "Quando a LEGO foi fundada e quem foi seu fundador?"
        first = {"results": [{"title": "LEGO — Wikipédia", "url": "https://pt.wikipedia.org/wiki/Lego",
                              "content": "LEGO é uma marca de brinquedos. História: lançamento em 1934.", "score": .95}],
                 "usage": {"credits": 1}}
        focused = {"results": [{"title": "LEGO Group History",
                                "url": "https://www.lego.com/en-us/aboutus/lego-group/the-lego-group-history",
                                "content": "The LEGO Group was founded in 1932 by Ole Kirk Kristiansen.", "score": .92}],
                   "usage": {"credits": 1}}
        with (patch.object(providers, "_tavily_key", return_value="key"),
              patch.object(providers, "_request_json", side_effect=[first, focused]) as request):
            context, meta = providers.execute_research(question, topic="general")
            self.assertIn("1932", context)
            self.assertNotIn("1934", context)
            self.assertTrue(meta["official_source_found"])
            self.assertEqual(meta["foundation_followup"]["status"], "api")
            self.assertEqual(meta["usage"], {"credits": 2})
            self.assertEqual(request.call_count, 2)
            body = request.call_args.kwargs["payload"]
            self.assertEqual(body["include_domains"], ["lego.com"])
            self.assertEqual(body["include_domains_mode"], "restrict")
            self.assertEqual(body["search_depth"], "basic")
            self.assertNotIn("country", body)
            providers.execute_research(question, topic="general")
            self.assertEqual(request.call_count, 2)

    def test_foundation_followup_not_needed_when_evidence_available_or_private(self):
        question = "Quando a LEGO foi fundada?"
        first = {"results": [{"title": "LEGO — Wikipédia", "url": "https://pt.wikipedia.org/wiki/Lego",
                              "content": "A LEGO foi fundada em 1932.", "score": .95}],
                 "usage": {"credits": 1}}
        with (patch.object(providers, "_tavily_key", return_value="key"),
              patch.object(providers, "_request_json", return_value=first) as request):
            _, meta = providers.execute_research(question, topic="general")
            self.assertNotIn("foundation_followup", meta)
            request.assert_called_once()
        with (patch.object(providers, "_tavily_key", return_value="key"),
              patch.object(providers, "_request_json", return_value={"results": [
                  {"title": "LEGO — Wikipédia", "url": "https://pt.wikipedia.org/wiki/Lego",
                   "content": "LEGO história. Lançamento em 1934."}]}) as request):
            _, meta = providers.execute_research("AUTORIZO PESQUISA EXTERNA: " + question, topic="general")
            self.assertNotIn("foundation_followup", meta)
            request.assert_called_once()

    def test_foundation_followup_failure_keeps_original_source_without_retry(self):
        first = {"results": [{"title": "LEGO — Wikipédia", "url": "https://pt.wikipedia.org/wiki/Lego",
                              "content": "LEGO história. Lançamento em 1934.", "score": .95}]}
        with (patch.object(providers, "_tavily_key", return_value="key"),
              patch.object(providers, "_request_json", side_effect=[first, providers.ResearchError("limite de uso configurado")]) as request):
            _, meta = providers.execute_research("Quando a LEGO foi fundada?", topic="general")
            self.assertEqual(meta["foundation_followup"]["status"], "unavailable")
            self.assertEqual(meta["sources"][0]["url"], "https://pt.wikipedia.org/wiki/Lego")
            self.assertEqual(request.call_count, 2)

    def test_foundation_query_formatting_words_do_not_exclude_first_party_page(self):
        from backend.research.providers import _research_source_matches_query
        query = "Quando a LEGO foi fundada e quem foi seu fundador? Apresente duas fontes confiáveis."
        source = {"url": "https://www.lego.com/en-gb/aboutus/history",
                  "title": "LEGO Group History", "snippet": "The LEGO Group was founded in 1932 by Ole Kirk Kristiansen."}
        self.assertTrue(_research_source_matches_query(source, query))
        self.assertFalse(_research_source_matches_query(
            {"url": "https://example.com/history", "title": "Other company", "snippet": "Other company was founded in 1932."}, query))

    def test_execute_research_returns_only_lego_official_page_and_wikipedia(self):
        result = providers.ResearchResult(
            provider="Tavily Search",
            query="história oficial LEGO fundação fundador",
            summary="",
            sources=(
                {
                    "title": "Official LEGO Shop",
                    "url": "https://www.lego.com/en-us",
                    "snippet": "Shop LEGO toys, sets and gifts.",
                    "score": 0.99,
                },
                {
                    "title": "The beginning of the LEGO Group",
                    "url": "https://www.lego.com/en-us/history/articles/b-the-beginning-of-the-lego-group",
                    "snippet": "The LEGO Group began in 1932, founded by Ole Kirk Christiansen.",
                    "score": 0.88,
                },
                {
                    "title": "The Lego Group",
                    "url": "https://en.wikipedia.org/wiki/The_Lego_Group",
                    "snippet": "The Lego Group is a Danish toy production company founded in 1932.",
                    "score": 0.93,
                },
                {
                    "title": "LEGO history timeline",
                    "url": "https://www.lucensoftware.com/blog/lego-history-timeline",
                    "snippet": "A blog timeline about LEGO history.",
                    "score": 0.98,
                },
                {
                    "title": "LEGO — Folha",
                    "url": "https://www1.folha.uol.com.br/ilustrada/2023/12/lego-a-historia-por-tras-da-criacao-do-popular-brinquedo.shtml",
                    "snippet": "Reportagem sobre a história da LEGO.",
                    "score": 0.80,
                },
            ),
            usage={"credits": 1},
        )
        with (
            patch.object(providers, "_tavily_key", return_value="tavily-key"),
            patch.object(providers, "search_tavily", return_value=result),
        ):
            context, metadata = providers.execute_research(
                "Pesquise a história oficial da LEGO: ano de fundação, fundador e página institucional.",
                topic="general",
            )

        self.assertEqual(metadata["status"], "ok")
        self.assertTrue(metadata["official_source_found"])
        self.assertEqual(len(metadata["sources"]), 2)
        self.assertEqual(
            metadata["sources"][0]["url"],
            "https://www.lego.com/en-us/history/articles/b-the-beginning-of-the-lego-group",
        )
        self.assertEqual(
            metadata["sources"][0]["source_role"],
            "official_entity_domain",
        )
        self.assertEqual(
            metadata["sources"][1]["url"],
            "https://en.wikipedia.org/wiki/The_Lego_Group",
        )
        self.assertEqual(
            metadata["sources"][1]["source_role"],
            "wikipedia_reference",
        )
        self.assertNotIn("lucensoftware.com", context)
        self.assertNotIn("www.lego.com/en-us |", context)
        self.assertEqual(metadata["source_selection"]["target_total"], 2)
        self.assertTrue(metadata["source_selection"]["comparison_possible"])

    def test_execute_research_uses_wikipedia_then_trusted_independent_when_no_official_page_exists(self):
        result = providers.ResearchResult(
            provider="Tavily Search",
            query="quem foi Santos Dumont",
            summary="",
            sources=(
                {
                    "title": "Santos Dumont — Wikipédia",
                    "url": "https://pt.wikipedia.org/wiki/Santos_Dumont",
                    "snippet": "Alberto Santos Dumont foi um pioneiro da aviação.",
                    "score": 0.90,
                },
                {
                    "title": "Santos-Dumont — Encyclopaedia Britannica",
                    "url": "https://www.britannica.com/biography/Alberto-Santos-Dumont",
                    "snippet": "Brazilian aviation pioneer Alberto Santos-Dumont.",
                    "score": 0.86,
                },
                {
                    "title": "Blog pessoal",
                    "url": "https://blog-pessoal.example/santos-dumont",
                    "snippet": "Texto sobre Santos Dumont.",
                    "score": 0.99,
                },
            ),
        )
        with (
            patch.object(providers, "_tavily_key", return_value="tavily-key"),
            patch.object(providers, "search_tavily", return_value=result),
        ):
            _, metadata = providers.execute_research(
                "Pesquise quem foi Santos Dumont.", topic="general"
            )

        self.assertEqual(metadata["status"], "ok")
        self.assertFalse(metadata["official_source_found"])
        self.assertEqual(len(metadata["sources"]), 2)
        self.assertEqual(metadata["sources"][0]["source_role"], "wikipedia_reference")
        self.assertEqual(metadata["sources"][1]["source_role"], "trusted_independent")
        self.assertEqual(
            [item["url"] for item in metadata["sources"]],
            [
                "https://pt.wikipedia.org/wiki/Santos_Dumont",
                "https://www.britannica.com/biography/Alberto-Santos-Dumont",
            ],
        )

    def test_execute_research_refuses_to_present_a_single_source_as_corrobated(self):
        result = providers.ResearchResult(
            provider="Tavily Search",
            query="quem foi Santos Dumont",
            summary="",
            sources=(
                {
                    "title": "Santos Dumont — Wikipédia",
                    "url": "https://pt.wikipedia.org/wiki/Santos_Dumont",
                    "snippet": "Alberto Santos Dumont foi um pioneiro da aviação.",
                    "score": 0.90,
                },
            ),
        )
        with (
            patch.object(providers, "_tavily_key", return_value="tavily-key"),
            patch.object(providers, "search_tavily", return_value=result),
        ):
            context, metadata = providers.execute_research(
                "Pesquise quem foi Santos Dumont.", topic="general"
            )

        self.assertEqual(metadata["status"], "insufficient_sources")
        self.assertEqual(len(metadata["sources"]), 1)
        self.assertEqual(metadata["model_source_ids"], ["S01"])
        self.assertIn("São necessárias duas fontes", context)

    def test_execute_research_discloses_when_requested_official_source_was_not_found(self):
        result = providers.ResearchResult(
            provider="Tavily Search",
            query="McDonald's fundação fonte oficial",
            summary="",
            sources=(
                {
                    "title": "Library of Congress",
                    "url": "https://www.loc.gov/item/today-in-history/may-15/",
                    "snippet": "Richard and Maurice McDonald opened their first restaurant in 1940.",
                },
                {
                    "title": "The McDonald's",
                    "url": "https://en.wikipedia.org/wiki/McDonald's",
                    "snippet": "The McDonald brothers opened a restaurant in 1940.",
                },
            ),
        )
        with (
            patch.object(providers, "_tavily_key", return_value="tavily-key"),
            patch.object(providers, "search_tavily", return_value=result),
        ):
            context, metadata = providers.execute_research(
                "Pesquise a fundação do McDonald's e compare com uma fonte oficial.",
                topic="general",
            )

        self.assertTrue(metadata["official_source_requested"])
        self.assertFalse(metadata["official_source_found"])
        self.assertTrue(metadata["institutional_source_found"])
        self.assertTrue(metadata["primary_source_found"])
        self.assertIn("fonte institucional primária", context)
        self.assertEqual(metadata["retrieved_domains"], ["www.loc.gov", "en.wikipedia.org"])
        self.assertEqual(metadata["requested_official_domains"], ["mcdonalds.com"])
        self.assertEqual(metadata["cache_status"], "api")

    def test_execute_research_selects_multiple_readable_publishers_and_skips_social_results(self):
        sources = (
            {
                "title": "Publicação no Facebook",
                "url": "https://facebook.com/post/1",
                "domain": "facebook.com",
                "snippet": "Texto de rede social.",
                "content_type": "page",
                "kind": "web",
            },
            {
                "title": "Vídeo no YouTube",
                "url": "https://youtube.com/watch?v=123",
                "domain": "youtube.com",
                "snippet": "Descrição do vídeo.",
                "content_type": "page",
                "kind": "web",
            },
            {
                "title": "Museu de Aviação",
                "url": "https://www.gov.br/museudeaviacao/14-bis",
                "domain": "museu.example",
                "snippet": "Conteúdo completo da página sobre o 14-Bis.",
                "content_type": "page",
                "kind": "web",
            },
            {
                "title": "Outra fonte",
                "url": "https://mit.edu/aviation/14-bis",
                "domain": "outra.example",
                "snippet": "Outro conteúdo independente sobre o 14-Bis.",
                "content_type": "page",
                "kind": "web",
            },
        )
        result = providers.ResearchResult(
            provider="Tavily Search",
            query="história do 14-Bis",
            summary="",
            sources=sources,
            usage={"credits": 1},
        )
        with (
            patch.object(providers, "_tavily_key", return_value="tavily-key"),
            patch.object(providers, "search_tavily", return_value=result) as search,
        ):
            context, metadata = providers.execute_research(
                "Pesquise a história do 14-Bis.", topic="general"
            )

        search.assert_called_once_with(
            "Pesquise a história do 14-Bis.", topic="general"
        )
        self.assertEqual(metadata["search_candidate_total"], 4)
        self.assertEqual(len(metadata["sources"]), 2)
        self.assertEqual(metadata["model_source_ids"], ["S01", "S02"])
        self.assertEqual(metadata["sources"][0]["url"], "https://www.gov.br/museudeaviacao/14-bis")
        self.assertEqual(metadata["sources"][1]["url"], "https://mit.edu/aviation/14-bis")
        records = [line for line in context.splitlines() if line.startswith("- [[SRC:")]
        self.assertEqual(len(records), 2)
        self.assertIn("Conteúdo completo da página", records[0])
        self.assertIn("Outro conteúdo independente", records[1])
        self.assertNotIn("facebook.com", context)
        self.assertNotIn("youtube.com", context)
        self.assertEqual(metadata["source_selection"]["external_publisher_count"], 2)
        self.assertTrue(metadata["source_selection"]["comparison_possible"])
        self.assertEqual(metadata["usage"], {"credits": 1})

    def test_execute_research_keeps_events_in_separate_source_records(self):
        result = providers.ResearchResult(
            provider="Tavily Search",
            query="voos do 14-Bis",
            summary="",
            sources=(
                {
                    "title": "Fonte institucional",
                    "url": "https://www.gov.br/aviacao/14bis",
                    "snippet": "Em 23 de outubro de 1906, o voo percorreu 60 metros.",
                    "content_type": "page",
                },
                {
                    "title": "Wikipédia",
                    "url": "https://pt.wikipedia.org/wiki/14-bis",
                    "snippet": "Uma tentativa de 13 de setembro de 1906 percorreu 7 metros.",
                    "content_type": "page",
                },
            ),
        )
        with (
            patch.object(providers, "_tavily_key", return_value="tavily-key"),
            patch.object(providers, "search_tavily", return_value=result),
        ):
            context, metadata = providers.execute_research(
                "Pesquise os voos do 14-Bis.", topic="general"
            )

        self.assertEqual(len(metadata["sources"]), 2)
        records = [line for line in context.splitlines() if line.startswith("- [[SRC:")]
        self.assertEqual(len(records), 2)
        self.assertIn("23 de outubro de 1906", records[0])
        self.assertIn("13 de setembro de 1906", records[1])
        self.assertNotEqual(metadata["sources"][0]["citation_id"], metadata["sources"][1]["citation_id"])

    def test_tavily_query_excerpt_is_preserved_before_long_page_intro(self):
        raw = (
            "Introdução genérica sem relação com a pergunta. " * 30
            + "\n\n"
            + "O Demoiselle nº 19 de Alberto Santos-Dumont realizou seu primeiro voo em 1907. "
            + "A aeronave era um monoplano leve."
        )
        result = providers._extract_tavily_result(
            {
                "results": [{
                    "title": "Museu Aeroespacial",
                    "url": "https://museu.example/demoiselle",
                    "content": "O Demoiselle nº 19 realizou seu primeiro voo em 1907.",
                    "raw_content": raw,
                }],
                "usage": {"credits": 1},
            },
            "Demoiselle Alberto Santos-Dumont primeiro voo 1907",
        )
        self.assertEqual(len(result.sources), 1)
        snippet = result.sources[0]["snippet"]
        self.assertTrue(snippet.startswith("O Demoiselle nº 19"))
        self.assertIn("primeiro voo em 1907", snippet)
        self.assertIn("A aeronave era um monoplano leve", snippet)

    def test_research_selection_deduplicates_subdomains_of_same_publisher(self):
        sources = (
            {
                "title": "Museu",
                "url": "https://musal.fab.mil.br/14bis",
                "snippet": "Informações sobre o 14-Bis.",
                "score": 0.90,
            },
            {
                "title": "Força Aérea",
                "url": "https://www.fab.mil.br/historia",
                "snippet": "Outra página da mesma instituição.",
                "score": 0.95,
            },
            {
                "title": "Outra instituição",
                "url": "https://mit.edu/14bis",
                "snippet": "Uma fonte independente sobre o 14-Bis.",
                "score": 0.70,
            },
        )
        selected, candidate_total = providers._select_research_sources(
            sources, "14-Bis história", max_sources=4
        )
        self.assertEqual(candidate_total, 3)
        self.assertEqual(len(selected), 2)
        self.assertEqual(
            {providers._publisher_key(item["url"]) for item in selected},
            {"fab.mil.br", "mit.edu"},
        )



if __name__ == "__main__":
    unittest.main()
