"""Regression tests cannot accidentally invoke the installed Qwen runtime."""
import unittest
from unittest.mock import patch


class OfflineRouteTestCase(unittest.TestCase):
    def run(self, result=None):
        from backend.api import routes
        # Tests of the structured protocol explicitly override these mocks.
        with (patch.object(routes, "propose_universal", return_value=None),
              patch.object(routes, "propose_public_claim", return_value=None)):
            return super().run(result)
