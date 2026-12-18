import unittest
from dataclasses import dataclass
from unittest.mock import patch

from backend.research.cache import ResearchCache, cache_allowed, cache_key


@dataclass(frozen=True)
class Result:
    sources: tuple


class ResearchCacheTests(unittest.TestCase):
    def setUp(self):
        self.cache = ResearchCache(limit=2, ttl=10)
        self.result = Result(({"url": "https://example.org", "details": {"value": 1}},))

    def test_key_distinguishes_case_provider_topic_and_model(self):
        keys = [cache_key("youtube", "UCabc", "id"),
                cache_key("youtube", "UCAbc", "id"),
                cache_key("youtube", "UCabc", "name"),
                cache_key("tavily", "UCabc", "general"),
                cache_key("tavily", "UCabc", "currency"),
                cache_key("google", "UCabc", "general", "model-a"),
                cache_key("google", "UCabc", "general", "model-b")]
        self.assertEqual(len(set(keys)), len(keys))
        self.assertEqual(keys[0], cache_key("youtube", "UCabc", "id"))

    def test_policy_bypasses_authorized_and_current_queries(self):
        for topic in ("general", "programming", "youtube_channel", "currency", "current_information"):
            with self.subTest(topic=topic):
                self.assertFalse(cache_allowed(topic, True))
                self.assertEqual(cache_allowed(topic, False), topic not in {"currency", "current_information"})

    def test_expiry_does_not_extend_on_read(self):
        with patch("backend.research.cache.time.monotonic", side_effect=[100, 109.9, 110]):
            self.cache.put("a", self.result)
            self.assertEqual(self.cache.get("a"), self.result)
            self.assertIsNone(self.cache.get("a"))
        self.assertEqual(len(self.cache), 0)

    def test_empty_results_are_not_cached(self):
        self.cache.put("a", Result(()))
        self.assertIsNone(self.cache.get("a"))
        self.assertEqual(len(self.cache), 0)

    def test_nested_data_is_isolated_from_writers_and_readers(self):
        self.cache.put("a", self.result)
        self.result.sources[0]["details"]["value"] = 2
        returned = self.cache.get("a")
        self.assertEqual(returned.sources[0]["details"]["value"], 1)
        returned.sources[0]["details"]["value"] = 3
        self.assertEqual(self.cache.get("a").sources[0]["details"]["value"], 1)

    def test_capacity_and_replacing_existing_key(self):
        with patch("backend.research.cache.time.monotonic", side_effect=[1, 2, 3, 4, 5, 6, 7]):
            self.cache.put("a", self.result)
            self.cache.put("b", self.result)
            self.cache.put("b", self.result)
            self.assertEqual(len(self.cache), 2)
            self.assertEqual(self.cache.get("a"), self.result)
            self.cache.put("c", self.result)
            self.assertIsNone(self.cache.get("a"))
            self.assertEqual(self.cache.get("b"), self.result)
        self.assertEqual(len(self.cache), 2)

    def test_insert_prunes_expired_entries(self):
        with patch("backend.research.cache.time.monotonic", side_effect=[1, 2, 20, 21]):
            self.cache.put("a", self.result)
            self.cache.put("b", self.result)
            self.cache.put("c", self.result)
            self.assertEqual(len(self.cache), 1)
            self.assertEqual(self.cache.get("c"), self.result)
        self.cache.clear()
        self.assertEqual(len(self.cache), 0)


if __name__ == "__main__":
    unittest.main()
