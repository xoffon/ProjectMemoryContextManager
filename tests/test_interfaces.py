import json
from pathlib import Path
import subprocess
import sys

from fastapi.testclient import TestClient

from pmcm.api import create_app
from pmcm.projects import Projects
from pmcm.records import Records
from test_foundation import StoreFixture

TOKEN = "synthetic_test_token_for_local_api_00001"


class InterfaceTest(StoreFixture):
    def setUp(self):
        super().setUp()
        self.source = self.root / "source"
        self.source.mkdir()
        self.project = Projects(self.store).add("Interface", self.source)
        self.prefix = "/api/v1/projects/" + self.project["id"]
        self.http = TestClient(create_app(self.store, TOKEN), base_url="http://127.0.0.1")
        self.addCleanup(self.http.close)
        self.auth = {"Authorization": "Bearer " + TOKEN}

    def cli(self, *args):
        return subprocess.run([sys.executable, "-B", "-m", "pmcm.cli", "--db", str(self.db_path), *args],
                              capture_output=True, text=True, timeout=10)

    def test_cli_json_help_explicit_selection_and_exit_codes(self):
        doctor = self.cli("doctor")
        self.assertEqual(doctor.returncode, 0, doctor.stderr)
        self.assertTrue(json.loads(doctor.stdout)["fts5"])
        self.assertIn("Project ID", self.cli("task", "list", "--help").stdout)
        self.assertNotEqual(self.cli("task", "list").returncode, 0)
        nonexistent = self.cli("project", "status", "--project", "missing")
        self.assertNotEqual(nonexistent.returncode, 0)
        self.assertEqual(json.loads(nonexistent.stderr)["error"]["code"], "not_found")
        group = self.cli("dashboard", "--host", "0.0.0.0")
        self.assertNotEqual(group.returncode, 0)
        self.assertIn("127.0.0.1", group.stderr)
        project = self.cli("project", "status", "--project", "Interface")
        self.assertEqual(json.loads(project.stdout)["id"], self.project["id"])

    def test_api_shares_state_and_retains_local_boundaries(self):
        self.assertEqual(self.http.get("/api/v1/projects").status_code, 401)
        self.assertEqual(self.http.get("/api/v1/projects", headers={"Authorization": "Bearer wrong"}).status_code, 401)
        isolated = TestClient(create_app(self.store, TOKEN), base_url="http://127.0.0.1")
        self.addCleanup(isolated.close)
        with self.assertLogs("pmcm.security", level="WARNING") as audit:
            self.assertEqual(isolated.get("/api/v1/projects",
                                          headers={"Authorization": "Bearer hidden-marker"}).status_code, 401)
        self.assertNotIn("hidden-marker", "\n".join(audit.output))
        self.assertEqual(self.http.get("/api/v1/projects", headers=self.auth | {"host": "example.invalid"}).status_code, 403)
        self.assertEqual(self.http.get("/api/v1/projects", headers=self.auth | {"origin": "https://example.invalid"}).status_code, 403)
        self.assertEqual(self.http.get("/api/v1/openapi.json", headers=self.auth).status_code, 200)
        response = self.http.post(self.prefix + "/memory", headers=self.auth, json={
            "kind": "overview", "title": "Live overview", "body": "<script>never interpreted</script> Needle",
        })
        self.assertEqual(response.status_code, 201, response.text)
        note = response.json()
        search = self.http.get(self.prefix + "/search?q=needle", headers=self.auth)
        self.assertEqual(search.json()[0]["id"], note["id"])
        self.assertEqual(Records(self.store).get("Interface", "overview", note["id"])["title"], "Live overview")
        other_root = self.root / "other"
        other_root.mkdir()
        other = self.http.post("/api/v1/projects", headers=self.auth, json={
            "name": "Other", "root": str(other_root),
        })
        self.assertEqual(other.status_code, 201, other.text)
        cross = self.http.get("/api/v1/projects/" + other.json()["id"] + "/memory/overview/" + note["id"],
                              headers=self.auth)
        self.assertEqual(cross.status_code, 404)
        invalid = self.http.put(self.prefix + "/context", headers=self.auth, json={"window": "not-int"})
        self.assertEqual(invalid.status_code, 422)
        self.assertNotIn("not-int", invalid.text)
        oversized = self.http.post(self.prefix + "/memory", headers=self.auth, content=b"x" * 524289)
        self.assertEqual(oversized.status_code, 413)
        settings = self.http.put(self.prefix + "/resources", headers=self.auth, json={"database_max": 1})
        self.assertEqual(settings.status_code, 200, settings.text)
        resources = self.http.get(self.prefix + "/resources", headers=self.auth).json()
        self.assertTrue(resources["warnings"])

    def test_control_center_and_sync_share_scoped_services(self):
        memory = self.source / ".project-memory"
        memory.mkdir()
        (memory / "PROJECT_OVERVIEW.md").write_text("# Previewed\n\nSource overview.\n")
        portfolio = self.http.get("/api/v1/projects/summary", headers=self.auth)
        self.assertEqual(portfolio.json()[0]["name"], "Interface")
        preview = self.http.post(self.prefix + "/memory/sync", headers=self.auth, json={})
        self.assertEqual(preview.status_code, 200, preview.text)
        self.assertFalse(preview.json()["applied"])
        self.assertFalse(Records(self.store).list("Interface", "overview"))
        applied = self.http.post(self.prefix + "/memory/sync", headers=self.auth,
                                 json={"dry_run": False, "expected": preview.json()["fingerprint"]})
        self.assertTrue(applied.json()["applied"], applied.text)
        overview = self.http.get(self.prefix + "/overview", headers=self.auth).json()
        self.assertIn("Source overview.", overview["overview"]["current"]["body"])
        self.assertEqual(self.http.get(self.prefix + "/tasks?limit=1001", headers=self.auth).status_code, 422)
        self.assertEqual(self.http.get(self.prefix + "/requirements/coverage?limit=1001", headers=self.auth).status_code, 422)
        self.assertIn("source_sha256", self.http.get(self.prefix + "/memory/sync_entry/"
                      + overview["overview"]["current"]["id"], headers=self.auth).json()["metadata"])

    def test_api_routes_and_dashboard_local_assets(self):
        schema = self.http.get("/api/v1/openapi.json", headers=self.auth).json()
        self.assertIn("/api/v1/projects/{project}/requirements/coverage", schema["paths"])
        for path in ("", "/requirements", "/tasks", "/context", "/sessions", "/checkpoints",
                     "/verification", "/recovery", "/resources", "/handoff"):
            with self.subTest(path=path):
                response = self.http.get(self.prefix + path, headers=self.auth)
                self.assertEqual(response.status_code, 200, response.text)
        for path, kind in (("/", "text/html"), ("/app.js", "text/javascript"), ("/style.css", "text/css")):
            response = self.http.get(path)
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.headers["content-type"].startswith(kind))
            self.assertNotIn("https://", response.text)
            self.assertIn("frame-ancestors 'none'", response.headers["content-security-policy"])
        self.assertIn("data-view=", self.http.get("/").text)
