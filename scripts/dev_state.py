#!/usr/bin/env python3
"""Journal coordinated changes to PMCM's development memory."""

import argparse
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

MEM = Path(__file__).resolve().parent.parent / ".project-memory"
WRITABLE = frozenset({
    "ACTIVE_OPERATION.json", "RECOVERY_STATE.json", "TASK_QUEUE.json", "REQUIREMENTS_MATRIX.json",
    "CURRENT_STATE.md", "PROJECT_OVERVIEW.md", "ARCHITECTURE_DECISIONS.md", "SESSION_HANDOFF.md",
    "NEXT_ACTIONS.md", "IMPLEMENTATION_PROGRESS.md", "KNOWN_ISSUES.md", "TEST_RESULTS.md",
    "COMPLETED_TASKS.md", "PENDING_TASKS.md", "FILE_MANIFEST.json", "PHASE_2_1_REQUIREMENTS.json",
})
LEASE_SECONDS = 900


def utc():
    return datetime.now(timezone.utc)


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def digest(value):
    return hashlib.sha256(value).hexdigest()


def load(path):
    if path.is_symlink():
        raise RuntimeError("Unsafe development state symlink.")
    return json.loads(path.read_text(encoding="utf-8"))


@contextmanager
def locked(mem=MEM, *, write=False):
    logs = mem / "logs"
    if mem.is_symlink() or logs.is_symlink():
        raise RuntimeError("Unsafe development memory path.")
    flags = (os.O_RDWR | os.O_CREAT) if write else os.O_RDONLY
    try:
        fd = os.open(logs / "development-state.lock", flags | getattr(os, "O_NOFOLLOW", 0), 0o600)
    except FileNotFoundError:
        if write:
            raise
        yield
        return
    try:
        fcntl.flock(fd, fcntl.LOCK_EX if write else fcntl.LOCK_SH)
        yield
    finally:
        os.close(fd)


def atomic(path, raw):
    if path.is_symlink():
        raise RuntimeError("Unsafe development state target.")
    temporary = path.with_name("." + uuid4().hex + ".tmp")
    with temporary.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    temporary.replace(path)


def pending(mem=MEM):
    pointer = mem / "logs" / "state-transaction.json"
    try:
        state = load(pointer)
    except FileNotFoundError:
        return None
    if state["status"] == "APPLYING":
        return state
    return None


def reconcile(mem=MEM):
    """Complete a previously prepared batch, detecting outside edits first. Caller owns lock."""
    state = pending(mem)
    if not state:
        return None
    txid = state["id"]
    if len(txid) != 32 or any(char not in "0123456789abcdef" for char in txid):
        raise RuntimeError("Invalid transaction ID.")
    version = mem / "recovery-history" / ("state-" + txid)
    if version.is_symlink() or version.parent.is_symlink():
        raise RuntimeError("Unsafe development state history.")
    journal = load(version / "manifest.json")
    for name, info in journal["files"].items():
        if name not in WRITABLE or (mem / name).is_symlink() or (version / f"new-{name}").is_symlink():
            raise RuntimeError("Unsafe development state journal.")
        actual = digest((mem / name).read_bytes())
        if actual not in (info["previous"], info["next"]):
            raise RuntimeError(f"Development state conflict in {name}. Reconcile the external edit.")
        if digest((version / f"new-{name}").read_bytes()) != info["next"]:
            raise RuntimeError(f"Development state journal fingerprint mismatch in {name}.")
    for name, info in journal["files"].items():
        if digest((mem / name).read_bytes()) != info["next"]:
            atomic(mem / name, (version / f"new-{name}").read_bytes())
    events = mem / "DEVELOPMENT_EVENTS.jsonl"
    if events.is_symlink():
        raise RuntimeError("Unsafe event journal.")
    event = journal["event"]
    event["transaction_id"] = txid
    with events.open("rb") as stream:
        found = any(json.loads(line).get("transaction_id") == txid for line in stream if line.strip())
    if not found:
        line = (json.dumps(event, ensure_ascii=False) + "\n").encode()
        fd = os.open(events, os.O_WRONLY | os.O_APPEND | getattr(os, "O_NOFOLLOW", 0))
        with os.fdopen(fd, "ab") as stream:
            stream.write(line)
            stream.flush()
            os.fsync(stream.fileno())
    atomic(mem / "logs" / "state-transaction.json", encoded({"id": txid, "status": "COMMITTED"}))
    return txid


