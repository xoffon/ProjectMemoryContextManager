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


def main():
    project = Path(__file__).resolve().parents[1]
    runtime = Path(os.environ["PMCM_TEST_ROOT"])
    with tempfile.TemporaryDirectory(dir=runtime) as raw:
        root = Path(raw).resolve()
        executable = root / "dashboard-webkit"
        subprocess.run(["swiftc", "-module-cache-path", str(runtime / "swift-module-cache"),
                        str(project / "tests/dashboard_smoke.swift"), "-o", str(executable)],
                       check=True, timeout=100, cwd=project)
        cli = [sys.executable, "-B", "-m", "pmcm.cli", "--db", str(root / "state.sqlite3")]
        (root / "one").mkdir()
        (root / "two").mkdir()
        for name in ("one", "two"):
            subprocess.run(cli + ["project", "add", name, str(root / name)], check=True, capture_output=True)
        subprocess.run(cli + ["memory", "put", "-p", "one", "overview", "Live overview for WebKit",
                              "--body", "uniqueneedle synthetic fixture"], check=True, capture_output=True)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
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
            subprocess.run([str(executable), url], env=environment, cwd=project, timeout=30, check=True)
        finally:
            process.terminate()
            process.wait(timeout=5)


if __name__ == "__main__":
    main()
