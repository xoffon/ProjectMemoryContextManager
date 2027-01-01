from concurrent.futures import ThreadPoolExecutor
import json

from fastapi.testclient import TestClient

from pmcm.api import create_app
from pmcm.backup import Backup
from pmcm.errors import Conflict, PMCMError
from pmcm.opencode import BridgeDenied, CLIENT_VERSION, OpenCode
from pmcm.projects import Projects
from pmcm.records import Records
from pmcm.requirements import Requirements
from pmcm.tasks import Tasks
from pmcm.store import Store
from test_foundation import StoreFixture

TOKEN = "synthetic_local_admin_token_its_own_scope"


class OpenCodeBridgeTest(StoreFixture):
    def setUp(self):
        super().setUp()
        self.source = self.root / "source"
        self.source.mkdir()
        self.project = Projects(self.store).add("OpenCode Project", self.source)
        self.bridge = OpenCode(self.store)
        self.enable = self.bridge.enable("OpenCode Project", "http://127.0.0.1:8765", archive=True)
        self.pid = self.project["id"]
        self.secret = (self.store.path.parent / "opencode-credentials" / (self.pid + ".token")).read_text().strip()
        self.call = self.pid, str(self.source), CLIENT_VERSION, self.secret

    def test_scope_disable_restore_and_foreign_file_preservation(self):
        other = self.root / "other"
        other.mkdir()
        other_project = Projects(self.store).add("Other", other)
        with self.assertRaises(BridgeDenied):
            self.bridge.ingest(other_project["id"], str(other), CLIENT_VERSION, self.secret,
                               [{"id": "fake", "type": "connected"}])
        with self.assertRaises(BridgeDenied):
            self.bridge.ingest(self.pid, str(other), CLIENT_VERSION, self.secret, [{"id": "wrong-root", "type": "connected"}])
        with self.assertRaises(BridgeDenied):
            self.bridge.ingest(self.pid, str(self.source), "2.5.2", self.secret, [{"id":"wrong-version","type":"connected"}])
        with self.assertRaises(PMCMError):
            self.bridge.enable("Other", "https://example.invalid:443")
        plugin = other / ".opencode/plugins/pmcm"
        plugin.mkdir(parents=True)
        existing = plugin / "index.js"
        existing.write_text("user's existing plugin")
        with self.assertRaises(Conflict):
            self.bridge.enable("Other", "http://127.0.0.1:8765")
        self.assertEqual(existing.read_text(), "user's existing plugin")
        self.assertFalse(self.bridge.status("Other")["enabled"])
        backup = self.root / "memory.jsonl"
        Backup(self.store).export(self.pid, backup)
        destination = self.root / "restore"
        destination.mkdir()
        restored = Backup(self.store).restore(backup, "Restored", destination)
        self.assertFalse(restored["settings"]["opencode"]["enabled"])
        self.assertNotIn("token_digest", restored["settings"]["opencode"])
        self.bridge.disable(self.pid)
        with self.assertRaises(BridgeDenied):
            self.bridge.ingest(*self.call, [{"id": "after-disable", "type": "connected"}])

    def test_credential_files_remain_outside_registered_source(self):
        local = Store(self.source / "pmcm.sqlite3")
        Projects(local).add("In-source store", self.source)
        with self.assertRaisesRegex(Conflict, "outside"):
            OpenCode(local).enable("In-source store", "http://127.0.0.1:8765")
        self.assertFalse((self.source / "opencode-credentials").exists())

    def test_persisted_events_are_deduplicated_and_credential_is_redacted(self):
        self.bridge.ingest(*self.call, [{"id": "connected", "type": "connected"}])
        event = {"id": "measured_1", "type": "usage", "session": "ses_one", "model": "local/test",
                 "tokens": {"input": 53, "output": 7}}
        with ThreadPoolExecutor(max_workers=2) as workers:
            results = list(workers.map(lambda _: self.bridge.ingest(*self.call, [event]), range(2)))
        self.assertEqual(sum(item["accepted"] for item in results), 1)
        self.assertEqual(sum(item["duplicates"] for item in results), 1)
        self.bridge.ingest(*self.call, [
            {"id": "archived_1", "type": "message.user", "session": "ses_one",
             "text": "remember-ref " + self.secret},
            {"id": "note_1", "type": "note", "session": "ses_one", "note_kind": "decision",
             "title": "Use scoped data", "text": "Decision code ORCHID."},
            {"id": "shell_1", "type": "test.observed", "session": "ses_one", "exit_code": 0},
        ])
        status = self.bridge.status(self.pid)
        self.assertEqual(status["connection"], "connected")
        self.assertEqual(status["usage"]["input"], 53)
        self.assertEqual(status["usage_samples"], 1)
        self.assertIsNone(status["measured_savings"])
        hits = self.bridge.search(*self.call, "remember")
        self.assertEqual(hits[0]["kind"], "opencode_message")
        self.assertNotIn(self.secret, str(hits))
        self.assertEqual(Records(self.store).list(self.pid, "verification"), [])
        self.assertEqual(Records(self.store).list(self.pid, "decision")[0]["body"], "Decision code ORCHID.")

    def test_context_prioritizes_unfinished_work_and_respects_current_model(self):
        filename = self.source / "requirements.md"
        filename.write_text("REQ-053: Keep mandatory facts.\n")
        Requirements(self.store).import_source(self.pid, filename)
        task = Tasks(self.store).create(self.pid, "Continue the release", ["Record unit evidence"],
                                        requirements=["REQ-053"])
        request = {"session":"ses_resume", "query":"Devam et", "existing_tokens":200,
                   "model_window":4096,"model_output":128}
        result = self.bridge.build_context(*self.call, request)
        self.assertEqual(result["task_id"], task["id"])
        self.assertEqual(result["capacity"]["window"], 4096)
        self.assertEqual(result["capacity"]["capacity_source"], "opencode_model")
        self.assertEqual(result["estimated_tokens"], len(json.dumps(result["packet"], sort_keys=True,
                         ensure_ascii=False, separators=(",", ":")).encode()))
        self.assertIn({"reference":"requirement/REQ-053","text":"Keep mandatory facts."}, result["packet"])
        self.assertEqual(result, self.bridge.build_context(*self.call, request))
        self.assertEqual(self.bridge.build_context(*self.call, request | {"existing_tokens":4000})["packet"], [])
        with self.assertRaises(PMCMError):
            self.bridge.ingest(*self.call, [{"id":"x","type":"file.changed","path":"../outside"}])
        receipt = self.bridge.ingest(*self.call, [{"id":"delivered", "type":"context.delivered", "session":"ses_resume",
                    "model":"local/test", "estimated_tokens": result["estimated_tokens"], "capacity": result["capacity"],
                    "task_id": task["id"]}])
        self.assertEqual(receipt["accepted"], 1)
        finish = self.bridge.ingest(*self.call, [{"id":"finished", "type":"session.execution.succeeded", "session":"ses_resume"}])
        self.assertEqual(finish["checkpoint"]["status"],"CREATED")
        status = self.bridge.status(self.pid)
        self.assertEqual(status["latest"]["task_id"], task["id"])
        self.assertEqual(status["context"]["capacity"]["window"], 4096)
        self.assertTrue(status["checkpoint"])

    def test_api_has_separate_scope_and_rejects_unexpected_fields(self):
        base = f"/api/v1/opencode/{self.pid}"
        http = TestClient(create_app(self.store, TOKEN), base_url="http://127.0.0.1")
        self.addCleanup(http.close)
        scope = {"root":str(self.source),"version":CLIENT_VERSION}
        auth = {"Authorization":"Bearer " + self.secret}
        event = scope | {"events":[{"id":"http-1","type":"connected"}]}
        self.assertEqual(http.post(base + "/events", json=event).status_code, 401)
        self.assertEqual(http.post(base + "/events", json=event, headers=auth).status_code, 200)
        self.assertEqual(http.get("/api/v1/projects", headers=auth).status_code, 401)
        self.assertEqual(http.post(base + "/events", json=event | {"unexpected":"value"}, headers=auth).status_code, 422)
        view = http.get(f"/api/v1/projects/{self.pid}/integrations/opencode",
                        headers={"Authorization":"Bearer " + TOKEN})
        self.assertEqual(view.json()["connection"], "connected")
