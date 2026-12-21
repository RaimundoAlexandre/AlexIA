import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from scripts import update_package as up


class UpdatePackageTests(unittest.TestCase):
    def test_verify_apply_rollback_and_protect_data(self):
        with tempfile.TemporaryDirectory() as folder:
            # Windows pode abreviar o caminho temporário em formato 8.3.
            root = Path(folder).resolve()
            (root / "backend").mkdir()
            (root / "data").mkdir()
            (root / "data/db").write_bytes(b"private")
            old = b'version = "0.4.5"\n'
            new = b'version = "0.4.6"\n'
            (root / "pyproject.toml").write_bytes(old)
            package = root / "update.zip"
            files = [("pyproject.toml", old, new), ("backend/new.py", None, b"pass\n")]
            manifest = {"format": 1, "from": "0.4.5", "to": "0.4.6",
                        "files": [{"path": p, "before": up.digest(a) if a is not None else None,
                                   "sha256": up.digest(b)} for p, a, b in files]}
            with zipfile.ZipFile(package, "w") as z:
                z.writestr("manifest.json", json.dumps(manifest))
                for p, _, b in files:
                    z.writestr("files/" + p, b)
            sha = hashlib.sha256(package.read_bytes()).hexdigest()
            with self.assertRaises(ValueError):
                up.plan(root, package, "0"*64)
            self.assertEqual(len(up.plan(root, package, sha)), 2)
            with patch.object(up, "require_closed"):
                tx = up.apply(root, package, sha)
            self.assertEqual((root / "pyproject.toml").read_bytes(), new)
            self.assertEqual((root / "backend/new.py").read_bytes(), b"pass\n")
            up.restore(root, tx)
            self.assertEqual((root / "pyproject.toml").read_bytes(), old)
            self.assertFalse((root / "backend/new.py").exists())
            self.assertEqual((root / "data/db").read_bytes(), b"private")
            for path in ("data/db", "../backend/x.py", "backend/../x.py", "backend/CON.py",
                         "backend/x.py:stream", "scripts/update_package.py"):
                with self.subTest(path=path), self.assertRaises(ValueError):
                    up.checked_path(root, path)


if __name__ == "__main__":
    unittest.main()