def publish(mem, changes, event):
    """Preserve a redo record before publishing any mutable state. Caller owns lock."""
    if pending(mem):
        raise RuntimeError("Reconcile the pending development transaction first.")
    parent = mem / "recovery-history"
    if parent.is_symlink() or not changes or not changes.keys() <= WRITABLE:
        raise RuntimeError("Unsafe development state transaction.")
    txid = uuid4().hex
    version = parent / ("state-" + txid)
    version.mkdir(mode=0o700)
    files = {}
    for name, value in changes.items():
        path = mem / name
        if path.is_symlink():
            raise RuntimeError("Unsafe development memory file.")
        old = path.read_bytes()
        new = encoded(value) if name.endswith(".json") else value.encode("utf-8")
        files[name] = {"previous": digest(old), "next": digest(new)}
        atomic(version / f"old-{name}", old)
        atomic(version / f"new-{name}", new)
    atomic(version / "manifest.json", encoded({"files": files, "event": event | {"timestamp": utc().isoformat()}}))
    atomic(mem / "logs" / "state-transaction.json", encoded({"id": txid, "status": "APPLYING"}))
    return reconcile(mem)


def operation_health(operation, now=None):
    if operation.get("status") in {"IDLE", "COMPLETED", "FAILED", "CANCELLED"}:
        return "CLOSED"
    lease = operation.get("lease")
    if not isinstance(lease, dict) or not lease.get("owner"):
        return "UNCONFIRMED"
    try:
        expires = datetime.fromisoformat(lease["expires_at"])
        return "ACTIVE" if expires > (now or utc()) else "EXPIRED"
    except (KeyError, TypeError, ValueError):
        return "UNCONFIRMED"


def lease(owner):
    if not owner or len(owner) > 128:
        raise RuntimeError("Supply a valid development operation owner.")
    now = utc()
    return {"owner": owner, "heartbeat_at": now.isoformat(),
            "expires_at": (now + timedelta(seconds=LEASE_SECONDS)).isoformat()}


def evidence_for(labels):
    results = {}
    for path in sorted((MEM / "test-evidence").glob("*/RESULT.json")):
        value = load(path)
        if value.get("label") in labels:
            results[value["label"]] = (path, value)
    evidence = []
    for label in labels:
        path, result = results[label]
        if result["status"] != "PASSED" or result["exit_code"] != 0:
            raise RuntimeError(f"Evidence failed for {label}.")
        evidence.append({"label": label, "run_id": result["run_id"], "result": str(path.relative_to(MEM.parent))})
    return evidence


