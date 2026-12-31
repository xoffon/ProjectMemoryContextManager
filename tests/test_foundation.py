import os
from pathlib import Path
import sqlite3
import tempfile
import unittest

from pmcm.errors import Conflict, IntegrityError, NotFound, PMCMError
from pmcm.projects import Projects
from pmcm.store import APPLICATION_ID, MIGRATIONS, Store


class StoreFixture(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(dir=os.environ.get("PMCM_TEST_ROOT"))
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name).resolve()
        self.db_path = self.root / "state" / "memory.sqlite3"
        self.store = Store(self.db_path)


class FoundationTest(StoreFixture):
    def test_migration_preserves_registry_and_rejects_future_version(self):
        old = self.root / "previous.sqlite3"
        with sqlite3.connect(old) as db:
            for statement in MIGRATIONS[0]:
                db.execute(statement)
            db.execute(f"PRAGMA application_id = {APPLICATION_ID}")
            db.execute("PRAGMA user_version = 1")
            db.execute("INSERT INTO projects VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                       ("old-id", "Old Project", "old project", str(self.root), "active", "", "{}", "then", "then"))
        existing = {"id": "old-id"}
        self.assertEqual(existing["id"], Projects(Store(old)).get("Old Project")["id"])
        self.assertTrue(Store(old).doctor()["fts5"])
        with sqlite3.connect(old) as db:
            db.execute(f"PRAGMA user_version = {len(MIGRATIONS) + 1}")
        with self.assertRaises(IntegrityError):
            Store(old)

    def test_registry_scopes_metadata_and_preserves_source(self):
        a = self.root / "one"
        b = self.root / "two"
        a.mkdir()
        b.mkdir()
        (a / "source.txt").write_text("original")
        app = Projects(self.store)
        first = app.add("One", a, "description")
        second = app.add("Two", b)
        self.assertNotEqual(first["id"], second["id"])
        app.configure(first["id"], "context", {"window": 8192})
        app.set_status(first["id"], "archived")
        reopened = Projects(Store(self.db_path))
        self.assertEqual(reopened.get("one")["settings"]["context"]["window"], 8192)
        self.assertEqual(reopened.get("one")["status"], "archived")
        self.assertEqual(reopened.get(second["id"])["settings"], {})
        self.assertEqual([p["name"] for p in reopened.list()], ["One", "Two"])
        self.assertEqual(list(a.iterdir()), [a / "source.txt"])
        self.assertEqual((a / "source.txt").read_text(), "original")
        with self.assertRaises(Conflict):
            reopened.add("Duplicate", a)
        with self.assertRaises(NotFound):
            reopened.get("missing")

    def test_transactions_rollback_and_events_are_append_only(self):
        project = Projects(self.store).add("Example", self.root)
        with self.assertRaises(RuntimeError):
            with self.store.transaction(write=True) as db:
                db.execute("UPDATE projects SET name = 'Uncommitted'")
                raise RuntimeError("simulated interruption")
        self.assertEqual(Projects(self.store).get(project["id"])["name"], "Example")
        with self.assertRaises(IntegrityError):
            with self.store.transaction(write=True) as db:
                db.execute("UPDATE events SET action = 'fabricated'")

    def test_rejects_symlinked_project_roots(self):
        target = self.root / "real"
        target.mkdir()
        alias = self.root / "alias"
        alias.symlink_to(target, target_is_directory=True)
        with self.assertRaises(PMCMError):
            Projects(self.store).add("Alias", alias)
