"""Exercise the installed PMCM CLI against a temporary synthetic project."""

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def demo(cli, parent=None):
    examples = Path(__file__).resolve().parent
    with tempfile.TemporaryDirectory(dir=parent) as temporary:
        location = Path(temporary).resolve()
        root = location / "inventory"
        shutil.copytree(examples / "synthetic", root)
        restored_root = location / "restored"
        restored_root.mkdir()
        runtime = [str(Path(cli).resolve()), "--db", str(location / "memory.sqlite3")]

        def run(*args):
            result = subprocess.run(runtime + list(map(str, args)), cwd=root, capture_output=True,
                                    text=True, timeout=20)
            if result.returncode:
                raise RuntimeError(f"PMCM command {args[:2]} failed: {result.stderr or result.stdout}")
            return json.loads(result.stdout)

        assert run("doctor")["fts5"]
        project = run("project", "add", "Inventory", root)
        select = ["-p", project["id"]]
        assert run("project", "list")[0]["id"] == project["id"]
        assert run("project", "status", *select)["root"] == str(root)
        baseline = run("requirements", "import", *select, root / "requirements.md")
        assert baseline["count"] == len(run("requirements", "list", *select)) == 2
        task = run("task", "create", *select, "Verify stock adjustment", "--criterion",
                   "Quantity is 7 after adding 3 to 4", "--requirement", "REQ-001")
        assert run("task", "next", *select)["id"] == run("task", "list", *select)[0]["id"] == task["id"]
        session = run("session", "start", *select)
        run("memory", "put", *select, "decision", "Inventory adjustment", "--body",
            "Synthetic arithmetic verification.", "--session", session["id"])
        assert run("memory", "search", *select, "arithmetic", "--session", session["id"])
        run("task", "update", *select, task["id"], "IN_PROGRESS", "--session", session["id"])
        run("context", "configure", *select, "--window", "8192", "--reserved-output", "1024")
        assert run("context", "status", *select)["input_ceiling"] == 7168
        assert "REQ-001" in run("context", "assemble", *select, "--task", task["id"])["content"]
        assert run("context", "compact", *select, "--session", session["id"])["usage"]["measured"] is False
        evidence = run("verify", *select, "--task", task["id"], "--", sys.executable, "-B", "-c",
                       "from inventory import adjust; assert adjust(4, 3) == 7; print('inventory passed')")
        assert evidence["metadata"]["status"] == "PASSED"
        run("task", "update", *select, task["id"], "COMPLETED")
        run("task", "update", *select, task["id"], "VERIFIED", "--reason", "Observed completed arithmetic test.",
            "--evidence", evidence["id"], "--implementation", "inventory.py")
        assert run("requirements", "coverage", *select)["counts"]["verified"] == 1
        assert run("verify", *select)["runs"][0]["id"] == evidence["id"]
        checkpoint = run("memory", "checkpoint", *select)
        assert checkpoint["status"] == "CREATED"
        assert run("memory", "checkpoint", *select)["status"] == "UNCHANGED"
        assert run("session", "recover", *select)["checkpoint_id"] == checkpoint["id"]
        assert run("session", "list", *select)[0]["id"] == session["id"]
        rollover = run("session", "rollover", *select, session["id"])
        assert rollover["session"]["metadata"]["previous"] == session["id"]
        handoff = location / "handoff.json"
        run("handoff", "export", *select, handoff, "--session", rollover["session"]["id"])
        assert json.loads(handoff.read_text(encoding="utf-8"))["schema_version"] == 1
        archive = run("archive", "import", *select, root / "conversation.jsonl")
        assert archive["messages"] == 2
        assert len(run("archive", "search", *select, "auditable")) == 1
        assert run("git", "status", *select)["available"] is False
        assert run("resources", "status", *select)["database_bytes"] > 0
        backup = location / "backup.jsonl"
        run("backup", *select, backup)
        restored = run("restore", backup, "Recovered inventory", restored_root)
        assert restored["id"] != project["id"]
        assert run("requirements", "coverage", "-p", restored["id"])["counts"]["verified"] == 1
        return {"project": project["name"], "requirements": baseline["count"], "task_status": "VERIFIED",
                "handoff": "validated", "restored": restored["name"]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", default=shutil.which("pmcm"))
    parser.add_argument("--work-dir", default=os.environ.get("PMCM_TEST_ROOT"))
    options = parser.parse_args()
    if not options.cli:
        parser.error("Install pmcm or pass the path to the installed pmcm entry point.")
    print(json.dumps(demo(options.cli, options.work_dir), indent=2))
