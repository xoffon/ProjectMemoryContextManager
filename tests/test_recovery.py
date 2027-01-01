import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import shutil
import subprocess
import sys
import unittest
from unittest.mock import patch

from pmcm.errors import IntegrityError
from pmcm.git import inspect_git
from pmcm.projects import Projects
from pmcm.records import put_record
from pmcm.recovery import Recovery
from pmcm.requirements import Requirements
from pmcm.resources import Resources
from pmcm.store import Store
from pmcm.tasks import Tasks
from pmcm.verification import Verification
from test_foundation import StoreFixture


class RecoveryTest(StoreFixture):
    def setUp(self):
        super().setUp()
        self.source = self.root / "project"
        self.source.mkdir()
        self.project = Projects(self.store).add("Recovery", self.source)
        self.now = datetime.now(timezone.utc)
        self.recovery = Recovery(self.store, clock=lambda: self.now)

    def test_checkpoints_deduplicate_and_detect_drift_interruption_and_corruption(self):
        work = self.source / "work.txt"
        work.write_text("recorded")
        (self.source / ".env").write_text("secret")
        (self.source / "link.txt").symlink_to(work)
        self.assertEqual(self.recovery.checkpoint("Recovery", periodic=True)["status"], "DISABLED")
        self.recovery.configure("Recovery", 60)
        first = self.recovery.checkpoint("Recovery", periodic=True)
        self.assertEqual(first["status"], "CREATED")
        self.assertEqual(self.recovery.checkpoint("Recovery", periodic=True)["status"], "NOT_DUE")
        self.assertEqual(self.recovery.checkpoint("Recovery")["id"], first["id"])
        snapshot = first["checkpoint"]["metadata"]["snapshot"]
        self.assertEqual(snapshot["manifest"]["files"], {
            "work.txt": {"size": 8, "sha256": hashlib.sha256(b"recorded").hexdigest()},
        })
        self.assertEqual(first["checkpoint"]["metadata"]["observation"], "OBSERVED_ONLY")
        operation = self.recovery.operation("Recovery", "Edit work")
        work.write_text("modified")
        reopened = Recovery(Store(self.db_path), clock=lambda: self.now)
        analysis = reopened.analyze("Recovery")
        self.assertEqual(analysis["changes"]["changed"], ["work.txt"])
        self.assertEqual(analysis["active_operations"][0]["id"], operation["id"])
        self.assertEqual(analysis["interrupted_operations"], [])
        self.now += timedelta(minutes=16)
        self.assertEqual(reopened.analyze("Recovery")["interrupted_operations"][0]["id"], operation["id"])
        self.assertEqual(work.read_text(), "modified")
        self.recovery.finish_operation("Recovery", operation["id"], "Reviewed")
        second = reopened.checkpoint("Recovery")
        self.assertEqual(second["checkpoint"]["metadata"]["previous"], first["id"])
        self.assertEqual(len(reopened.history("Recovery")), 2)
        destination = self.root / "handoff.json"
        reopened.handoff("Recovery", destination)
        self.assertEqual(json.loads(destination.read_text())["schema_version"], 1)
        with self.store.transaction(write=True) as db:
            db.execute("UPDATE records SET digest = 'bad' WHERE id = ?", (second["id"],))
        with self.assertRaises(IntegrityError):
            reopened.analyze("Recovery")

    def test_trusted_commands_record_pass_failure_timeout_and_acceptance(self):
        (self.source / "app.py").write_text("x = 1\n")
        baseline = self.source / "requirements.md"
        baseline.write_text("REQ-001: Implementation is evidenced.\n")
        Requirements(self.store).import_source("Recovery", baseline)
        tasks = Tasks(self.store)
        task = tasks.create("Recovery", "Test app", ["Check the synthetic command runs"],
                            requirements=["REQ-001"])
        tasks.update("Recovery", task["id"], "IN_PROGRESS")
        verification = Verification(self.store)
        failed = verification.run("Recovery", [sys.executable, "-c", "raise SystemExit(3)"])
        self.assertEqual(failed["metadata"]["exit_code"], 3)
        timeout = verification.run("Recovery", [sys.executable, "-c", "import time; time.sleep(3)"], timeout=1)
        self.assertEqual(timeout["metadata"]["status"], "TIMED_OUT")
        with patch("pmcm.verification.capture", side_effect=KeyboardInterrupt):
            interrupted = verification.run("Recovery", [sys.executable, "-c", "pass"])
        self.assertEqual(interrupted["metadata"]["status"], "INTERRUPTED")
        self.assertIsNotNone(interrupted["metadata"]["completed_at"])
        evidence = verification.run("Recovery", [sys.executable, "-c", "print('test output')"],
                                    task_id=task["id"], label="synthetic build")
        self.assertEqual(evidence["metadata"]["stdout"], "test output\n")
        self.assertEqual(evidence["metadata"]["status"], "PASSED")
        self.assertIn("completed_at", evidence["metadata"])
        self.assertNotEqual(Requirements(self.store).coverage("Recovery")["counts"]["verified"], 1)
        tasks.update("Recovery", task["id"], "COMPLETED")
        tasks.update("Recovery", task["id"], "VERIFIED", reason="Checked the output and criteria.",
                     implementation=["app.py"], evidence=[evidence["id"]])
        report = verification.report("Recovery")
        self.assertEqual(report["coverage"]["counts"]["verified"], 1)
        self.assertEqual(report["coverage"]["requirements"][0]["tasks"][0]["evidence"], [evidence["id"]])
        with self.store.transaction(write=True) as db:
            incomplete = put_record(db, self.project["id"], "verification", "Interrupted run",
                                    metadata={"status": "RUNNING"})
        with self.store.transaction(write=True) as db:
            for index in range(101):
                put_record(db, self.project["id"], "verification", "Later completed run",
                           metadata={"status": "PASSED", "completed_at": "2026-01-01T00:00:00+00:00"},
                           audit=False)
        older = verification.report("Recovery")
        self.assertIn(incomplete["id"], older["incomplete"])
        self.assertFalse(any(run["id"] == incomplete["id"] for run in older["runs"]))

    @unittest.skipUnless(shutil.which("git"), "Git is optional")
    def test_git_boundary_and_worktree_observation(self):
        def git(*args):
            subprocess.run(["git", "-C", str(self.source), *args], capture_output=True, check=True)

        git("init", "-b", "test")
        (self.source / "work.txt").write_text("initial")
        git("add", "work.txt")
        git("-c", "user.name=Synthetic", "-c", "user.email=fixture@example.invalid", "commit", "-m", "Fixture")
        first = inspect_git(self.source)
        self.assertFalse(first["dirty"])
        self.assertEqual(first["branch"], "test")
        self.assertIsNotNone(first["commit"])
        (self.source / "work.txt").write_text("dirty")
        (self.source / "new.txt").write_text("untracked")
        self.assertEqual({c["path"] for c in inspect_git(self.source)["changes"]}, {"work.txt", "new.txt"})
        git("switch", "--detach")
        self.assertIsNone(inspect_git(self.source)["branch"])
        inner = self.source / "subdirectory"
        inner.mkdir()
        self.assertFalse(inspect_git(inner)["available"])

    def test_usage_limits_and_status(self):
        resources = Resources(self.store)
        resources.configure("Recovery", database_max=1)
        report = resources.status("Recovery")
        self.assertGreater(report["database_bytes"], 1)
        self.assertGreater(report["disk_free_bytes"], 0)
        self.assertTrue(any("database" in warning for warning in report["warnings"]))
        self.assertEqual(report["context"]["input_ceiling"], 57344)