def perform(args):
    with locked(write=True):
        reconcile(MEM)
        if args.action == "reconcile":
            return
        state = load(MEM / "RECOVERY_STATE.json")
        queue = load(MEM / "TASK_QUEUE.json")
        operation = load(MEM / "ACTIVE_OPERATION.json")
        task = next(t for t in queue["tasks"] if t["task_id"] == args.task)
        event = {"task_id": args.task}
        now = utc().isoformat()
        if args.action in {"claim", "heartbeat"}:
            if operation.get("task_id") != args.task or operation.get("status") != "IN_PROGRESS":
                raise RuntimeError("This task has no operation to claim.")
            if operation_health(operation) == "ACTIVE" and operation["lease"]["owner"] != args.owner:
                raise RuntimeError("Another owner has a live lease.")
            operation["lease"] = lease(args.owner)
            publish(MEM, {"ACTIVE_OPERATION.json": operation},
                    event | {"event_type": "OPERATION_HEARTBEAT", "operation_id": operation["operation_id"]})
            return
        if args.action == "begin":
            policy = load(MEM / "DEVELOPMENT_POLICY.json")
            if task["phase"] != policy["authorized_phase"] or (
                task["phase"] == 2 and
                (not policy.get("phase_2_authorized") or task.get("stage") != "2.1"
                 or policy.get("authorized_stage") != "2.1" or policy.get("authorized_integration") != "opencode")
            ):
                raise RuntimeError("Task is outside the authorized stage.")
            if operation_health(operation) != "CLOSED":
                raise RuntimeError("Close or reconcile the previous operation first.")
            verified = {item["task_id"] for item in queue["tasks"] if item["status"] == "VERIFIED"}
            if task["status"] not in {"PENDING", "READY", "FAILED"} or not set(task["dependencies"]) <= verified:
                raise RuntimeError("Task is not eligible.")
            operation = {"schema_version": 1, "operation_id": "OP-" + uuid4().hex[:12], "task_id": args.task,
                         "status": "IN_PROGRESS", "started_at": now, "intended_action": task["title"],
                         "requirement_ids": task["requirement_ids"], "lease": lease(args.owner),
                         "expected_modified_files": args.file, "verification_commands": args.verify,
                         "recovery_instructions": args.next}
            task["status"] = "IN_PROGRESS"
            state["last_verified_git_commit"] = subprocess.check_output(
                ["git", "rev-parse", "HEAD"], cwd=MEM.parent, text=True).strip()
            event["event_type"] = "OPERATION_STARTED"
            next_action = args.next
        else:
            if (operation.get("task_id") != args.task or operation.get("status") != "IN_PROGRESS"
                    or operation.get("lease", {}).get("owner") != args.owner):
                raise RuntimeError("This operation belongs to another owner.")
            evidence = evidence_for(args.evidence)
            if not evidence:
                raise RuntimeError("Verified task needs evidence.")
            task.update(status="VERIFIED", verification_evidence=evidence)
            actual = set()
            for command in (["git", "diff", "--name-only", "HEAD", "-z"],
                            ["git", "ls-files", "--others", "--exclude-standard", "-z"]):
                actual.update(item for item in subprocess.check_output(command, cwd=MEM.parent).decode().split("\0") if item)
            operation.update(status="COMPLETED", completed_at=now, actual_modified_files=sorted(actual),
                             outcome="VERIFIED", verification_evidence=evidence, remaining_work=[args.next])
            state["last_successful_test"] = evidence[-1]
            event.update(event_type="OPERATION_COMPLETED", evidence=evidence)
            next_action = args.next
        completed = [item["task_id"] for item in queue["tasks"] if item["status"] == "VERIFIED"]
        for item in queue["tasks"]:
            if item["status"] == "PENDING" and set(item["dependencies"]) <= set(completed):
                item["status"] = "READY"
        upcoming = task if args.action == "begin" else next((x for x in queue["tasks"] if x["status"] == "READY"), None)
        queue["updated_at"] = now
        state.update(current_task_id=upcoming["task_id"] if upcoming else None,
                     current_task_status=upcoming["status"] if upcoming else "VERIFIED",
                     current_step=next_action, next_actions=[next_action], last_updated_at=now,
                     completed_tasks=completed, pending_tasks=[x["task_id"] for x in queue["tasks"]
                                                               if x["status"] in {"READY", "PENDING"}],
                     relevant_requirement_ids=upcoming["requirement_ids"] if upcoming else [])
        changes = {"TASK_QUEUE.json": queue, "ACTIVE_OPERATION.json": operation, "RECOVERY_STATE.json": state,
                   "NEXT_ACTIONS.md": f"# Next Actions\n\n{next_action}\n",
                   "SESSION_HANDOFF.md": "# Session Handoff\n\nRun the AGENTS.md bootstrap on “Devam et”. "
                                        f"Inspect the operation journal and recover task state.\n\n{next_action}\n"}
        if args.action == "finish":
            if task.get("stage") == "2.1":
                requirements = load(MEM / "PHASE_2_1_REQUIREMENTS.json")
                for item in requirements["requirements"]:
                    if item["task_id"] == args.task:
                        item.update(status="VERIFIED", verification_evidence=evidence)
                changes["PHASE_2_1_REQUIREMENTS.json"] = requirements
            changes["IMPLEMENTATION_PROGRESS.md"] = (MEM / "IMPLEMENTATION_PROGRESS.md").read_text() + f"\n- {args.task}. {args.summary}\n"
            changes["TEST_RESULTS.md"] = (MEM / "TEST_RESULTS.md").read_text() + "\n" + "".join(
                f"- {args.task}. {item['label']} passed. Evidence {item['result']}.\n" for item in evidence)
            changes["COMPLETED_TASKS.md"] = "# Completed Tasks\n\n" + "".join(
                f"- {item['task_id']} {item['title']}\n" for item in queue["tasks"] if item["status"] == "VERIFIED")
        changes["PENDING_TASKS.md"] = "# Pending Tasks\n\n" + ("".join(
            f"- {item['task_id']} {item['status']} {item['title']}\n" for item in queue["tasks"]
            if item["status"] != "VERIFIED") or "All authorized tasks are verified.\n")
        publish(MEM, changes, event | {"operation_id": operation["operation_id"]})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("reconcile")
    for action in ("claim", "heartbeat", "begin", "finish"):
        command = commands.add_parser(action)
        command.add_argument("task")
        command.add_argument("--owner", required=True)
        if action in ("begin", "finish"):
            command.add_argument("--next", required=True)
        if action == "begin":
            command.add_argument("--file", action="append", default=[])
            command.add_argument("--verify", action="append", default=[])
        if action == "finish":
            command.add_argument("--evidence", required=True, action="append")
            command.add_argument("--summary", required=True)
    args = parser.parse_args()
    perform(args)
    if args.action in {"begin", "finish"}:
        from checkpoint import create_checkpoint
        print(json.dumps(create_checkpoint(f"{args.action}-{args.task}")))


if __name__ == "__main__":
    main()
