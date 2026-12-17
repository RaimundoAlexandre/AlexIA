import unittest
from unittest.mock import patch
from backend.research import favicons


class FaviconTests(unittest.TestCase):
    def setUp(self):
        favicons.fetch_favicon.cache_clear()

    def tearDown(self):
        favicons.fetch_favicon.cache_clear()

    def test_reject_invalid_and_local_names(self):
        for host in ("localhost", "127.0.0.1", "192.168.1.1", "example.com:443",
                     "user@example.com", "test.local", "x.com/path", "x.com\n"):
            with self.subTest(host=host), self.assertRaises(ValueError):
                favicons.public_hostname(host)

    @patch("backend.research.favicons.socket.getaddrinfo")
    def test_reject_private_or_mixed_dns(self, lookup):
        lookup.return_value = [(None, None, None, None, ("93.184.216.34", 443)),
                               (None, None, None, None, ("127.0.0.1", 443))]
        with self.assertRaises(ValueError):
            favicons._public_address("example.com")

    def test_redirect_stays_same_https_host_without_query(self):
        self.assertEqual(favicons._same_site_path("example.com", "/assets/icon.png?track=1"), "/assets/icon.png")
        for href in ("https://other.com/icon.png", "http://example.com/icon.png",
                     "//127.0.0.1/icon", "https://example.com:444/icon", "/foo\nbar"):
            self.assertIsNone(favicons._same_site_path("example.com", href))

    @patch("backend.research.favicons._fetch")
    @patch("backend.research.favicons._public_address", return_value="93.184.216.34")
    def test_icon_then_cache(self, resolve, fetch):
        fetch.side_effect = [b"", b"\x89PNG\r\n\x1a\n"]
        self.assertTrue(favicons.fetch_favicon("example.com").startswith("data:image/png;base64,"))
        favicons.fetch_favicon("example.com")
        self.assertEqual(fetch.call_count, 2)
        fetch.assert_called_with("example.com", "93.184.216.34", "/favicon.ico", favicons.MAX_ICON)

    @patch("backend.research.favicons._fetch")
    @patch("backend.research.favicons._public_address", return_value="93.184.216.34")
    def test_discover_same_site_icon(self, resolve, fetch):
        fetch.side_effect = [b'<link rel="icon" href="/assets/logo.png">', b"\x89PNG\r\n\x1a\n"]
        self.assertIsNotNone(favicons.fetch_favicon("example.com"))
        self.assertEqual(fetch.call_args.args[2], "/assets/logo.png")

    @patch("backend.research.favicons._fetch")
    @patch("backend.research.favicons._public_address", return_value="93.184.216.34")
    def test_svg_and_cross_site_icons_fall_back(self, resolve, fetch):
        fetch.side_effect = [b'<link rel="icon" href="https://other.com/favicon.png">', b"<svg/>"]
        self.assertIsNone(favicons.fetch_favicon("example.com"))
        self.assertEqual(fetch.call_count, 2)
