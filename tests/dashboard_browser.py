"""Run the real dashboard in a nonpersistent macOS WebKit view."""

import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from urllib.error import URLError
from urllib.request import urlopen

from pmcm.opencode import CLIENT_VERSION, OpenCode
from pmcm.projects import Projects
from pmcm.store import Store


def main():
    project = Path(__file__).resolve().parents[1]
    runtime = Path(os.environ["PMCM_TEST_ROOT"])
    with tempfile.TemporaryDirectory(dir=runtime) as raw:
        root = Path(raw).resolve()
        executable = root / "dashboard-webkit"
        subprocess.run(["swiftc", "-module-cache-path", str(runtime / "swift-module-cache"),
                        str(project / "tests/dashboard_smoke.swift"), "-o", str(executable)],
                       check=True, timeout=100, cwd=project)
        installed = os.environ.get("PMCM_INSTALLED_CLI")
        cli = [installed] if installed else [sys.executable, "-B", "-m", "pmcm.cli"]
        cli += ["--db", str(root / "state.sqlite3")]
        (root / "one").mkdir()
        (root / "two").mkdir()
        third = root / "new-project"
        memory = third / ".project-memory"
        memory.mkdir(parents=True)
        (memory / "PROJECT_OVERVIEW.md").write_text("# Synced Overview\n\n**Imported in WebKit**.\n")
        (memory / "MASTER_REQUIREMENTS.md").write_text("REQ-001: Keep source metadata.\n")
        for name in ("one", "two"):
            subprocess.run(cli + ["project", "add", name, str(root / name)], check=True, capture_output=True)
        subprocess.run(cli + ["memory", "put", "-p", "one", "overview", "Live overview for WebKit",
                              "--body", "**Live overview for WebKit** uniqueneedle <img id=untrusted> [unsafe](javascript:alert(1))"], check=True, capture_output=True)
        baseline = root / "one" / "requirements.md"
        baseline.write_text("REQ-101: Browser coverage tracks live requirements.\n", encoding="utf-8")
        commands = [
            ["requirements", "import", "-p", "one", str(baseline)],
            ["task", "create", "-p", "one", "Browser task", "--criterion", "Rendered in the queue"],
            ["session", "start", "-p", "one", "--title", "Browser session"],
            ["memory", "checkpoint", "-p", "one"],
            ["verify", "-p", "one", "--label", "Browser verification", "--", sys.executable, "-B", "-c", "pass"],
        ]
        for command in commands:
            subprocess.run(cli + command, check=True, capture_output=True)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        database = Store(root / "state.sqlite3")
        bridge = OpenCode(database)
        bridge.enable("one", f"http://127.0.0.1:{port}")
        pid = Projects(database).get("one")["id"]
        secret = (root / "opencode-credentials" / (pid + ".token")).read_text().strip()
        bridge.ingest(pid, str(root / "one"), CLIENT_VERSION, secret, [
            {"id": "browser-connected", "type": "connected"},
            {"id": "browser-running", "type": "session.execution.started", "session": "ses_browser", "model": "fixture/tiny"},
            {"id": "browser-context", "type":"context.delivered", "session":"ses_browser", "estimated_tokens":50,
             "capacity":{"window":8192,"existing":100,"reserved_output":1000,"capacity_source":"opencode_model"}},
            {"id": "browser-usage", "type":"usage", "session":"ses_browser", "tokens":{"input":350,"output":20}},
        ])
        environment = os.environ | {"PMCM_API_TOKEN": secrets.token_urlsafe(32)}
        process = subprocess.Popen(cli + ["dashboard", "--port", str(port)], env=environment, cwd=project)
        url = f"http://127.0.0.1:{port}/"
        try:
            for _ in range(60):
                if process.poll() is not None:
                    raise RuntimeError("Loopback dashboard exited at startup.")
                try:
                    with urlopen(url, timeout=0.5) as response:
                        if response.status == 200:
                            break
                except URLError:
                    time.sleep(0.1)
            else:
                raise RuntimeError("Loopback dashboard did not respond.")
            subprocess.run([str(executable), url, str(third)], env=environment, cwd=project, timeout=30, check=True)
        finally:
            process.terminate()
            process.wait(timeout=5)


if __name__ == "__main__":
    main()
