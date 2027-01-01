import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from pmcm.errors import Conflict, IntegrityError, LimitExceeded, PMCMError
from pmcm.memory_sync import MemorySync, observations
from pmcm.projects import Projects
from pmcm.records import Records
from pmcm.requirements import Requirements
from pmcm.util import json_text, sha256
from test_foundation import StoreFixture


class SyncTest(StoreFixture):
    def setUp(self):
        super().setUp()
        self.source = self.root / "project"
        self.source.mkdir()
        self.memory = self.source / ".project-memory"
        self.memory.mkdir()
        self.project = Projects(self.store).add("Source project", self.source)
        self.sync = MemorySync(self.store)
        self.records = Records(self.store)
        self.baseline = self.memory / "MASTER_REQUIREMENTS.md"
        self.baseline.write_text("REQ-001: Preserve the catalogue.\n", encoding="utf-8")
        self.matrix = self.memory / "REQUIREMENTS_MATRIX.json"
        self.matrix.write_text(json.dumps({"source_sha256": hashlib.sha256(self.baseline.read_bytes()).hexdigest(),
            "requirements": [{"requirement_id": "REQ-001", "status": "VERIFIED", "task_ids": ["OLD-1"]}]}))
        (self.memory / "TASK_QUEUE.json").write_text(json.dumps({"tasks": [{
            "task_id": "OLD-1", "title": "Old task", "status": "VERIFIED", "priority": 20,
            "dependencies": [], "requirement_ids": ["REQ-001"], "acceptance_criteria": ["Review the source"],
        }]}))
        self.overview = self.memory / "PROJECT_OVERVIEW.md"
        self.overview.write_text("# Project Overview\n\nCurrent local catalogue.\n")
        (self.memory / "DEVELOPMENT_EVENTS.jsonl").write_text('{"event_type":"STARTED","timestamp":"2020-01-01"}\n')

    def current(self, kind):
        with self.store.transaction() as db:
            return observations(db, self.project["id"], kind)

    def test_dry_run_adopts_manual_data_and_keeps_source_claims_separate(self):
        manual = self.records.put("Source project", "overview", "Manual copy", self.overview.read_text().strip())
        Requirements(self.store).import_source("Source project", self.baseline)
        before = self.store.path.read_bytes()
        report = self.sync.run("Source project")
        self.assertEqual(before, self.store.path.read_bytes())
        self.assertTrue(report["dry_run"])
        self.assertGreater(report["counts"]["adopt"], 0)
        used = self.sync.run("Source project", dry_run=False, expected=report["fingerprint"])
        self.assertTrue(used["applied"])
        self.assertEqual(len(self.records.list("Source project", "overview")), 1)
        self.assertEqual(self.records.history("Source project", "overview", manual["id"]), [manual])
        coverage = Requirements(self.store).coverage("Source project")
        self.assertEqual(coverage["counts"], {"verified": 0, "blocked": 0, "open": 1})
        self.assertEqual(coverage["source_counts"], {"VERIFIED": 1})
        self.assertEqual(coverage["requirements"][0]["source_tasks"][0]["metadata"]["task_id"], "OLD-1")
        self.assertEqual(self.records.list("Source project", "task"), [])
        previous = self.store.path.read_bytes()
        again = self.sync.run("Source project", dry_run=False)
        self.assertEqual(again["counts"].get("create", 0), 0)
        self.assertEqual(previous, self.store.path.read_bytes())
        self.overview.write_text("# Project Overview\n\nUpdated catalogue.\n")
        self.sync.run("Source project", dry_run=False)
        self.assertEqual(len(self.records.list("Source project", "overview")), 2)
        self.assertEqual(self.records.get("Source project", "overview", manual["id"]), manual)
        self.assertIn("Updated catalogue", self.current("overview")[0]["body"])

    def test_stale_preview_local_edits_and_injected_failure(self):
        preview = self.sync.run("Source project")
        self.overview.write_text("# Different\n\nChanged after preview.\n")
        with self.assertRaisesRegex(Conflict, "stale"):
            self.sync.run("Source project", dry_run=False, expected=preview["fingerprint"])
        self.assertEqual(self.records.list("Source project", "requirement"), [])
        with patch("pmcm.memory_sync.put_record", side_effect=RuntimeError("interrupted transaction")):
            with self.assertRaisesRegex(RuntimeError, "interrupted"):
                self.sync.run("Source project", dry_run=False)
        self.assertEqual(self.records.list("Source project", "requirement"), [])
        with self.store.transaction() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM originals").fetchone()[0], 0)
        self.sync.run("Source project", dry_run=False)
        synced = self.current("overview")[0]
        self.records.put("Source project", "overview", "Local edit", "Keep the manual edit", record_id=synced["id"])
        self.overview.write_text("# Different\n\nA source update.\n")
        conflict = self.sync.run("Source project", dry_run=False)
        self.assertFalse(conflict["applied"])
        self.assertTrue(conflict["conflicts"])
        self.assertEqual(self.records.get("Source project", "overview", synced["id"])["body"], "Keep the manual edit")

    def test_catalogue_history_links_and_development_evidence(self):
        for child in ("sessions", "decisions", "archives", "checkpoints", "recovery-history", "test-evidence"):
            (self.memory / child).mkdir()
        (self.memory / "sessions" / "saved.json").write_text('{"state":"closed"}')
        (self.memory / "archives" / "previous.jsonl").write_text('{"role":"user","content":"archive memory"}\n')
        (self.memory / "recovery-history" / "previous.json").write_text('{"state":"previous"}')
        directory = self.memory / "test-evidence" / "run-one"
        directory.mkdir()
        (directory / "RESULT.json").write_text('{"status":"PASSED","label":"Observed run","exit_code":0}')
        (directory / "stdout.log").write_text("unselected private output")
        snapshot = {"manifest": {"code.py": {}}, "git": {"branch": "main", "head": "fixture"}}
        (self.memory / "checkpoints" / "first.json").write_text(json_text({
            "checkpoint_id": "first", "snapshot": snapshot, "fingerprint": sha256(json_text(snapshot).encode()),
            "verification_status": "OBSERVED_ONLY",
        }))
        outside = self.root / "outside.md"
        outside.write_text("outside secret")
        (self.memory / "decisions" / "link.md").symlink_to(outside)
        (self.memory / "RECOVERY_STATE.json").write_text('{"development_status":"ACTIVE"}')
        report = self.sync.run("Source project", dry_run=False)
        self.assertTrue(report["applied"])
        self.assertTrue(any(item["reason"] == "Link excluded" for item in report["skipped"]))
        for kind in ("source_session", "source_checkpoint", "source_recovery", "source_event",
                     "source_archive", "source_history", "source_verification"):
            self.assertTrue(self.current(kind), kind)
        self.assertEqual(self.current("source_verification")[0]["metadata"]["status"], "PASSED")
        self.assertEqual(self.records.list("Source project", "verification"), [])
        self.assertEqual(self.records.search("Source project", "outside secret"), [])
        old = self.memory / "sessions" / "saved.json"
        old.rename(self.memory / "sessions" / "moved.json")
        updated = self.sync.run("Source project", dry_run=False)
        self.assertIn(".project-memory/sessions/saved.json", updated["missing_sources"])
        self.assertEqual(len(self.records.list("Source project", "source_session")), 2)
        self.assertEqual(len(self.current("source_session")), 1)

    def test_project_limits_and_source_names_with_hash_characters(self):
        (self.memory / "note#example.md").write_text("# Reference\n\nA project note.")
        self.sync.configure("Source project", max_files=1)
        with self.assertRaises(LimitExceeded):
            self.sync.run("Source project")
        other = self.root / "second"
        other.mkdir()
        self.assertNotIn("memory", Projects(self.store).add("Second", other)["settings"])
        self.sync.configure("Source project", max_files=1200)
        self.assertTrue(self.sync.run("Source project", dry_run=False)["applied"])
        self.assertTrue(self.records.search("Source project", "reference"))
        self.matrix.write_text(json.dumps({"source_sha256": hashlib.sha256(self.baseline.read_bytes()).hexdigest(),
            "requirements": [{"requirement_id": "REQ-001", "status": ["malformed"]}]}))
        with self.assertRaisesRegex(PMCMError, "Source status"):
            self.sync.run("Source project")

    def test_completes_concurrent_sync_and_rejects_invalid_fingerprint(self):
        with ThreadPoolExecutor(max_workers=2) as worker:
            reports = list(worker.map(lambda _: self.sync.run("Source project", dry_run=False), range(2)))
        self.assertTrue(all(report["applied"] for report in reports))
        self.assertEqual(len(self.records.list("Source project", "overview")), 1)
        self.assertEqual(len([ev for ev in self.records.events("Source project")
                              if ev["action"] == "memory.synchronized"]), 1)
        self.baseline.write_text("REQ-001: Unauthorized replacement of original text.\n")
        with self.assertRaisesRegex(IntegrityError, "fingerprint"):
            self.sync.run("Source project", dry_run=False)
