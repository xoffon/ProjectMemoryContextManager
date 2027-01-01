"""Run the installed OpenCode V2 plugin against isolated loopback fixtures."""

import base64
from contextlib import closing, contextmanager
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
from threading import Thread
import time

from pmcm.opencode import CLIENT_VERSION, OpenCode
from pmcm.projects import Projects
from pmcm.records import Records
from pmcm.requirements import Requirements
from pmcm.store import Store
from pmcm.tasks import Tasks

MARKER = "[PMCM reference data v1]"


def free_port():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


def http(port, path, *, method="GET", body=None, auth=None, timeout=4):
    with closing(HTTPConnection("127.0.0.1", port, timeout=timeout)) as client:
        headers = {"Content-Type": "application/json"}
        if auth:
            headers["Authorization"] = auth
        client.request(method, path, json.dumps(body) if body is not None else None, headers)
        response = client.getresponse()
        data = response.read(4 * 1024 * 1024)
        return response.status, json.loads(data) if data else None


def until(callback, *, timeout=15, message="Condition did not become ready."):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            result = callback()
            if result:
                return result
        except OSError:
            pass
        time.sleep(0.08)
    raise AssertionError(message)


@contextmanager
def server_process(args, root, environment):
    process = subprocess.Popen(args, cwd=root, env=environment, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        yield process
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=6)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=3)


def isolated_environment(base):
    env = {key: value for key, value in os.environ.items() if key in {"PATH", "USER", "LANG", "LC_ALL", "SHELL"}}
    for variable, name in (("XDG_CONFIG_HOME", "config"), ("XDG_DATA_HOME", "data"), ("XDG_STATE_HOME", "state"),
                           ("XDG_CACHE_HOME", "cache"), ("TMPDIR", "tmp")):
        folder = base / name
        folder.mkdir(parents=True, exist_ok=True)
        env[variable] = str(folder)
    env.update(OPENCODE_DISABLE_FREE_MODELS="1", OPENCODE_DISABLE_MODELS_FETCH="1", OPENCODE_DISABLE_AUTOUPDATE="1",
               HTTP_PROXY="http://127.0.0.1:1", HTTPS_PROXY="http://127.0.0.1:1", NO_PROXY="127.0.0.1,localhost,::1")
    return env


def configure_model(root, endpoint, *, model="tiny", window=32768, output=192, extra=None):
    model_def = {"limit": {"context": window, "output": output}, "capabilities": {"tools": True}}
    values = {"update": "disable", "websearch": False,
              "model": "fixture/" + model, "enabled_providers": ["fixture"],
              "providers": {"fixture": {"package": "@opencode/ai/providers/openai-compatible",
                            "settings": {"baseURL": endpoint, "apiKey": "loopback-fixture"},
                            "models": {model: model_def, "switched": model_def}}},
              "permission": {"*": "deny", "pmcm_recall": "allow", "pmcm_note": "allow"}}
    if extra:
        values.update(extra)
    (root / "opencode.json").write_text(json.dumps(values), encoding="utf-8")


class ModelFixture(ThreadingHTTPServer):
    def __init__(self):
        super().__init__(("127.0.0.1", 0), ModelHandler)
        self.requests = []
        self.estimate_usage = False

    @property
    def endpoint(self):
        return f"http://127.0.0.1:{self.server_port}/v1"


