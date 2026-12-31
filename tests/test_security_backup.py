import json

from pmcm.archives import Archives
from pmcm.backup import Backup
from pmcm.errors import Conflict, IntegrityError, NotFound, PMCMError
from pmcm.projects import Projects
from pmcm.records import Records
from pmcm.requirements import Requirements
from pmcm.security import redact, safe_command
from pmcm.tasks import Tasks
from pmcm.util import scoped_path
from test_foundation import StoreFixture


class BackupTest(StoreFixture):
    def setUp(self):
        super().setUp()
        self.source = self.root / "one"
        self.source.mkdir()
        self.destination = self.root / "two"
        self.destination.mkdir()
        self.projects = Projects(self.store)
        self.projects.add("One", self.source)
        self.records = Records(self.store)
        self.backup = Backup(self.store)

    def test_restore_retains_revisions_originals_and_events(self):
        baseline = self.source / "baseline.json"
        baseline.write_text('{"requirements":[{"id":"R1","text":"Original requirement"}]}')
        imported = Requirements(self.store).import_source("One", baseline)
        old = self.records.put("One", "note", "Old", "Memory history.")
        self.records.put("One", "note", "New", "Searchable restore marker", record_id=old["id"])
        archive = self.source / "archive.jsonl"
        archive.write_text('{"session_id":"sample","role":"user","content":"restore conversation"}\n')
        Archives(self.store).import_source("One", archive)
        out = self.root / "bundle.jsonl"
        self.backup.export("One", out)
        contents = out.read_bytes()
        with self.assertRaises(Conflict):
            self.backup.export("One", out)
        restored = self.backup.restore(out, "Restored", self.destination)
        self.assertNotEqual(restored["id"], self.projects.get("One")["id"])
        self.assertEqual(out.read_bytes(), contents)
        self.assertEqual(self.records.search("Restored", "marker")[0]["id"], old["id"])
        self.assertEqual(len(self.records.history("Restored", "note", old["id"])), 2)
        self.assertEqual(Requirements(self.store).original("Restored", imported["id"])["content"], baseline.read_bytes())
        self.assertEqual(len(Archives(self.store).search("Restored", "conversation")), 1)
        self.assertEqual(self.records.events("Restored")[-1]["action"], "backup.restored")
        self.assertEqual(list(self.destination.iterdir()), [])
        with self.assertRaises(Conflict):
            self.backup.restore(out, "Another", self.destination)

    def test_integrity_or_version_failure_leaves_no_restored_project(self):
        original = self.records.put("One", "note", "Original", "test backup")
        out = self.root / "valid.jsonl"
        self.backup.export("One", out)
        data = out.read_bytes()
        invalid = self.root / "invalid.jsonl"
        for payload in (data.replace(b"test backup", b"test change"), data[:-12],
                        data.replace(b'"version":1', b'"version":9')):
            invalid.write_bytes(payload)
            with self.assertRaises(IntegrityError):
                self.backup.restore(invalid, "Restored", self.destination)
            self.assertEqual([p["name"] for p in self.projects.list()], ["One"])
        self.assertEqual(self.records.get("One", "note", original["id"]), original)

    def test_cross_project_ids_symlink_escape_and_redaction(self):
        self.projects.add("Two", self.destination)
        note = self.records.put("One", "note", "Isolated", "secret needle test")
        with self.assertRaises(NotFound):
            self.records.get("Two", "note", note["id"])
        self.assertEqual(self.records.search("Two", "needle"), [])
        tasks = Tasks(self.store)
        task = tasks.create("One", "Isolated task", ["Check"])
        with self.assertRaises(PMCMError):
            tasks.create("Two", "Nested link", ["Check"], dependencies=[task["id"]])
        secret = self.destination / "secret.txt"
        secret.write_text("original")
        (self.source / "escape").symlink_to(self.destination, target_is_directory=True)
        for path in ("../two/secret.txt", str(secret), "escape/secret.txt"):
            with self.assertRaises(PMCMError):
                scoped_path(self.source, path)
        self.assertEqual(safe_command(["client", "--token", "demo-secret"])[-1], "[REDACTED]")
        self.assertNotIn("fixture-secret", redact("password=fixture-secret"))
