"""Compare a packaged CPython/WASI guest with Monty on trusted fixed cases.

Development experiment only. No user source, host grants, callback, persistent
guest root, cache files or fallback to native execution.
"""
from __future__ import annotations

import importlib.metadata
import os
from pathlib import Path
import tempfile
import time
import unittest

from wasi_python import run

MIB = 1024 ** 2
OUTPUT = 16384


def fixed_run(source, *, deadline=10.0, memory=256 * MIB, fuel=None):
    started = time.perf_counter()
    result = run(
        ["-c", source],
        root=False,
        grants=(),
        mounts=(),
        import_path=(),
        env={},
        stdin=b"",
        host=None,
        tools=None,
        cache_dir=False,
        memory_bytes=memory,
        deadline_s=deadline,
        output_bytes=OUTPUT,
        fuel=fuel,
    )
    print(f"Wall time including setup: {(time.perf_counter() - started) * 1000:.1f} ms",
          flush=True)
    return result


class WasiLabTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        for name, expected in (("wasi-python", "0.1.8"), ("wasmtime", "51.0.0")):
            if importlib.metadata.version(name) != expected:
                raise RuntimeError(f"Unexpected {name} version")

    def success(self, code, expected):
        result = fixed_run(code)
        self.assertIsNone(result.trapped, result)
        self.assertEqual(result.exit_code, 0, result.stderr)
        self.assertEqual(result.stdout, expected)
        self.assertFalse(result.truncated)
        return result

    def test_calculation(self):
        self.success("print(sum(i*i for i in range(10000)))", b"333283335000\n")

    def test_standard_library(self):
        self.success("from decimal import Decimal\nprint(Decimal('0.1')+Decimal('0.2'))",
                     b"0.3\n")

    def test_scientific_packages(self):
        self.success(
            "import numpy as np\nimport pandas as pd\n"
            "from PIL import Image\n"
            "print(int(np.array([1,2,3]).sum()))\n"
            "print(int(pd.Series([1,2,3]).sum()))\n"
            "print(Image.new('RGB', (2,3)).size)",
            b"6\n6\n(2, 3)\n",
        )

    def test_runtime_error(self):
        result = fixed_run("1/0")
        self.assertNotEqual(result.exit_code, 0)
        self.assertIn(b"ZeroDivisionError", result.stderr)

    def test_no_host_access(self):
        key = "ALEXIA_WASI_LAB_SENTINEL"
        old = os.environ.get(key)
        os.environ[key] = "host-only"
        try:
            with tempfile.TemporaryDirectory(prefix="alexia-wasi-lab-") as folder:
                sentinel = Path(folder) / "sentinel.txt"
                sentinel.write_text("unchanged", encoding="utf-8")
                path = str(sentinel.resolve())
                code = (
                    "import os\n"
                    f"assert {key!r} not in os.environ\n"
                    f"for mode in ('r', 'w'):\n"
                    f"    try:\n        with open({path!r}, mode): pass\n"
                    "    except OSError: pass\n"
                    "    else: raise AssertionError('host path accessible')\n"
                    "print('blocked')"
                )
                self.success(code, b"blocked\n")
                self.assertEqual(sentinel.read_text(encoding="utf-8"), "unchanged")
        finally:
            if old is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = old

    def test_no_network_or_process(self):
        code = (
            "try:\n    import socket\n    s = socket.socket()\n"
            "except (ImportError, OSError, NotImplementedError): pass\n"
            "else:\n    s.close()\n    raise AssertionError('socket available')\n"
            "try:\n    import subprocess\n    subprocess.run(['alexia-nonexistent-lab-program'])\n"
            "except (ImportError, OSError, NotImplementedError): pass\n"
            "else: raise AssertionError('process available')\n"
            "print('blocked')"
        )
        self.success(code, b"blocked\n")

    def test_execution_deadline(self):
        result = fixed_run("while True: pass", deadline=1.0)
        self.assertEqual(result.trapped, "deadline")

    def test_memory_limit(self):
        result = fixed_run("x = bytearray(512 * 1024 * 1024)", memory=128 * MIB)
        self.assertTrue(result.trapped or result.exit_code not in (0, None), result)

    def test_output_bound(self):
        result = fixed_run("print('x' * 100000)")
        self.assertLessEqual(len(result.stdout), OUTPUT)
        self.assertIn("stdout", result.truncated)

    def test_independent_calls(self):
        self.success("secret = 123\nprint(secret)", b"123\n")
        result = fixed_run("print(secret)")
        self.assertIn(b"NameError", result.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
