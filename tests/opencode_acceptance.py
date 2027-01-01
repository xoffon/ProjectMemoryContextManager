"""Exercise OpenCode process recovery, model changes, interruption and compaction."""

from contextlib import contextmanager
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import tempfile

from opencode_runtime import (CLIENT_VERSION, OpenCodeRuntime, configure_model, free_port, http,
                              model_fixture, server_process, until)
from pmcm.opencode import OpenCode
from pmcm.projects import Projects
from pmcm.records import Records
from pmcm.store import Store
from pmcm.tasks import Tasks


@contextmanager
def pmcm_server(db, port):
    cli = os.environ.get("PMCM_INSTALLED_CLI")
    launch = [cli] if cli else [sys.executable, "-B", "-m", "pmcm.cli"]
    token = secrets.token_urlsafe(32)
    environment = os.environ | {"PMCM_API_TOKEN": token}
    args = [*launch, "--db", str(db.path), "dashboard", "--port", str(port)]
    with server_process(args, Path(__file__).resolve().parents[1], environment):
        until(lambda: http(port, "/api/v1/projects", auth="Bearer " + token)[0] == 200, timeout=8,
              message="Isolated PMCM API did not start")
        yield token


def new_root(path):
    path.mkdir()
    subprocess.run(["git", "init", "-q", str(path)], check=True)
    return path


def main():
    executable = os.environ.get("PMCM_OPENCODE_BIN") or shutil.which("opencode")
    assert executable
    with tempfile.TemporaryDirectory(prefix="oc-acceptance-", dir=os.environ["PMCM_TEST_ROOT"]) as raw:
        work = Path(raw).resolve()
        root = new_root(work / "project")
        db = Store(work / "memory.sqlite3")
        pid = Projects(db).add("Continuity", root)["id"]
        task = Tasks(db).create(pid, "Resume the synthetic release", ["Report ORCHID"])
        Records(db).put(pid, "decision", "Recovery marker", "The recovery marker is ORCHID.")
        port = free_port()
        bridge = OpenCode(db)
        bridge.enable(pid, f"http://127.0.0.1:{port}", checkpoint_seconds=10)
        runtime = OpenCodeRuntime(executable, root, work / "runtime")
        with pmcm_server(db, port):
            with model_fixture() as model:
                model.estimate_usage = True
                configure_model(root, model.endpoint, extra={"compaction":{"auto":False,"keep":{"tokens":512}}})
                config = root / "opencode.json"
                values = json.loads(config.read_text())
                values["providers"]["fixture"]["models"]["switched"]["limit"]["context"] = 16384
                config.write_text(json.dumps(values))
                with runtime.run():
                    session = runtime.create("Persistent acceptance session")
                    assert runtime.prompt(session, "Record the marker and retain this synthetic detail. " + "fixture " * 1200)["outcome"] == "succeeded"
                    until(lambda: bridge.status(pid)["checkpoint"], message="Missing initial checkpoint")
                    before = {entry["id"] for entry in runtime.messages(session)}
                    runtime.call(f"/api/session/{session}/prompt", {"text":"Hold for interruption"})
                    until(lambda: any("Hold for interruption" in json.dumps(item.get("messages", []))
                                      for item in model.requests), message="Model fixture never started")
                    runtime.call(f"/api/session/{session}/interrupt", {})
                    until(lambda: any(entry["id"] not in before and entry["type"] == "idle"
                                         and entry.get("outcome") == "interrupted" for entry in runtime.messages(session)),
                          message="OpenCode did not persist interruption")
                with runtime.run():
                    assert runtime.call(f"/api/session/{session}")["data"]["id"] == session
                    assert runtime.prompt(session, "Devam et")["outcome"] == "succeeded"
                    until(lambda: (bridge.status(pid)["latest"] or {}).get("task_id") == task["id"],
                          message="The prior task was not recovered")
                    runtime.call(f"/api/session/{session}/model", {"model":{"providerID":"fixture","id":"switched"}})
                    assert runtime.prompt(session, "Continue with the selected model.")["outcome"] == "succeeded"
                    until(lambda: (bridge.status(pid)["context"] or {}).get("capacity", {}).get("window") == 16384,
                          message="PMCM did not observe the changed model capacity")
                    runtime.call(f"/api/session/{session}/compact", {"id":"msg_pmcm_compaction_fixture"})
                    assert runtime.prompt(session, "Continue after native compaction")["outcome"] == "succeeded"
                    summary = next((item for item in runtime.messages(session) if item["type"] == "compaction"), None)
                    assert summary is not None, "OpenCode stored no compaction result"
                    if summary.get("status") != "completed":
                        error = summary.get("error") or {}
                        raise AssertionError(f"Native compaction {summary.get('status')}: {error.get('type')} "
                                             f"{str(error.get('message', ''))[:250]}")
                    until(lambda: any(event["type"] == "session.compaction.ended" for event in bridge.status(pid)["events"]),
                          message="Native compaction completion was not observed")
                    new = runtime.create("New continuation session")
                    assert runtime.prompt(new, "Continue")["outcome"] == "succeeded"
                    until(lambda: (bridge.status(pid)["latest"] or {}).get("id") == new,
                          message="New session was not linked to project state")
                    token_file = db.path.parent / "opencode-credentials" / (pid + ".token")
                    token = token_file.read_text().strip()
                    budget = bridge.build_context(pid, str(root), CLIENT_VERSION, token,
                                                 {"session": new, "existing_tokens": 16350,
                                                  "model_window":16384,"model_output":192})
                    assert budget["state"] == "insufficient_capacity" and not budget["packet"]
            with runtime.run():
                unavailable = runtime.create("Provider interruption")
                runtime.call(f"/api/session/{unavailable}/prompt", {"text":"Detect the unavailable local provider."})
                until(lambda: any(event["session"] == unavailable and event["type"] in
                                  {"provider.issue", "session.execution.failed"} for event in bridge.status(pid)["events"]),
                      timeout=15, message="Missing closed-provider failure or retry observation")
                if bridge.status(pid)["latest"]["state"] == "waiting_for_provider":
                    runtime.call(f"/api/session/{unavailable}/interrupt", {})
                    until(lambda: any(item["type"] == "idle" and item.get("outcome") == "interrupted"
                                      for item in runtime.messages(unavailable)), message="Could not interrupt retrying fixture")
            assert bridge.status(pid)["checkpoint"]
        print("Installed process restart, session recovery, explicit interruption, native compaction, model change, new session, exhausted budget, and closed fixture provider verified.")


if __name__ == "__main__":
    main()
