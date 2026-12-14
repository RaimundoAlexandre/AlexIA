import unittest

from backend.security.origin import is_trusted_browser_origin


class BrowserOriginTests(unittest.TestCase):
    def test_allows_same_origin_loopback_addresses(self):
        self.assertTrue(
            is_trusted_browser_origin(
                "http://127.0.0.1:8765",
                None,
                "127.0.0.1:8765",
            )
        )
        self.assertTrue(
            is_trusted_browser_origin(
                "http://localhost:8765",
                None,
                "localhost:8765",
            )
        )

    def test_rejects_external_or_null_origins(self):
        self.assertFalse(
            is_trusted_browser_origin(
                "https://example.com",
                None,
                "127.0.0.1:8765",
            )
        )
        self.assertFalse(
            is_trusted_browser_origin(
                "null",
                None,
                "127.0.0.1:8765",
            )
        )

    def test_checks_referer_when_origin_is_absent(self):
        self.assertTrue(
            is_trusted_browser_origin(
                None,
                "http://127.0.0.1:8765/settings",
                "127.0.0.1:8765",
            )
        )
        self.assertFalse(
            is_trusted_browser_origin(
                None,
                "https://example.com/attack",
                "127.0.0.1:8765",
            )
        )

    def test_rejects_unapproved_host_even_when_origin_matches_it(self):
        self.assertFalse(
            is_trusted_browser_origin(
                "http://attacker.example:8765",
                None,
                "attacker.example:8765",
            )
        )

    def test_allows_non_browser_local_clients_without_origin_headers(self):
        self.assertTrue(
            is_trusted_browser_origin(
                None,
                None,
                "127.0.0.1:8765",
            )
        )

    def test_rejects_non_browser_clients_with_unapproved_host(self):
        self.assertFalse(
            is_trusted_browser_origin(
                None,
                None,
                "attacker.example:8765",
            )
        )


if __name__ == "__main__":
    unittest.main()
