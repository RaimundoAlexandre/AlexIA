import json
import unittest
from unittest.mock import patch

from backend.research import youtube_provider as provider

CHANNEL_ID = "UC" + "a" * 22
OTHER_CHANNEL_ID = "UC" + "b" * 22
VIDEO_ID = "abcdefghijk"


def _script(variable, payload):
    return f"<script>var {variable} = {json.dumps(payload)};</script>"


class YouTubeHTMLProviderTests(unittest.TestCase):
    def test_extract_json_assignment_handles_nested_braces_and_escaped_text(self):
        payload = {"title": 'Canal "Alexandre"', "nested": {"value": "{not a brace}"}}
        self.assertEqual(provider._extract_json_assignment(
            _script("ytInitialData", payload), "ytInitialData"
        ), payload)

    def test_parse_channel_candidates_supports_classic_renderer(self):
        payload = {"contents": {"channelRenderer": {
            "channelId": CHANNEL_ID,
            "title": {"simpleText": "Alexandre Galdino"},
            "navigationEndpoint": {
                "browseEndpoint": {"canonicalBaseUrl": "/@alexandregaldino5508"}
            },
        }}}
        candidates = provider.parse_channel_candidates(payload)
        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0].channel_id, CHANNEL_ID)
        self.assertEqual(candidates[0].handle, "/@alexandregaldino5508")

    def test_parse_video_items_supports_classic_and_modern_renderers(self):
        payload = {"items": [
            {"videoRenderer": {
                "videoId": VIDEO_ID,
                "title": {"runs": [{"text": "Vídeo clássico"}]},
                "ownerText": {"runs": [{
                    "navigationEndpoint": {
                        "browseEndpoint": {"browseId": CHANNEL_ID}
                    }
                }]},
            }},
            {"lockupViewModel": {
                "contentId": "lmnopqrstuv",
                "contentType": "LOCKUP_CONTENT_TYPE_VIDEO",
                "metadata": {"lockupMetadataViewModel": {
                    "title": {"content": "Vídeo moderno"},
                    "metadata": {"contentMetadataViewModel": {
                        "metadataRows": [{
                            "metadataParts": [{"text": {"content": "há 5 meses"}}]
                        }]
                    }},
                }},
            }},
        ]}
        videos = provider.parse_video_items(payload)
        self.assertEqual([v["video_id"] for v in videos], [VIDEO_ID, "lmnopqrstuv"])
        self.assertEqual(videos[0]["owner_channel_id"], CHANNEL_ID)
        self.assertEqual(videos[1]["published_text"], "há 5 meses")

    def test_resolves_channel_by_name_and_verifies_latest_video(self):
        search_html = _script("ytInitialData", {"items": {"channelRenderer": {
            "channelId": CHANNEL_ID,
            "title": {"simpleText": "Alexandre Galdino"},
            "navigationEndpoint": {
                "browseEndpoint": {"canonicalBaseUrl": "/@alexandregaldino5508"}
            },
        }}})
        channel_html = _script("ytInitialData", {"items": {"videoRenderer": {
            "videoId": VIDEO_ID,
            "title": {"simpleText": "Como Importar uma Build Planner no Path of Exile 2"},
            "ownerText": {"runs": [{
                "navigationEndpoint": {
                    "browseEndpoint": {"browseId": CHANNEL_ID}
                }
            }]},
        }}})
        watch_html = _script("ytInitialPlayerResponse", {
            "videoDetails": {
                "videoId": VIDEO_ID,
                "title": "Como Importar uma Build Planner no Path of Exile 2",
                "channelId": CHANNEL_ID,
            },
            "microformat": {"playerMicroformatRenderer": {
                "externalChannelId": CHANNEL_ID,
                "publishDate": "2026-07-14",
            }},
        })
        def fake_fetch(url, timeout):
            if "results?" in url:
                return search_html
            if "/videos?" in url:
                return channel_html
            if "watch?v=" in url:
                return watch_html
            raise AssertionError(url)

        video = provider.fetch_latest_video("Alexandre Galdino", fetch_html=fake_fetch)
        self.assertEqual(video.channel_id, CHANNEL_ID)
        self.assertEqual(video.video_id, VIDEO_ID)
        self.assertEqual(video.published_at, "2026-07-14")
        self.assertTrue(video.verified)

    def test_fetches_verified_channel_title_link_and_public_description(self):
        search_html = _script("ytInitialData", {"items": {"channelRenderer": {
            "channelId": CHANNEL_ID,
            "title": {"simpleText": "Ei Nerd"},
            "navigationEndpoint": {
                "browseEndpoint": {"canonicalBaseUrl": "/@einerdtv"}
            },
        }}})
        about_html = (
            '<html><head><meta content="Canal brasileiro de cultura pop '
            '&amp; entretenimento." property="og:description"></head></html>'
        )

        def fake_fetch(url, timeout):
            if "results?" in url:
                return search_html
            if "/about?" in url:
                return about_html
            raise AssertionError(url)

        channel = provider.fetch_channel_info("Ei Nerd", fetch_html=fake_fetch)
        self.assertEqual(channel.channel_id, CHANNEL_ID)
        self.assertEqual(channel.title, "Ei Nerd")
        self.assertEqual(channel.url, "https://www.youtube.com/@einerdtv")
        self.assertEqual(
            channel.description,
            "Canal brasileiro de cultura pop & entretenimento.",
        )
        self.assertTrue(channel.verified)

    def test_channel_info_answer_does_not_invent_a_description(self):
        answer = provider.format_channel_info_answer({
            "title": "Canal confirmado",
            "url": "https://www.youtube.com/@canalconfirmado",
            "description": None,
        })
        self.assertIn("Canal confirmado", answer)
        self.assertIn("não disponibilizou uma descrição", answer.lower())
        self.assertNotIn("música", answer.lower())
        self.assertIn("https://www.youtube.com/@canalconfirmado", answer)

    def test_rejects_video_from_different_channel(self):
        search_html = _script("ytInitialData", {"items": {"channelRenderer": {
            "channelId": CHANNEL_ID,
            "title": {"simpleText": "Alexandre Galdino"},
        }}})
        channel_html = _script("ytInitialData", {"items": {"videoRenderer": {
            "videoId": VIDEO_ID,
            "title": {"simpleText": "Vídeo de outro canal"},
        }}})
        watch_html = _script("ytInitialPlayerResponse", {
            "videoDetails": {"channelId": OTHER_CHANNEL_ID, "title": "Outro"},
            "microformat": {"playerMicroformatRenderer": {
                "externalChannelId": OTHER_CHANNEL_ID
            }},
        })
        def fake_fetch(url, timeout):
            if "results?" in url:
                return search_html
            if "/videos?" in url:
                return channel_html
            if "watch?v=" in url:
                return watch_html
            raise AssertionError(url)

        with self.assertRaises(provider.YouTubeLookupError) as caught:
            provider.fetch_latest_video("Alexandre Galdino", fetch_html=fake_fetch)
        self.assertEqual(caught.exception.reason, "channel_mismatch")

    def test_refuses_ambiguous_channel_names(self):
        payload = _script("ytInitialData", {"items": [
            {"channelRenderer": {
                "channelId": CHANNEL_ID,
                "title": {"simpleText": "Alexandre Galdino"},
            }},
            {"channelRenderer": {
                "channelId": OTHER_CHANNEL_ID,
                "title": {"simpleText": "Alexandre Galdino"},
            }},
        ]})
        with patch.object(provider, "_fetch_html", return_value=payload):
            with self.assertRaises(provider.YouTubeLookupError) as caught:
                provider._resolve_channel("Alexandre Galdino", provider._fetch_html)
        self.assertEqual(caught.exception.reason, "ambiguous_channel")
        self.assertEqual(len(caught.exception.candidates), 2)

    def test_answer_does_not_invent_missing_publication_date(self):
        answer = provider.format_latest_video_answer({
            "channel_title": "Alexandre Galdino",
            "title": "Vídeo confirmado",
            "url": f"https://www.youtube.com/watch?v={VIDEO_ID}",
            "published_at": None,
        })
        self.assertIn("Vídeo confirmado", answer)
        self.assertIn("data exata", answer.lower())
        self.assertIn(VIDEO_ID, answer)


if __name__ == "__main__":
    unittest.main()
