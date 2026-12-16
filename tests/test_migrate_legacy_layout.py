import tempfile
import unittest
from pathlib import Path

from scripts.migrate_legacy_layout import migrate_legacy_layout


class LegacyLayoutMigrationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.legacy = self.root / "AlexIA_0.3"

    def tearDown(self):
        self.temporary.cleanup()

    @staticmethod
    def no_ports_open(_port):
        return False

    def test_moves_virtualenv_env_database_model_runtime_and_merges_directories(self):
        (self.legacy / ".venv" / "Scripts").mkdir(parents=True)
        (self.legacy / ".venv" / "Scripts" / "python.exe").write_bytes(b"python")
        (self.legacy / ".env").write_text("TAVILY_API_KEY=local-secret", encoding="utf-8")
        (self.legacy / "data").mkdir()
        (self.legacy / "data" / "alexia.sqlite3").write_bytes(b"sqlite-database")
        (self.legacy / "Modelos" / "Geral").mkdir(parents=True)
        (self.legacy / "Modelos" / "Geral" / "model.gguf").write_bytes(b"gguf")
        (self.legacy / "Aplicativo" / "Runtime" / "llama.cpp").mkdir(parents=True)
        (self.legacy / "Aplicativo" / "Runtime" / "llama.cpp" / "llama-server.exe").write_bytes(b"runtime")

        (self.root / "data").mkdir()
        (self.root / "data" / ".gitkeep").write_text("", encoding="utf-8")
        (self.root / "Modelos" / "Geral").mkdir(parents=True)
        (self.root / "Modelos" / "Geral" / ".gitkeep").write_text("", encoding="utf-8")

        result = migrate_legacy_layout(self.root, port_checker=self.no_ports_open)

        self.assertEqual(result["status"], "migrated")
        self.assertTrue((self.root / ".venv" / "Scripts" / "python.exe").is_file())
        self.assertEqual(
            (self.root / ".env").read_text(encoding="utf-8"),
            "TAVILY_API_KEY=local-secret",
        )
        self.assertEqual(
            (self.root / "data" / "alexia.sqlite3").read_bytes(),
            b"sqlite-database",
        )
        self.assertEqual(
            (self.root / "Modelos" / "Geral" / "model.gguf").read_bytes(),
            b"gguf",
        )
        self.assertTrue(
            (self.root / "Aplicativo" / "Runtime" / "llama.cpp" / "llama-server.exe").is_file()
        )
        self.assertFalse(self.legacy.exists())

    def test_conflicting_destination_aborts_before_moving_anything(self):
        (self.legacy / "data").mkdir(parents=True)
        (self.legacy / "data" / "alexia.sqlite3").write_bytes(b"old-database")
        (self.legacy / ".env").write_text("KEY=old", encoding="utf-8")
        (self.root / "data").mkdir()
        (self.root / "data" / "alexia.sqlite3").write_bytes(b"different-database")

        with self.assertRaisesRegex(FileExistsError, "Conflito de migração"):
            migrate_legacy_layout(self.root, port_checker=self.no_ports_open)

        self.assertTrue((self.legacy / ".env").is_file())
        self.assertTrue((self.legacy / "data" / "alexia.sqlite3").is_file())
        self.assertFalse((self.root / ".env").exists())
        self.assertEqual(
            (self.root / "data" / "alexia.sqlite3").read_bytes(),
            b"different-database",
        )

    def test_active_local_service_blocks_migration(self):
        self.legacy.mkdir(parents=True)
        (self.legacy / ".env").write_text("KEY=value", encoding="utf-8")

        def port_is_busy(port):
            return port == 8081

        with self.assertRaisesRegex(RuntimeError, "portas 8081"):
            migrate_legacy_layout(self.root, port_checker=port_is_busy)

        self.assertTrue((self.legacy / ".env").is_file())
        self.assertFalse((self.root / ".env").exists())

    def test_identical_destination_file_is_deduplicated(self):
        (self.legacy / "Logs").mkdir(parents=True)
        (self.legacy / "Logs" / "server.log").write_text("same-log", encoding="utf-8")
        (self.root / "Logs").mkdir()
        (self.root / "Logs" / "server.log").write_text("same-log", encoding="utf-8")

        result = migrate_legacy_layout(self.root, port_checker=self.no_ports_open)

        self.assertEqual(result["deduplicated_items"], 1)
        self.assertEqual(
            (self.root / "Logs" / "server.log").read_text(encoding="utf-8"),
            "same-log",
        )
        self.assertFalse(self.legacy.exists())

    def test_missing_legacy_directory_is_a_safe_noop(self):
        result = migrate_legacy_layout(self.root, port_checker=self.no_ports_open)

        self.assertEqual(result["status"], "not_needed")
        self.assertFalse(self.legacy.exists())


if __name__ == "__main__":
    unittest.main()
