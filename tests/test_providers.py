import unittest

from backend.providers.demo import generate_reply


class ProviderTests(unittest.TestCase):
    def test_demo_provider_is_explicit(self):
        answer = generate_reply("Olá AlexIA")
        self.assertIn("DEMONSTRAÇÃO", answer)
        self.assertIn("Olá AlexIA", answer)
        self.assertIn("Modelo local", answer)


if __name__ == "__main__":
    unittest.main()
