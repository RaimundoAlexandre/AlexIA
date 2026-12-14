import json
import unittest
from unittest.mock import patch
from pathlib import Path

from backend.providers.local import (
    _DEFAULTS,
    _SYSTEM_PROMPT,
    _effective_threads,
    _trim_history,
    load_local_config,
    generate_reply,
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

    def test_system_prompt_defines_adaptive_generalist_behavior(self):
        self.assertIn("generalista", _SYSTEM_PROMPT.lower())
        self.assertIn("não siga um perfil", _SYSTEM_PROMPT.lower())
        self.assertIn("seja breve quando a pergunta for simples", _SYSTEM_PROMPT.lower())
        self.assertIn("não invente fatos", _SYSTEM_PROMPT.lower())

    def test_system_prompt_does_not_force_didactic_style(self):
        self.assertIn("não transforme toda resposta em aula", _SYSTEM_PROMPT.lower())

    def test_system_prompt_requires_memory_evidence_verification(self):
        self.assertIn("índice do histórico", _SYSTEM_PROMPT.lower())
        self.assertIn("evidência", _SYSTEM_PROMPT.lower())
        self.assertIn("origem original", _SYSTEM_PROMPT.lower())
        self.assertIn("ator e evidência", _SYSTEM_PROMPT.lower())

    def test_generate_reply_includes_structured_memory_as_system_context(self):
        class FakeResponse:
            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc_value, traceback):
                return False

            def read(self):
                return json.dumps({
                    "choices": [{"message": {"content": "Resposta de teste"}}]
                }).encode("utf-8")

        memory_context = (
            "CONTEXTO ESTRUTURADO\n"
            "- [CONFIRMED | constraint] Sem login na primeira versão."
        )
        with patch("backend.providers.local.load_local_config", return_value=dict(_DEFAULTS)), \
             patch("backend.providers.local.ensure_local_server"), \
             patch("backend.providers.local.urllib.request.urlopen", return_value=FakeResponse()) as mocked_open:
            answer = generate_reply(
                [{"role": "user", "content": "Vamos continuar o projeto."}],
                memory_context=memory_context,
            )

        self.assertEqual(answer, "Resposta de teste")
        request = mocked_open.call_args.args[0]
        payload = json.loads(request.data.decode("utf-8"))
        self.assertEqual(payload["messages"][0]["role"], "system")
        self.assertIn("Sem login", payload["messages"][0]["content"])
        self.assertEqual(payload["messages"][1]["role"], "user")



if __name__ == "__main__":
    unittest.main()
