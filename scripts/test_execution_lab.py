"""Fixed-case experimental Monty checks. Not a production execution API.

Run only in a development/test environment with the pinned lab packages.
No user/model code is accepted, no mounts or host functions are granted.
"""
from __future__ import annotations

import importlib.metadata
import os
from pathlib import Path
import sys
import sysconfig
import tempfile
import time
import unittest

from pydantic_monty import CollectStreams, Monty, MontyRuntimeError, MontyCrashedError, MontyError

VERSION = "1.7.0"
MAX_OUTPUT = 16384
LIMITS = {
    "max_memory": 32 * 1024 * 1024,
    "max_feed_duration_secs": 1.0,
    "max_recursion_depth": 100,
}


def verified_lab_binary() -> Path:
    for package in ("pydantic-monty-client", "pydantic-monty-runtime"):
        if importlib.metadata.version(package) != VERSION:
            raise RuntimeError("Unexpected Monty lab package version.")
    # Explicit path from this interpreter's environment; never search PATH.
    name = "monty.exe" if os.name == "nt" else "monty"
    return (Path(sysconfig.get_path("scripts")) / name).resolve(strict=True)


class MontyLabTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.binary = verified_lab_binary()

    def pool(self):
        return Monty(
            binary_path=self.binary,
            min_processes=1,
            max_processes=1,
            max_checkouts_per_worker=1,
            checkout_timeout=5.0,
            request_timeout=5.0,
        )

    def run_case(self, source):
        # Every run has a fresh worker/session, with no host capabilities.
        output = CollectStreams(max_bytes=MAX_OUTPUT)
        with self.pool() as pool:
            with pool.checkout(limits=dict(LIMITS)) as session:
                result = session.feed_run(source, print_callback=output)
        return result, output.output

    def test_calculation_and_print(self):
        result, output = self.run_case(
            "total = sum(i * i for i in range(1, 6))\nprint(total)\ntotal"
        )
        self.assertEqual(result, 55)
        self.assertEqual("".join(text for stream, text in output if stream == "stdout"), "55\n")
        self.assertFalse(any(stream == "stderr" for stream, _ in output))

    def test_runtime_error(self):
        with self.assertRaises(MontyRuntimeError) as error:
            self.run_case("1 / 0")
        self.assertIn("ZeroDivisionError", error.exception.display(format="type-msg"))

    def test_syntax_error(self):
        with self.assertRaises(MontyError):
            self.run_case("if True\n    print(1)")

    def test_no_file_access(self):
        # Monty uses a virtual filesystem, not the host's working directory.
        # Never chdir into a temporary directory: a worker inheriting that
        # directory can prevent its deletion on Windows (WinError 32).
        previous = Path.cwd()
        with tempfile.TemporaryDirectory(prefix="alexia-monty-lab-") as folder:
            sentinel = Path(folder) / "sentinel.txt"
            sentinel.write_text("unchanged", encoding="utf-8")
            for candidate in ("sentinel.txt", "/sentinel.txt", str(sentinel.resolve())):
                for source in (
                    f"open({candidate!r}).read()",
                    f"open({candidate!r}, 'w').write('changed')",
                ):
                    with self.subTest(source=source):
                        with self.assertRaises(MontyRuntimeError) as error:
                            self.run_case(source)
                        self.assertIn("PermissionError", error.exception.display(format="type-msg"))
                        self.assertEqual(sentinel.read_text(encoding="utf-8"), "unchanged")
                        self.assertEqual(Path.cwd(), previous)
        self.assertFalse(Path(folder).exists(), "Temporary test directory was not removed.")

    def test_no_network_or_process_modules(self):
        for module in ("socket", "subprocess"):
            with self.subTest(module=module):
                with self.assertRaises(MontyRuntimeError) as error:
                    self.run_case(f"import {module}")
                self.assertIn("ImportError", error.exception.display(format="type-msg").replace("ModuleNotFoundError", "ImportError"))

    def test_time_limit(self):
        started = time.perf_counter()
        with self.assertRaises((MontyRuntimeError, MontyCrashedError)) as error:
            self.run_case("while True:\n    pass")
        if isinstance(error.exception, MontyRuntimeError):
            self.assertIn("TimeoutError", error.exception.display(format="type-msg"))
        else:
            self.assertTrue(error.exception.timed_out)
        # Includes startup and cleanup, not only guest execution.
        self.assertLess(time.perf_counter() - started, 15.0)

    def test_memory_limit(self):
        with self.assertRaises(MontyRuntimeError) as error:
            self.run_case("'x' * 100_000_000")
        self.assertIn("MemoryError", error.exception.display(format="type-msg"))

    def test_output_limit(self):
        with self.assertRaises(MontyRuntimeError) as error:
            self.run_case("print('x' * 100_000)")
        self.assertIn("MemoryError", error.exception.display(format="type-msg"))

    def test_sessions_are_isolated(self):
        with self.pool() as pool:
            with pool.checkout(limits=dict(LIMITS)) as first:
                first.feed_run("secret = 123", print_callback=CollectStreams(max_bytes=MAX_OUTPUT))
            with pool.checkout(limits=dict(LIMITS)) as second:
                with self.assertRaises(MontyRuntimeError) as error:
                    second.feed_run("secret", print_callback=CollectStreams(max_bytes=MAX_OUTPUT))
                self.assertIn("NameError", error.exception.display(format="type-msg"))


if __name__ == "__main__":
    print(f"AlexIA execution lab: Python {sys.version.split()[0]}, {sys.platform}, Monty {VERSION}", flush=True)
    unittest.main(verbosity=2)
