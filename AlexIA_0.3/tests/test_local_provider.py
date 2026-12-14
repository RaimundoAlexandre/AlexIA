import unittest
from unittest.mock import patch
from pathlib import Path

from backend.providers.local import (
    _DEFAULTS,
    _effective_threads,
    _trim_history,
    load_local_config,
)


class LocalProviderTests(unittest.TestCase):
    def test_initial_profile_is_configurable(self):
        self.assertEqual(_DEFAULTS["context_size"], 4096)
        self.assertEqual(_DEFAULTS["gpu_layers"], 16)

    def test_threads_are_detected_automatically(self):
        with patch("backend.providers.local.os.cpu_count", return_value=12):
            self.assertEqual(_effective_threads({"threads": 0}), 10)

    def test_manual_thread_count_is_respected(self):
        self.assertEqual(_effective_threads({"threads": 5}), 5)

    def test_history_keeps_latest_messages_within_budget(self):
        history = [
            {"role": "user", "content": "pergunta antiga"},
            {"role": "assistant", "content": "resposta antiga"},
            {"role": "user", "content": "pergunta atual"},
        ]
        trimmed = _trim_history(history, 20)
        self.assertLessEqual(sum(len(item["content"]) for item in trimmed), 20)
        self.assertEqual(trimmed[-1]["content"], "pergunta atual")

    def test_model_path_is_relative_for_portability(self):
        self.assertFalse(Path(_DEFAULTS["model_path"]).is_absolute())

    def test_config_defaults_are_loaded(self):
        with patch("backend.providers.local.LOCAL_CONFIG_PATH") as config_path:
            config_path.exists.return_value = False
            config = load_local_config()
        self.assertEqual(config["port"], 8081)
        self.assertEqual(config["threads"], 0)


if __name__ == "__main__":
    unittest.main()