class ModelHandler(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def do_POST(self):
        raw = self.rfile.read(int(self.headers["Content-Length"]))
        body = json.loads(raw)
        self.server.requests.append(body)
        messages = body.get("messages", [])
        tool_names = {item.get("function", {}).get("name") for item in body.get("tools", [])}
        latest = max((i for i, value in enumerate(messages) if value.get("role") == "user"), default=0)
        called = any(item.get("role") == "tool" for item in messages[latest+1:])
        input_text = json.dumps(messages)
        current = json.dumps(messages[latest]) if messages else ""
        if "Hold for interruption" in current:
            time.sleep(1.5)
        tool = None
        if "Call PMCM recall" in current and "pmcm_recall" in tool_names and not called:
            tool = "pmcm_recall", {"query": "ORCHID"}
        elif "Call PMCM note" in current and "pmcm_note" in tool_names and not called:
            tool = "pmcm_note", {"kind":"decision","title":"Fixture persisted decision","text":"Audited decision ORCHID."}
        if tool:
            call = {"index": 0, "id": "call_" + tool[0] + "_fixture", "type": "function",
                    "function": {"name": tool[0], "arguments": json.dumps(tool[1])}}
            chunks = [{"choices": [{"index": 0, "delta": {"role": "assistant", "tool_calls": [call]},
                                    "finish_reason": None}]},
                      {"choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}]}]
        else:
            if "## Objective" in current and "## Next Move" in current:
                answer = ("## Objective\n- Verify the synthetic release.\n## Requirements\n- Preserve ORCHID.\n"
                          "## Decisions\n- Use the local fixture.\n## Work State\n- Review pending.\n"
                          "## Next Move\n- Continue the scoped task.\n## Relevant Files\n- Requirements.\n"
                          "## Important Context\n- ORCHID.")
            else:
                answer = "ORCHID" if "ORCHID" in input_text else "fixture answer"
            chunks = [{"choices": [{"index": 0, "delta": {"role": "assistant", "content": answer}, "finish_reason": None}]},
                      {"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]}]
        tokens = max(31, len(input_text.encode()) // 4) if self.server.estimate_usage else 31
        chunks.append({"choices": [], "usage": {"prompt_tokens": tokens, "completion_tokens": 5, "total_tokens": tokens + 5}})
        payload = "".join("data: " + json.dumps({"object": "chat.completion.chunk", "id": "local-fixture",
                          "created": 1, "model": body.get("model", "tiny"), **chunk}) + "\n\n" for chunk in chunks)
        payload = (payload + "data: [DONE]\n\n").encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        try:
            self.wfile.write(payload)
        except (BrokenPipeError, ConnectionResetError):
            pass


@contextmanager
def model_fixture():
    model = ModelFixture()
    worker = Thread(target=model.serve_forever, daemon=True)
    worker.start()
    try:
        yield model
    finally:
        model.shutdown()
        model.server_close()
        worker.join(timeout=2)


class OpenCodeRuntime:
    def __init__(self, executable, root, base):
        self.exe = executable
        self.root = root
        self.base = base
        self.port = free_port()
        self.password = secrets.token_urlsafe(32)
        self.auth = "Basic " + base64.b64encode(("opencode:" + self.password).encode()).decode()

    @contextmanager
    def run(self):
        env = isolated_environment(self.base) | {"OPENCODE_PASSWORD": self.password}
        args = [self.exe, "serve", "--hostname", "127.0.0.1", "--port", str(self.port)]
        with server_process(args, self.root, env) as process:
            until(lambda: process.poll() is None and http(self.port, "/api/info", auth=self.auth)[0] == 200,
                  timeout=8, message="Local OpenCode API never became ready")
            info = self.call("/api/info")
            assert info["version"] == CLIENT_VERSION, info["version"]
            yield self

    def call(self, path, body=None, method=None):
        status, data = http(self.port, path, method=method or ("POST" if body is not None else "GET"),
                            body=body, auth=self.auth)
        if status >= 400:
            raise AssertionError(f"OpenCode API {path.split('?')[0]} HTTP {status}: {data.get('kind') if isinstance(data,dict) else 'error'}")
        return data

    def create(self, title):
        return self.call("/api/session", {"title": title, "location": {"directory": str(self.root)}})["data"]["id"]

    def messages(self, session):
        return self.call(f"/api/session/{session}/message")["data"]

    def prompt(self, session, prompt, *, timeout=25):
        existing = {item["id"] for item in self.messages(session)}
        self.call(f"/api/session/{session}/prompt", {"text": prompt})
        return until(lambda: next((item for item in self.messages(session)
                                   if item["type"] == "idle" and item["id"] not in existing), None),
                     timeout=timeout, message="OpenCode did not report the prompt outcome")


def main():
    executable = os.environ.get("PMCM_OPENCODE_BIN") or shutil.which("opencode")
    assert executable, "Set PMCM_OPENCODE_BIN to the installed 2.5.1 executable"
    base = Path(os.environ["PMCM_TEST_ROOT"])
    with tempfile.TemporaryDirectory(prefix="opencode-contract-", dir=base) as temporary, model_fixture() as model:
        work = Path(temporary).resolve()
        root = work / "project"
        root.mkdir()
        subprocess.run(["git", "init", "-q", str(root)], check=True)
        configure_model(root, model.endpoint)
        db = Store(work / "state.sqlite3")
        project = Projects(db).add("OpenCode fixture", root)
        pid = project["id"]
        bridge = OpenCode(db)
        fixture_file = root / "requirements.md"
        fixture_file.write_text("REQ-001: Report the release marker ORCHID.\n", encoding="utf-8")
        Requirements(db).import_source(pid, fixture_file)
        task = Tasks(db).create(pid, "Resume release", ["Report ORCHID"], requirements=["REQ-001"])
        Records(db).put(pid, "decision", "Release marker", "The release marker is ORCHID.")
        port = free_port()
        bridge.enable(pid, f"http://127.0.0.1:{port}", archive=True, checkpoint_seconds=10)
        env = dict(os.environ) | {"PMCM_API_TOKEN": secrets.token_urlsafe(32)}
        match = os.environ.get("PMCM_INSTALLED_CLI")
        cli = [match] if match else [sys.executable, "-B", "-m", "pmcm.cli"]
        args = [*cli, "--db", str(db.path), "dashboard", "--port", str(port)]
        with server_process(args, Path(__file__).resolve().parents[1], env):
            until(lambda: http(port, "/api/v1/projects", auth="Bearer " + env["PMCM_API_TOKEN"])[0] == 200, timeout=8, message="PMCM dashboard was not reachable")
            runtime = OpenCodeRuntime(executable, root, work / "runtime")
            with runtime.run():
                sid = runtime.create("PMCM isolated integration")
                outcome = runtime.prompt(sid, "Devam et")
                assert outcome["outcome"] == "succeeded", outcome.get("outcome")
                native = runtime.messages(sid)
                assert any(item.get("text") == "Devam et" for item in native), "Prompt changed in durable history"
                assert any(MARKER in json.dumps(item["messages"]) for item in model.requests), "PMCM data missing from context"
                state = until(lambda: bridge.status(pid) if bridge.status(pid)["usage_samples"] else None,
                              message="Scoped bridge never received token usage")
                assert state["usage"]["input"] == 31 and state["usage"]["output"] == 5
                assert state["context"]["capacity"]["window"] == 32768, state.get("context")
                assert state["latest"]["task_id"] == task["id"]
                until(lambda: bridge.status(pid)["checkpoint"], message="PMCM did not checkpoint the terminal event")
                until(lambda: Records(db).search(pid, "Devam", kind="opencode_message"),
                      message="PMCM did not archive the opt-in visible user message")
                model.requests.clear()
                second = runtime.prompt(sid, "Call PMCM recall")
                assert second["outcome"] == "succeeded"
                assert any({"pmcm_recall", "pmcm_note"} <= {tool.get("function",{}).get("name")
                           for tool in request.get("tools",[])} for request in model.requests), "Custom tools were not registered"
                assert any(any(msg.get("role") == "tool" for msg in item["messages"]) for item in model.requests), "Recall did not execute"
                assert sum(MARKER in json.dumps(item["messages"]) for item in model.requests) == 1, "Duplicate same-turn context"
                assert runtime.prompt(sid, "Call PMCM note")["outcome"] == "succeeded"
                until(lambda: any(record["title"] == "Fixture persisted decision" for record in Records(db).list(pid, "decision")),
                      message="OpenCode did not persist the explicit PMCM note")
                task_test = root / "test_fixture.py"
                task_test.write_text("import unittest\nclass Fixture(unittest.TestCase):\n    def test_marker(self): self.assertTrue(True)\n")
                runtime.call(f"/api/session/{sid}/shell", {"command":"python3 -B -m unittest discover -p test_fixture.py", "agent":"build"})
                until(lambda: any(event["type"]=="test.observed" and event["exit_code"]==0
                                  for event in bridge.status(pid)["events"]),
                      message="OpenCode shell completion did not expose the test exit")
                bridge.disable(pid)
                model.requests.clear()
                assert runtime.prompt(sid, "Continue after bridge disable")["outcome"] == "succeeded"
                assert all(MARKER not in json.dumps(item["messages"]) for item in model.requests)
        print("Installed OpenCode 2.5.1 verified scoped activation, Devam et, context limits, deduplication, custom tools, test exit, provider counters, transcript, checkpoint and fail-open disable.")


if __name__ == "__main__":
    main()
