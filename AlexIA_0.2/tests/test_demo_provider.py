import unittest
from backend.providers.demo import generate_reply

class DemoProviderTests(unittest.TestCase):
    def test_demo_is_identified(self):
        result = generate_reply("Teste AlexIA")
        self.assertIn("DEMONSTRAÇÃO", result)
        self.assertIn("Teste AlexIA", result)
        self.assertIn("Nenhum conteúdo foi enviado", result)

if __name__ == "__main__":
    unittest.main()
