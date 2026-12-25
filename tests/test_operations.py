"""Startup, key handling and backup checks."""

import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import manage
from shiftpin.database import Database, now_ms


class Operations(unittest.TestCase):
    def test_key_creation_and_consistent_backup(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, SHIFTPIN_DATA=tmp):
            cfg = manage.settings("demo", 8765)
            real = manage.settings("local", 8765)
            self.assertNotEqual(cfg.key, real.key)
            self.assertNotEqual(cfg.folder, real.folder)
            with self.assertRaises(FileExistsError):
                manage.new_key(cfg.folder / "local.key")
            primary = Database(cfg)
            primary.initialize()
            with primary.connection(write=True) as c:
                c.execute("INSERT INTO sessions VALUES('for-testing',1,?)", (now_ms() + 60000,))
                c.execute(
                    "UPDATE people SET face=?,enrolled_at=? WHERE id=1",
                    (primary.seal(1, bytes(512)), now_ms()),
                )
                c.execute(
                    "INSERT INTO shifts(person,store,store_name,started,in_distance,in_accuracy,in_radius) VALUES(1,1,'Test',?,2,3,100)",
                    (now_ms(),),
                )
            path = Path(tmp) / "test-backup.sqlite3"
            with patch.object(
                sys, "argv", ["manage.py", "backup", "--mode", "demo", "--path", str(path)]
            ):
                manage.main()
            restored = sqlite3.connect(path)
            try:
                self.assertEqual(restored.execute("PRAGMA integrity_check").fetchone()[0], "ok")
                self.assertEqual(restored.execute("SELECT count(*) FROM sessions").fetchone()[0], 0)
                self.assertEqual(restored.execute("SELECT count(*) FROM shifts").fetchone()[0], 1)
                self.assertEqual(
                    primary.unseal(
                        1, restored.execute("SELECT face FROM people WHERE id=1").fetchone()[0]
                    ),
                    bytes(512),
                )
            finally:
                restored.close()
            with primary.connection() as c:
                self.assertEqual(c.execute("SELECT count(*) FROM sessions").fetchone()[0], 1)

    def test_private_mode_has_no_demo_data(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, SHIFTPIN_DATA=tmp):
            db = Database(manage.settings("local", 8766))
            db.initialize()
            with db.connection() as c:
                self.assertFalse(c.execute("SELECT * FROM people").fetchone())
                self.assertFalse(c.execute("SELECT * FROM stores").fetchone())
