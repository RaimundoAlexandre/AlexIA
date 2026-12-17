import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import portable_wasi as w


class PortableWasiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.requirements = self.root / "requirements-wasi-lab.txt"
        self.requirements.write_text("wasi-python==0.1.8", encoding="utf-8")
        self.folder = w.wheelhouse(self.root)
        self.folder.mkdir(parents=True)
        wheel = self.folder / "example-1-py3-none-any.whl"
        wheel.write_bytes(b"test")
        self.wheel = wheel
        (self.folder / "manifest.json").write_text(json.dumps({
            "requirements": w.sha(self.requirements), "wheels": {wheel.name: w.sha(wheel)}
        }), encoding="utf-8")

    def test_no_opt_in_no_preparation(self):
        with patch.object(w, "ensure") as ensure:
            self.assertFalse(w.startup(self.root))
            ensure.assert_not_called()

    def test_bundle_integrity_and_extra_wheel(self):
        self.assertTrue(w.validate_wheels(self.folder, self.requirements))
        self.wheel.write_bytes(b"corrupt")
        self.assertFalse(w.validate_wheels(self.folder, self.requirements))
        self.wheel.write_bytes(b"test")
        (self.folder / "extra.whl").write_bytes(b"unexpected")
        self.assertFalse(w.validate_wheels(self.folder, self.requirements))

    def test_ready_reuses_without_download_or_install(self):
        with patch.object(w, "ready", return_value=True), \
                patch.object(w, "pip_run") as pip:
            self.assertFalse(w.ensure(self.root))
            pip.assert_not_called()

    def test_offline_reconstruction_uses_no_index(self):
        def create_env(*args, **kwargs):
            env = self.root / ".venv-wasi"
            env.mkdir()
            (env / "pyvenv.cfg").touch()
        with patch.object(w, "ready", side_effect=[False, True]), \
                patch.object(w, "check_closed"), \
                patch.object(w.subprocess, "run", side_effect=create_env), \
                patch.object(w, "fixed_probe") as probe, \
                patch.object(w, "pip_run") as pip:
            self.assertTrue(w.ensure(self.root))
            self.assertIn("--no-index", pip.call_args_list[0].args[1])
            probe.assert_called_once_with(self.root)

    def test_failed_repair_restores_previous_environment(self):
        env = self.root / ".venv-wasi"
        env.mkdir()
        (env / "pyvenv.cfg").write_text("old", encoding="utf-8")
        def create_env(*args, **kwargs):
            env.mkdir()
            (env / "pyvenv.cfg").write_text("new", encoding="utf-8")
        with patch.object(w, "ready", return_value=False), \
                patch.object(w, "check_closed"), \
                patch.object(w.subprocess, "run", side_effect=create_env), \
                patch.object(w, "pip_run", side_effect=RuntimeError("failure")):
            with self.assertRaises(RuntimeError):
                w.ensure(self.root)
        self.assertEqual((env / "pyvenv.cfg").read_text(), "old")

    def test_explicit_offline_enable_persists_only_after_probe(self):
        with patch.object(w, "check_closed"), patch.object(w, "ensure", return_value=False), \
                patch.object(w, "fixed_probe", side_effect=[RuntimeError("failure"), None]), \
                patch.object(w, "download") as download:
            with self.assertRaises(RuntimeError):
                w.enable(self.root, offline=True)
            self.assertFalse(w.opted_in(self.root))
            w.enable(self.root, offline=True)
            self.assertTrue(w.opted_in(self.root))
            download.assert_not_called()


if __name__ == "__main__":
    unittest.main()
