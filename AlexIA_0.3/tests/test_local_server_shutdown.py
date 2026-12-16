import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import psutil

from backend.providers import local


class FakeProcess:
    def __init__(self, executable, model, port, cwd):
        self.pid = 4567
        self._executable = str(executable)
        self._cwd = str(cwd)
        self._command_line = [
            str(executable),
            "--model",
            str(model),
            "--port",
            str(port),
        ]
        self.running = True
        self.terminate_calls = 0
        self.kill_calls = 0

    def exe(self):
        return self._executable

    def cmdline(self):
        return list(self._command_line)

    def cwd(self):
        return self._cwd

    def terminate(self):
        self.terminate_calls += 1
        self.running = False

    def kill(self):
        self.kill_calls += 1
        self.running = False

    def wait(self, timeout=None):
        return 0

    def is_running(self):
        return self.running


class FakePopen:
    pid = 4567
    returncode = None

    def poll(self):
        return None

    def wait(self, timeout=None):
        self.returncode = 0
        return 0


class LocalServerShutdownTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.executable = root / "Aplicativo" / "Runtime" / "llama.cpp" / "llama-server.exe"
        self.model = root / "Modelos" / "Qwen3-8B.gguf"
        self.executable.parent.mkdir(parents=True)
        self.model.parent.mkdir(parents=True)
        self.executable.touch()
        self.model.touch()

    def tearDown(self):
        self.temp.cleanup()

    def test_process_identity_requires_executable_model_port_and_working_directory(self):
        process = FakeProcess(
            self.executable,
            self.model,
            8081,
            self.executable.parent,
        )
        self.assertTrue(
            local._process_matches_server_configuration(
                process,
                self.executable,
                self.model,
                8081,
            )
        )

    def test_process_from_another_working_directory_is_not_terminated(self):
        process = FakeProcess(
            self.executable,
            self.model,
            8081,
            Path(self.temp.name) / "outro-local",
        )
        self.assertFalse(
            local._process_matches_server_configuration(
                process,
                self.executable,
                self.model,
                8081,
            )
        )

    def test_listener_lookup_rejects_multiple_process_ids(self):
        connections = [
            SimpleNamespace(
                status=psutil.CONN_LISTEN,
                laddr=SimpleNamespace(port=8081),
                pid=100,
            ),
            SimpleNamespace(
                status=psutil.CONN_LISTEN,
                laddr=SimpleNamespace(port=8081),
                pid=200,
            ),
        ]
        with patch.object(local.psutil, "net_connections", return_value=connections):
            with self.assertRaisesRegex(local.LocalModelError, "Mais de um PID"):
                local._find_listening_process(8081)

    def test_shutdown_preserves_a_process_that_does_not_match_alexia(self):
        process = FakeProcess(
            self.executable,
            self.model,
            8081,
            self.executable.parent,
        )
        with (
            patch.object(local, "_process", FakePopen()),
            patch.object(local, "load_local_config", return_value={"port": 8081}),
            patch.object(local, "_runtime_executable", return_value=self.executable),
            patch.object(local, "_model_path", return_value=self.model),
            patch.object(local.psutil, "Process", return_value=process),
            patch.object(local, "_process_matches_server_configuration", return_value=False),
        ):
            with self.assertRaisesRegex(local.LocalModelError, "foi possível comprovar"):
                local.stop_local_server()

        self.assertEqual(process.terminate_calls, 0)
        self.assertEqual(process.kill_calls, 0)

    def test_shutdown_terminates_matching_process_and_verifies_port_release(self):
        process = FakeProcess(
            self.executable,
            self.model,
            8081,
            self.executable.parent,
        )
        with (
            patch.object(local, "_process", FakePopen()),
            patch.object(local, "load_local_config", return_value={"port": 8081}),
            patch.object(local, "_runtime_executable", return_value=self.executable),
            patch.object(local, "_model_path", return_value=self.model),
            patch.object(local.psutil, "Process", return_value=process),
            patch.object(local, "_find_listening_process", return_value=None),
            patch.object(local, "_close_local_log_handle"),
        ):
            result = local.stop_local_server()

        self.assertTrue(result["stopped"])
        self.assertFalse(process.running)
        self.assertEqual(process.terminate_calls, 1)
        self.assertEqual(process.kill_calls, 0)


if __name__ == "__main__":
    unittest.main()
