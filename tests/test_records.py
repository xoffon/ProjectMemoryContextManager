import hashlib
import json
from pathlib import Path

from pmcm.archives import Archives
from pmcm.errors import Conflict, IntegrityError, PMCMError
from pmcm.imports import get_original
from pmcm.projects import Projects
from pmcm.records import MEMORY_KINDS, Records, markdown
from pmcm.requirements import Requirements

from test_foundation import StoreFixture


class RecordsTest(StoreFixture):
    def setUp(self):
        super().setUp()
        for name in ("Alpha", "Beta"):
            path = self.root / name
            path.mkdir()
            Projects(self.store).add(name, path)
        self.records = Records(self.store)

    def test_requirements_sources_decomposition_and_amendments(self):
        source = self.root / "baseline.md"
        original = b"# Requirements\n\nREQ-001: Synchronize local notes.\nREQ-002: Retain history.\n"
        source.write_bytes(original)
        requirements = Requirements(self.store)
        imported = requirements.import_source("Alpha", source)
        self.assertEqual(imported["sha256"], hashlib.sha256(original).hexdigest())
        self.assertTrue(requirements.import_source("Alpha", source)["duplicate"])
        child = requirements.decompose("Alpha", "REQ-001", "REQ-001.1", "Record notes.", "Split persistence.")
        self.assertEqual(child["source"], f"requirements/{imported['id']}#L3")
        requirements.amend("Alpha", "REQ-001", "Synchronize local Markdown notes.", "Clarify the format.", 1)
        self.assertEqual(len(requirements.history("Alpha", "REQ-001")), 2)
        self.assertEqual(requirements.original("Alpha", imported["id"])["content"], original)
        self.assertEqual(requirements.coverage("Alpha")["counts"], {"verified": 0, "blocked": 0, "open": 3})
        source.write_bytes(b"REQ-001: Replace silently.\n")
        with self.assertRaises(Conflict):
            requirements.import_source("Alpha", source)
        self.assertEqual(requirements.history("Alpha", "REQ-001")[0]["body"], "Synchronize local notes.")
        with self.store.transaction(write=True) as db:
            db.execute("UPDATE originals SET content = x'00' WHERE id = ?", (imported["id"],))
        with self.assertRaises(IntegrityError):
            requirements.original("Alpha", imported["id"])

    def test_memory_revisions_documents_search_and_integrity(self):
        for kind in MEMORY_KINDS:
            self.records.put("Alpha", kind, f"{kind} plan", "Deterministic persistence")
        old = self.records.put("Alpha", "decision", "Storage", "Use octopus storage.")
        self.records.put("Beta", "decision", "Private octopus", "Isolated data")
        found = self.records.search("Alpha", "octopus", kind="decision")
        self.assertEqual(found, self.records.search("Alpha", "octopus", kind="decision"))
        self.assertEqual([item["id"] for item in found], [old["id"]])
        self.assertIn("[octopus]", found[0]["excerpt"])
        new = self.records.put("Alpha", "decision", "Storage", "Use SQLite.",
                               record_id=old["id"], expected_revision=1)
        self.assertEqual(self.records.history("Alpha", "decision", old["id"]), [old, new])
        self.assertIn("Use SQLite.", markdown(new))
        self.assertEqual(self.records.search("Alpha", "octopus"), [])
        with self.assertRaises(Conflict):
            self.records.put("Alpha", "decision", "Conflict", record_id=old["id"], expected_revision=1)
        with self.store.transaction(write=True) as db:
            db.execute("UPDATE records SET title = 'corrupt' WHERE id = ?", (old["id"],))
        with self.assertRaises(IntegrityError):
            self.records.get("Alpha", "decision", old["id"])

    def test_archive_streams_large_input_and_preserves_bytes(self):
        path = self.root / "messages.jsonl"
        count = 5000
        with path.open("w", encoding="utf-8") as stream:
            for number in range(count):
                marker = "unique_handover" if number == count - 1 else "history"
                stream.write(json.dumps({"session_id": str(number % 3), "role": "user",
                                         "content": f"{marker} {number} " + "a" * 768}) + "\n")
        archive = Archives(self.store)
        result = archive.import_source("Alpha", path)
        self.assertEqual((result["messages"], result["sessions"]), (count, 3))
        duplicate = archive.import_source("Alpha", path)
        self.assertTrue(duplicate["duplicate"])
        self.assertEqual(duplicate["created_at"], result["created_at"])
        found = archive.search("Alpha", "handover", session_id=str((count - 1) % 3))
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["source"], f"archive/{result['id']}#L{count}")
        self.assertEqual(archive.search("Beta", "handover"), [])
        with self.store.transaction() as db:
            project_id = Projects(self.store).get("Alpha")["id"]
            original = get_original(db, project_id, "archive", result["id"])
        self.assertEqual(original["content"], path.read_bytes())
        output = self.root / "archive.json"
        archive.metadata("Alpha", result["id"], output)
        self.assertEqual(json.loads(output.read_text())["sha256"], result["sha256"])

    def test_archive_invalid_line_rolls_back_blob_and_index(self):
        path = self.root / "bad.jsonl"
        path.write_text('{"session_id":"one","role":"user","content":"rollbackneedle"}\n{"unknown":"structure"}\n')
        with self.assertRaisesRegex(PMCMError, "line 2"):
            Archives(self.store).import_source("Alpha", path)
        self.assertEqual(self.records.search("Alpha", "rollbackneedle"), [])
        with self.store.transaction() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM originals").fetchone()[0], 0)
