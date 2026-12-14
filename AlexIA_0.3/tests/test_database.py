import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.core import database


class DatabaseSchemaTests(unittest.TestCase):
    def test_message_conversation_index_is_created_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as directory:
            database_path = Path(directory) / "alexia-test.sqlite3"
            with patch.object(database, "DB_PATH", database_path), \\
                 patch.object(database, "ensure_directories"):
                database.initialize_database()
                database.initialize_database()

                with database.connect() as db:
                    indexes = {
                        row["name"]
                        for row in db.execute("PRAGMA index_list('messages')")
                    }
                    self.assertIn("idx_messages_conversation_id_id", indexes)

                    columns = [
                        row["name"]
                        for row in db.execute(
                            "PRAGMA index_info('idx_messages_conversation_id_id')"
                        )
                    ]
                    self.assertEqual(columns, ["conversation_id", "id"])


if __name__ == "__main__":
    unittest.main()
