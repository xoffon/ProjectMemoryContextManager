import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
from threading import Event
import unittest
from unittest.mock import patch

from pmcm.backup import Backup
from pmcm.errors import Conflict, IntegrityError, PMCMError
from pmcm.imports import open_input
from pmcm.projects import Projects
from pmcm.records import Records, put_record
from pmcm.recovery import Recovery
from pmcm.requirements import Requirements
from pmcm.tasks import Tasks
from pmcm.verification import Verification
from test_foundation import StoreFixture

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import checkpoint
import dev_state


class ReliabilityTest(StoreFixture):
    def setUp(self):
        super().setUp()
        self.project_root = self.root / "source"
        self.project_root.mkdir()
        self.project = Projects(self.store).add("Hardening", self.project_root)

    def test_native_lease_identifies_running_expired_and_legacy_operations(self):
        clock = [datetime.now(timezone.utc)]
        recovery = Recovery(self.store, clock=lambda: clock[0])
        op = recovery.operation("Hardening", "Owned", owner="worker-a", lease_seconds=10)
        with self.assertRaisesRegex(Conflict, "different owner"):
            recovery.heartbeat("Hardening", op["id"], owner="worker-b")
        self.assertEqual(recovery.analyze("Hardening")["active_operations"][0]["id"], op["id"])
        clock[0] += timedelta(seconds=11)
        self.assertEqual(recovery.analyze("Hardening")["interrupted_operations"][0]["id"], op["id"])
        recovery.heartbeat("Hardening", op["id"], owner="worker-a")
        recovery.finish_operation("Hardening", op["id"], "Done", owner="worker-a")
        with self.store.transaction(write=True) as db:
            legacy = put_record(db, self.project["id"], "operation", "Legacy", metadata={"status": "ACTIVE"})
        result = recovery.analyze("Hardening")
        self.assertEqual(result["interrupted_operations"], [])
        self.assertEqual(result["unconfirmed_operations"][0]["id"], legacy["id"])

    def test_new_requirement_revision_needs_current_evidence_and_masks_echo(self):
        baseline = self.project_root / "requirements.md"
        baseline.write_text("REQ-001: Initial requirement.\n")
        requirements = Requirements(self.store)
        requirements.import_source("Hardening", baseline)
        tasks = Tasks(self.store)
        task = tasks.create("Hardening", "Check", ["Confirmed"], requirements=["REQ-001"])
        tasks.update("Hardening", task["id"], "IN_PROGRESS")
        verification = Verification(self.store)
        args = [sys.executable, "-B", "-c", "import sys; print(sys.argv[-1])", "--token", "test-secret-marker"]
        evidence = verification.run("Hardening", args, task_id=task["id"])
        self.assertNotIn("test-secret-marker", json.dumps(evidence))
        self.assertIn("[REDACTED]", evidence["metadata"]["stdout"])
        tasks.update("Hardening", task["id"], "COMPLETED")
        tasks.update("Hardening", task["id"], "VERIFIED", evidence=[evidence["id"]],
                     implementation=["requirements.md"], reason="Reviewed original criterion.")
        self.assertEqual(requirements.coverage("Hardening")["counts"]["verified"], 1)
        requirements.amend("Hardening", "REQ-001", "Amended requirement.", "Update", 1)
        cell = requirements.coverage("Hardening")["requirements"][0]
        self.assertEqual(cell["coverage"], "open")
        self.assertEqual(cell["tasks"][0]["status"], "STALE")
        with self.assertRaisesRegex(Conflict, "current revision"):
            tasks.update("Hardening", task["id"], "VERIFIED", evidence=[evidence["id"]], reason="Premature.")
        fresh = verification.run("Hardening", args, task_id=task["id"])
        tasks.update("Hardening", task["id"], "VERIFIED", evidence=[fresh["id"]], reason="Reviewed amendment.")
        self.assertEqual(requirements.coverage("Hardening")["counts"]["verified"], 1)

    def test_checkpoints_do_not_hold_write_lock_while_scanning_and_deduplicate(self):
        recovery = Recovery(self.store)
        in_scan, resume = Event(), Event()
        original = recovery.observe_files

        def observe(project):
            in_scan.set()
            if not resume.wait(5):
                raise RuntimeError("The checkpoint write lock prevented configuration.")
            return original(project)

        with patch.object(recovery, "observe_files", side_effect=observe):
            with ThreadPoolExecutor(max_workers=3) as workers:
                jobs = [workers.submit(recovery.checkpoint, "Hardening") for _ in range(2)]
                self.assertTrue(in_scan.wait(3))
                try:
                    workers.submit(Projects(self.store).configure, "Hardening", "test", {"works": True}).result(timeout=3)
                finally:
                    resume.set()
                results = [job.result(timeout=5) for job in jobs]
        self.assertEqual(sorted(result["status"] for result in results), ["CREATED", "UNCHANGED"])
        self.assertEqual(len(recovery.history("Hardening")), 1)

    def test_semantically_inconsistent_backup_rolls_back_before_publication(self):
        bad = self.root / "bad.jsonl"
        destination = self.root / "isolated"
        destination.mkdir()
        with self.store.transaction(write=True) as db:
            put_record(db, self.project["id"], "task", "Unexpected missing link",
                       metadata={"dependencies": ["unknown"], "requirements": []})
        Backup(self.store).export("Hardening", bad)
        with self.assertRaisesRegex(IntegrityError, "unknown record"):
            Backup(self.store).restore(bad, "New", destination)
        self.assertEqual([project["name"] for project in Projects(self.store).list()], ["Hardening"])
        self.assertEqual(list(destination.iterdir()), [])

    @unittest.skipUnless(sys.platform == "darwin" or sys.platform.startswith("linux"), "POSIX dirfd fixture")
    def test_input_rejects_path_component_replaced_between_check_and_open(self):
        folder = self.project_root / "folder"
        folder.mkdir()
        (folder / "notes.txt").write_text("inside")
        unrelated = self.root / "alternate"
        unrelated.mkdir()
        (unrelated / "notes.txt").write_text("outside")
        from pmcm.imports import open_regular

        def relocate(path):
            folder.rename(folder.parent / "original-folder")
            folder.symlink_to(unrelated, target_is_directory=True)
            return open_regular(path)

        with patch("pmcm.imports.open_regular", side_effect=relocate):
            with self.assertRaises(PMCMError):
                with open_input(folder / "notes.txt", 1024):
                    self.fail("Source should be rejected after path replacement.")

    def test_development_batch_reconciliation_and_concurrent_checkpoint(self):
        memory = self.root / "development-memory"
        memory.mkdir()
        for name in ("logs", "recovery-history", "checkpoints"):
            (memory / name).mkdir()
        for name in ("TASK_QUEUE.json", "RECOVERY_STATE.json"):
            (memory / name).write_text("{}")
        (memory / "DEVELOPMENT_EVENTS.jsonl").write_text("")
        atomic = dev_state.atomic

        def interrupt(path, raw):
            if path == memory / "TASK_QUEUE.json":
                raise RuntimeError("Injected failure after the first record.")
            atomic(path, raw)

        with dev_state.locked(memory, write=True):
            with patch.object(dev_state, "atomic", side_effect=interrupt):
                with self.assertRaisesRegex(RuntimeError, "Injected"):
                    dev_state.publish(memory, {"RECOVERY_STATE.json": {"value": 1}, "TASK_QUEUE.json": {"tasks": []}},
                                      {"event_type": "FIXTURE"})
            self.assertIsNotNone(dev_state.pending(memory))
            self.assertEqual(json.loads((memory / "TASK_QUEUE.json").read_text()), {})
            dev_state.reconcile(memory)
            dev_state.reconcile(memory)
            self.assertIsNone(dev_state.pending(memory))
            self.assertEqual(json.loads((memory / "TASK_QUEUE.json").read_text()), {"tasks": []})
            self.assertEqual(len((memory / "DEVELOPMENT_EVENTS.jsonl").read_text().splitlines()), 1)
        fixture = {"manifest": {}, "git": {"head": "fixture"}, "development_state": {}}
        with patch.object(checkpoint, "MEM", memory), patch.object(checkpoint, "CHECKPOINTS", memory / "checkpoints"):
            with patch.object(checkpoint, "collect_snapshot", return_value=fixture):
                with ThreadPoolExecutor(max_workers=2) as workers:
                    runs = list(workers.map(checkpoint.create_checkpoint, ("foreground", "supervisor")))
            self.assertEqual(sorted(item["status"] for item in runs), ["CREATED", "UNCHANGED"])
        valid_lease = dev_state.lease("fixture")
        self.assertEqual(dev_state.operation_health({"status": "IN_PROGRESS", "lease": valid_lease}), "ACTIVE")
        self.assertEqual(dev_state.operation_health({"status": "IN_PROGRESS", "lease": valid_lease},
                                                     now=dev_state.utc()+timedelta(hours=2)), "EXPIRED")
