import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import date
from pathlib import Path
from unittest.mock import patch

from backend.core.database import initialize_database
from backend.providers import local
from scripts import activate_semantic_v7 as activation


class ActivationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / "data").mkdir()
        (self.root / "Configuracoes").mkdir()
        self.db = self.root / "data" / "alexia.sqlite3"
        self.override = self.root / "Configuracoes" / "local_model.override.json"
        self.base = self.override.with_name("local_model.json")
        self.base.write_text('{"port":8081,"context_size":4096,"temperature":0.7}')
        initialize_database(self.db)
        day = date.today().isoformat()
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("INSERT INTO conversations(title) VALUES('original')")
            db.execute("INSERT INTO messages(conversation_id,role,content) VALUES(1,'user','mensagem original')")
            row = ("tecnologia","software","python","public_creator",json.dumps("Guido van Rossum"),
                   json.dumps(["https://en.wikipedia.org/wiki/Python","https://www.britannica.com/topic/Python"]),day)
            db.execute("INSERT INTO sinapse_learned_facts VALUES(?,?,?,?,?,?,?,?,?)",(*row,day,"verified"))
            db.execute("INSERT INTO sinapse_learned_events VALUES(?,?,?,?,?,?,?,?)",(*row,"accepted"))
            db.execute("UPDATE settings SET value='hybrid' WHERE key='mode'")
        self.source = self.root / "lab" / activation.MODEL
        self.source.parent.mkdir()
        self.source.write_bytes(b"test model")
        self.addCleanup(patch.stopall)
        patch.object(activation,"check_stopped").start()
        patch.object(local,"_inspect_model_file",side_effect=lambda p: {"looks_complete": p.is_file()}).start()

    def test_backup_migration_activation_and_repeat(self):
        with closing(sqlite3.connect(self.db)) as db:
            before = activation.snapshot(db)
        result = activation.activate(self.root,self.source,{"port":8081})
        self.assertEqual(result["status"],"ativado")
        self.assertEqual(result["v7_facts"],1)
        with closing(sqlite3.connect(result["backup"])) as db:
            self.assertEqual(activation.snapshot(db),before)
            self.assertIsNone(db.execute("SELECT 1 FROM sqlite_master WHERE name='sinapse_v7_facts'").fetchone())
        with closing(sqlite3.connect(self.db)) as db:
            now=activation.snapshot(db)
            self.assertEqual({k:v for k,v in now.items() if k!="settings"},
                             {k:v for k,v in before.items() if k!="settings"})
            settings=dict(db.execute("SELECT key,value FROM settings"))
            self.assertEqual(settings["mode"],"hybrid")
            self.assertEqual(settings["provider"],"local")
            self.assertEqual(settings["sinapse_enabled"],"true")
        with patch.object(local,"LOCAL_CONFIG_PATH",self.base):
            cfg=local.load_local_config()
            self.assertTrue(cfg["semantic_v7_enabled"])
            self.assertEqual(cfg["context_size"],4096)
            self.assertEqual(cfg["temperature"],0.7)
            self.assertEqual(cfg["model_path"],"Modelos/Geral/"+activation.MODEL)
        again=activation.activate(self.root,None,{"port":8081})
        self.assertEqual(again["migration"]["status"],"unchanged")
        self.assertEqual(again["v7_facts"],1)

    def test_missing_model_does_not_migrate_or_activate(self):
        with self.assertRaises(RuntimeError):
            activation.activate(self.root,None,{"port":8081})
        self.assertFalse(self.override.exists())
        with closing(sqlite3.connect(self.db)) as db:
            self.assertIsNone(db.execute("SELECT 1 FROM sqlite_master WHERE name='sinapse_v7_facts'").fetchone())
        self.assertEqual(len(list((self.root/"data"/"backups").glob("*/alexia.sqlite3"))),1)

    def test_invalid_database_rejected(self):
        self.db.write_bytes(b"invalid")
        with self.assertRaises(sqlite3.DatabaseError):
            activation.activate(self.root,self.source,{"port":8081})
        self.assertFalse(self.override.exists())

    def test_failed_override_does_not_change_settings(self):
        with closing(sqlite3.connect(self.db)) as db:
            before=dict(db.execute("SELECT key,value FROM settings"))
        with patch.object(activation,"atomic_bytes",side_effect=OSError("test")):
            with self.assertRaises(OSError):
                activation.activate(self.root,self.source,{"port":8081})
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(dict(db.execute("SELECT key,value FROM settings")),before)
        self.assertFalse(self.override.exists())
