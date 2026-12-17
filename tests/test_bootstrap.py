import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from scripts import bootstrap as b


class StartupTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.req = self.root / "requirements.txt"
        self.req.write_text("demo==1")
        self.env = self.root / ".venv"
        self.env.mkdir()
        (self.env / "pyvenv.cfg").write_text("old")

    def test_valid_never_installs_or_downloads(self):
        with patch.object(b, "ready", return_value=True), patch.object(subprocess, "run") as run:
            b.prepare(self.root)
            run.assert_not_called()

    def test_offline_never_uses_index(self):
        with patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 1)) as run:
            with self.assertRaises(RuntimeError):
                b.install(Path("python"), self.req, self.root, True)
            run.assert_called_once()
            self.assertIn("--no-index", run.call_args.args[0])

    def test_previous_environment_survives_failure(self):
        with (patch.object(b, "ready", return_value=False),
              patch.object(b.socket, "socket") as sock, patch.object(subprocess, "run", side_effect=OSError)):
            sock.return_value.__enter__.return_value.connect_ex.return_value = 1
            with self.assertRaises(OSError):
                b.prepare(self.root)
        self.assertEqual((self.env / "pyvenv.cfg").read_text(), "old")

    def test_offline_cache_bound_to_requirements(self):
        path = b.wheel_folder(self.root, self.req)
        self.req.write_text("demo==2")
        self.assertNotEqual(path, b.wheel_folder(self.root, self.req))
