"""Matched two-turn benchmark using the operator's configured loopback model."""

from contextlib import closing
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time
from urllib.parse import urlsplit

from opencode_acceptance import new_root, pmcm_server
from opencode_runtime import OpenCodeRuntime, configure_model, free_port
from pmcm.opencode import OpenCode
from pmcm.projects import Projects
from pmcm.records import Records
from pmcm.requirements import Requirements
from pmcm.store import Store
from pmcm.tasks import Tasks

FACTS = "The release marker is ORCHID. The registered test runner prefix is python3 -m unittest."
DUPLICATES = 40
DISTRACTION = "Archived note: a discarded shipping layout used a plain inventory list."
QUESTIONS = (
    ("Return only the registered release marker from project memory.", "ORCHID"),
    ("Return only the registered test runner prefix without extra flags.", "python3 -m unittest"),
)


def existing_model():
    root = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    config_path = root / "opencode/opencode.json"
    config = json.loads(config_path.read_text())
    provider_id, model = config["model"].split("/", 1)
    provider = (config.get("providers") or config["provider"])[provider_id]
    endpoint = (provider.get("settings") or provider.get("options"))["baseURL"]
    address = urlsplit(endpoint)
    if (address.scheme != "http" or address.hostname not in ("localhost", "127.0.0.1")
            or address.username or address.password or address.query or address.fragment or not address.port):
        raise RuntimeError("Benchmark requires an existing HTTP loopback model endpoint.")
    endpoint = f"http://127.0.0.1:{address.port}{address.path.rstrip('/')}"
    with closing(HTTPConnection("127.0.0.1", address.port, timeout=4)) as connection:
        connection.request("GET", address.path.rstrip("/") + "/models")
        response = connection.getresponse()
        assert response.status == 200, "The configured model inventory is unavailable."
        models = [row["id"] for row in json.loads(response.read(262144))["data"]]
    if model not in models:
        raise RuntimeError("The configured model is absent from the current local inventory.")
    limits = provider["models"][model].get("limit", {})
    window = limits.get("context", 65536)
    return endpoint, model, window, models


def task_passed(messages, expected):
    parts = []
    for message in messages:
        if message["type"] == "assistant":
            for part in message.get("content", []):
                if part.get("type") == "text":
                    parts.append(part.get("text", ""))
    return expected.casefold() in "\n".join(parts).casefold()


def native_metrics(messages):
    fields = {key: [] for key in ("input", "output", "reasoning", "cache_read", "cache_write")}
    for item in messages:
        if item["type"] != "assistant":
            continue
        for key, values in fields.items():
            tokens = item.get("tokens", {})
            value = tokens.get("cache", {}).get(key.removeprefix("cache_")) if key.startswith("cache_") else tokens.get(key)
            if isinstance(value, int) and value >= 0:
                values.append(value)
    return {key: sum(values) if values else None for key, values in fields.items()}


def process_metrics(pid):
    try:
        result = subprocess.run(["ps", "-o", "rss=,time=", "-p", str(int(pid))],
                                capture_output=True, text=True, check=True, timeout=2)
        rss, clock = result.stdout.split()
        cpu = 0
        for component in clock.split(":"):
            cpu = cpu * 60 + float(component)
        return {"rss_bytes": int(rss) * 1024, "cpu_seconds": round(cpu, 3)}
    except (OSError, subprocess.SubprocessError, ValueError):
        return {"rss_bytes": None, "cpu_seconds": None}


def run_case(executable, work, model, endpoint, window, enabled):
    root = new_root(work / "project")
    configure_model(root, endpoint, model=model, window=window, output=256)
    db = Store(work / "memory.sqlite3")
    pid = Projects(db).add("Synthetic inventory", root)["id"]
    requirements = root / "requirements.md"
    requirements.write_text("REQ-001: " + FACTS + "\n")
    Requirements(db).import_source(pid, requirements)
    Tasks(db).create(pid, "Recover release evidence", ["Report both registered values"], requirements=["REQ-001"])
    Records(db).put(pid, "decision", "Evidence provenance", "Retrieve the latest release and test requirement.")
    port = free_port()
    if enabled:
        OpenCode(db).enable(pid, f"http://127.0.0.1:{port}", context_bytes=2048)
    runtime = OpenCodeRuntime(executable, root, work / "runtime")
    refs = FACTS + "\n" + "\n".join([DISTRACTION] * DUPLICATES)
    with pmcm_server(db, port), runtime.run():
        session = runtime.create("Matched PMCM acceptance")
        process_id = runtime.call("/api/info")["pid"]
        start = time.monotonic()
        observed = []
        for question, expected in QUESTIONS:
            prior_ids = {item["id"] for item in runtime.messages(session)}
            prompt = question if enabled else question + "\n\nProject reference dossier:\n" + refs
            outcome = runtime.prompt(session, prompt, timeout=95)
            recent = [item for item in runtime.messages(session) if item["id"] not in prior_ids]
            observed.append({"passed": outcome["outcome"] == "succeeded" and task_passed(recent, expected),
                             "usage": native_metrics(recent)})
        seconds = round(time.monotonic() - start, 3)
        metrics = process_metrics(process_id)
        bridge = OpenCode(db).status(pid)
        later = runtime.messages(session)
        total = native_metrics(later)
        disk = sum(path.stat().st_size for path in (work / "runtime").rglob("*") if path.is_file())
        return {"turns": observed, "duration_seconds": seconds, "provider_usage": total, "opencode_process": metrics,
                "opencode_runtime_bytes": disk, "pmcm_database_bytes": db.path.stat().st_size,
                "source_dossier_repetitions_sent": 0 if enabled else DUPLICATES * len(QUESTIONS),
                "latest_pmcm_input_estimate": bridge["context"]["capacity"]["existing"] if bridge["context"] else None,
                "latest_pmcm_insert_estimate": bridge["estimated_context"], "durable_messages": len(later),
                "same_session_both_turns": True}


def main():
    executable = os.environ.get("PMCM_OPENCODE_BIN") or shutil.which("opencode")
    endpoint, model, window, inventory = existing_model()
    with tempfile.TemporaryDirectory(prefix="oc-model-bench-", dir=os.environ["PMCM_TEST_ROOT"]) as temporary:
        root = Path(temporary).resolve()
        measure = {}
        for mode in ("disabled", "enabled"):
            work = root / mode
            work.mkdir()
            measure[mode] = run_case(executable, work, model, endpoint, window, mode == "enabled")
        result = {"model": model, "inventory": inventory, "configured_context": window, "output_limit": 256,
                  "workload": "two matched continuation questions in one session per mode", "runs": measure}
        before, after = (measure[key]["provider_usage"]["input"] for key in ("disabled", "enabled"))
        result["input_token_delta"] = before - after if before is not None and after is not None else None
        print(json.dumps(result, indent=2), flush=True)
        assert all(turn["passed"] for turn in measure["enabled"]["turns"]), "A PMCM-enabled task did not pass"
        assert before is not None and after is not None and measure["enabled"]["latest_pmcm_insert_estimate"], "Missing real token or context evidence"


if __name__ == "__main__":
    main()
