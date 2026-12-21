import hashlib
from pathlib import Path
import shutil
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException

from offline_routes import OfflineRouteTestCase
from backend.api import routes
from backend.tools import browser_python as bp, python_requests as req


class BrowserPythonTests(OfflineRouteTestCase):
    def test_pasted_python_stays_one_program_in_browser_only(self):
        program = ("def sum(a, b):\n    return (a + b)\n\n"
                   "a = int(input('Enter 1st number: '))\n"
                   "b = int(input('Enter 2nd number: '))\n\n"
                   "print(f'Sum of {a} and {b} is {sum(a, b)}')")
        for code in (program, "print('Olá, mundo!')", "def dobro(n):\n    return 2*n",
                     "# exemplo\n" + program, "for i in range(3):\n    print(i)"):
            for text in (code, "```python\n" + code + "\n```", "~~~py\n" + code + "\n~~~"):
                with self.subTest(text=text):
                    self.assertEqual(req.console_source(text), code)
                    self.assertIsNone(req.extract(text))
                    self.assertEqual(req.console_answer(code, authorized=True),
                                     "```python\n" + code + "\n```")

    def test_not_a_standalone_program(self):
        for text in ("5 + 3", "bom dia", "print", "print(1) funciona?", "print(1)\nExplique",
                     "O que faz este código?\n```python\nprint(123)\n```",
                     "```python\nprint(1)\n```\n```python\nprint(2)\n```",
                     "```js\nprint(3)\n```", "print(1)\n" + "#"*16001, "input de dados"):
            with self.subTest(text=text[:80]):
                self.assertIsNone(req.console_source(text))

    def test_print_and_interactive_example_preserve_source(self):
        code = "a = int(input('1: '))\nb = int(input('2: '))\nprint(a + b)"
        for prompt in ("testa esse codigo,\n", "execute código Python:\n", "Rode o seguinte Python:\n"):
            self.assertEqual(req.console_source(prompt + code), code)
        self.assertEqual(req.console_source("Teste Python: print(123)"), "print(123)")
        self.assertEqual(req.console_answer(code, authorized=True), f"```python\n{code}\n```")
        self.assertNotIn(code, req.console_answer(code, authorized=False))

    def test_ambiguous_requests_and_multiple_blocks_do_not_run(self):
        for question in ("Por que print(1) funciona?", "Teste esse código,\nalert(1)",
                         "Não execute Python: print(4)", "Teste este código JavaScript: print(4)"):
            self.assertIsNone(req.console_source(question))
        self.assertEqual(req.console_source("testa esse codigo,\n```python\nprint(4)\n```\n```python\nprint(5)\n```"), "")

    def test_checkout_works_without_preparation_network_or_extraction(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(bp.urllib.request, "urlopen") as fetch:
            root = Path(tmp) / "Cópia portátil"
            path = bp.bundle(root)
            path.parent.mkdir(parents=True)
            shutil.copyfile(bp.bundle(), path)
            self.assertTrue(bp.available(root))
            for name, digest in bp.FILES.items():
                self.assertEqual(hashlib.sha256(bp.runtime_file(name, root)).hexdigest(), digest)
            for name in ("../package.json", "console.html", "pyodide.js", "x/pyodide.mjs"):
                with self.assertRaises(ValueError):
                    bp.runtime_file(name, root)
            bp.prepare(root, offline=True)
            bp.prepare(root)
            self.assertFalse(bp.folder(root).exists())
            path.write_bytes(b"corrupt")
            with self.assertRaisesRegex(ValueError, "Pacote Pyodide"):
                bp.runtime_file("pyodide.mjs", root)
            with self.assertRaises(ValueError):
                bp.prepare(root)
            fetch.assert_not_called()

    def test_legacy_install_and_incomplete_folder(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(bp.urllib.request, "urlopen") as fetch:
            root = Path(tmp)
            self.assertFalse(bp.available(root))
            fetch.return_value.__enter__.return_value.read.return_value = bp.bundle().read_bytes()
            bp.prepare(root)
            fetch.assert_called_once_with(bp.URL, timeout=60)
            self.assertTrue(bp.available(root))
            bp.prepare(root, offline=True)
            self.assertEqual(bp.runtime_file("pyodide.mjs", root), bp.runtime_file("pyodide.mjs"))
            (bp.folder(root) / "pyodide.mjs").unlink()
            self.assertFalse(bp.available(root))
            with self.assertRaises(ValueError):
                bp.runtime_file("pyodide.mjs", root)
            self.assertEqual(fetch.call_count, 1)

    def test_missing_or_corrupt_runtime_never_downloaded_offline(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(bp.urllib.request, "urlopen") as fetch:
            root = Path(tmp)
            with self.assertRaises(ValueError):
                bp.prepare(root, offline=True)
            bp.folder(root).mkdir(parents=True)
            path = bp.folder(root) / "pyodide.mjs"
            path.write_bytes(b"broken")
            with self.assertRaises(ValueError):
                bp.prepare(root)
            with self.assertRaises(ValueError):
                bp.checked_file(bp.folder(root), "../example")
            fetch.assert_not_called()
            self.assertEqual(path.read_bytes(), b"broken")

    def test_unverified_package_is_rejected_before_installation(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(bp.urllib.request, "urlopen") as fetch:
            fetch.return_value.__enter__.return_value.read.return_value = b"wrong"
            with self.assertRaises(ValueError):
                bp.prepare(Path(tmp))
            self.assertFalse(bp.folder(Path(tmp)).exists())

    def test_console_requires_active_tab_local_provider_and_runtime(self):
        request = SimpleNamespace(headers={"x-alexia-session": "test"})
        for active, provider, installed, status in (
            (False, "local", True, 423), (True, "demo", True, 403), (True, "local", False, 503),
            (True, "local", True, 200),
        ):
            with (patch.object(routes.tab_sessions, "is_active_token", return_value=active),
                  patch.object(routes, "get_config", return_value={"provider": provider}),
                  patch.object(bp, "available", return_value=installed)):
                if status == 200:
                    self.assertIn(bp.VERSION, routes.browser_python_status(request)["worker"])
                else:
                    with self.assertRaises(HTTPException) as caught:
                        routes.browser_python_status(request)
                    self.assertEqual(caught.exception.status_code, status)
