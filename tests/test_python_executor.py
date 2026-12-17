import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from backend.tools import python_executor as ex


class ExecutorTests(unittest.TestCase):
    def test_disabled_by_default_and_no_fallback(self):
        with patch.dict("os.environ", {"ALEXIA_ENABLE_EXPERIMENTAL_PYTHON": "0"}), \
                patch.object(ex.subprocess, "run") as run:
            with self.assertRaises(ex.ExecutorUnavailable):
                ex.execute("print(1)")
            run.assert_not_called()

    def test_explicit_worker_contract(self):
        expected = {"stdout": "4\n", "stderr": "", "exit_code": 0,
                    "trapped": None, "truncated": False}
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            with patch.object(ex, "status", return_value={"available": True}), \
                    patch.object(ex.subprocess, "run", return_value=subprocess.CompletedProcess(
                        [], 0, json.dumps(expected), "")) as run:
                self.assertEqual(ex.execute("print(2+2)", root), expected)
                args, kwargs = run.call_args
                self.assertEqual(args[0][0], str(ex.interpreter(root)))
                self.assertEqual(args[0][1], "-I")
                self.assertEqual(json.loads(kwargs["input"])["source"], "print(2+2)")
                self.assertNotIn("shell", kwargs)
                self.assertEqual(kwargs["timeout"], ex.HOST_TIMEOUT)

    def test_timeout_and_malformed_response_release_lock(self):
        with patch.object(ex, "status", return_value={"available": True}), \
                patch.object(ex.subprocess, "run", side_effect=[
                    subprocess.TimeoutExpired("worker", 1),
                    subprocess.CompletedProcess([], 0, "{}", ""),
                ]):
            for _ in range(2):
                with self.assertRaises(ex.ExecutorUnavailable):
                    ex.execute("print(1)")
        with self.assertRaises(ValueError):
            ex.execute(" ")


if __name__ == "__main__":
    unittest.main()
