#!/usr/bin/env python3

import argparse
import hashlib
import json
import os
import subprocess
import stat
from pathlib import Path
from datetime import datetime, timezone
from uuid import uuid4

from dev_state import locked, pending

ROOT = Path(__file__).resolve().parent.parent
MEM = ROOT / ".project-memory"
CHECKPOINTS = MEM / "checkpoints"

MAX_FILE_BYTES = 64 * 1024 * 1024

STATE_FILES = [
    "PROJECT_IDENTITY.json",
    "RECOVERY_STATE.json",
    "ACTIVE_OPERATION.json",
    "TASK_QUEUE.json",
    "REQUIREMENTS_MATRIX.json",
    "DEVELOPMENT_POLICY.json",
    "SESSION_HANDOFF.md",
    "CURRENT_STATE.md",
    "NEXT_ACTIONS.md",
    "ARCHITECTURE_DECISIONS.md",
    "TEST_RESULTS.md",
]

def utc_now():
    return datetime.now(timezone.utc).isoformat()

def git(*args, allow_failure=False):
    result = subprocess.run(
        ["git", "-C", str(ROOT), *args],
        capture_output=True,
        timeout=60
    )

    if result.returncode and not allow_failure:
        raise RuntimeError(
            result.stderr.decode(errors="replace")
        )

    return result.stdout

def sha256_file(path):
    digest = hashlib.sha256()

    with path.open("rb") as f:
        for chunk in iter(
            lambda: f.read(1024 * 1024), b""
        ):
            digest.update(chunk)

    return digest.hexdigest()

def sha256_data(data):
    return hashlib.sha256(data).hexdigest()

def json_bytes(data):
    return json.dumps(
        data,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":")
    ).encode("utf-8")

def safe_path(relative):
    path = ROOT / relative

    if not path.resolve().is_relative_to(ROOT):
        raise ValueError("Path outside project")

    current = path

    while current != ROOT:
        if current.is_symlink():
            raise ValueError("Symlink excluded")
        current = current.parent

    return path

def inspect_file(relative):
    try:
        path = safe_path(relative)

        if not path.exists():
            return {"status": "MISSING"}

        before = path.stat()

        if not stat.S_ISREG(before.st_mode):
            return {"status": "NOT_REGULAR_FILE"}

        if before.st_size > MAX_FILE_BYTES:
            return {
                "status": "SIZE_LIMIT",
                "size": before.st_size
            }

        digest = sha256_file(path)
        after = path.stat()

        if (
            before.st_size != after.st_size
            or before.st_mtime_ns != after.st_mtime_ns
            or before.st_ino != after.st_ino
        ):
            return {"status": "CHANGED_DURING_READ"}

        return {
            "status": "OK",
            "size": after.st_size,
            "sha256": digest
        }

    except (OSError, ValueError) as exc:
        return {
            "status": "UNAVAILABLE",
            "reason": str(exc)
        }

def collect_manifest():
    raw = git(
        "ls-files",
        "--cached",
        "--others",
        "--exclude-standard",
        "-z"
    )

    names = sorted({
        os.fsdecode(item)
        for item in raw.split(b"\0")
        if item
    })

    return {
        name: inspect_file(name)
        for name in names
    }

def collect_state():
    result = {}

    for name in STATE_FILES:
        try:
            path = safe_path(
                ".project-memory/" + name
            )

            if not path.is_file():
                result[name] = {
                    "status": "MISSING"
                }
                continue

            if path.stat().st_size > 4 * 1024 * 1024:
                result[name] = {
                    "status": "SIZE_LIMIT"
                }
                continue

            if name.endswith(".json"):
                result[name] = {
                    "status": "OK",
                    "data": json.loads(
                        path.read_text(encoding="utf-8")
                    )
                }
            else:
                result[name] = {
                    "status": "OK",
                    "sha256": sha256_file(path)
                }

        except (OSError, ValueError) as exc:
            result[name] = {
                "status": "INVALID",
                "reason": str(exc)
            }

    return result

def collect_snapshot():
    status = git(
        "status",
        "--porcelain=v1",
        "--untracked-files=all"
    ).decode(errors="replace")

    commit = git(
        "rev-parse",
        "--verify",
        "HEAD",
        allow_failure=True
    ).decode().strip() or None

    branch = git(
        "branch",
        "--show-current"
    ).decode().strip()

    manifest = collect_manifest()
    state = collect_state()

    master = inspect_file(
        ".project-memory/MASTER_REQUIREMENTS.md"
    )

    return {
        "git": {
            "branch": branch,
            "head": commit,
            "status": status
        },
        "manifest": manifest,
        "development_state": state,
        "master_requirements": master
    }

def latest_valid_checkpoint():
    for path in sorted(
        CHECKPOINTS.glob("*.json"),
        reverse=True
    ):
        try:
            if path.is_symlink():
                continue

            data = json.loads(
                path.read_text(encoding="utf-8")
            )

            expected = data.get("fingerprint")
            actual = sha256_data(
                json_bytes(data["snapshot"])
            )

            if expected == actual:
                return data

        except (OSError, ValueError, KeyError, TypeError):
            continue

    return None

def create_checkpoint(reason, force=False):
    with locked(MEM, write=True):
        if pending(MEM):
            return {"status": "STATE_TRANSACTION_PENDING", "checkpoint_id": None}
        return _create_checkpoint(reason, force)


def _create_checkpoint(reason, force):
    if MEM.is_symlink() or CHECKPOINTS.is_symlink():
        raise RuntimeError("Unsafe memory directory")

    snapshot = collect_snapshot()
    fingerprint = sha256_data(json_bytes(snapshot))
    previous = latest_valid_checkpoint()

    if (
        previous
        and previous["fingerprint"] == fingerprint
        and not force
    ):
        return {
            "status": "UNCHANGED",
            "checkpoint_id": previous["checkpoint_id"]
        }

    checkpoint_id = (
        datetime.now(timezone.utc).strftime(
            "%Y%m%dT%H%M%S%fZ"
        )
        + "-"
        + uuid4().hex[:8]
    )

    checkpoint = {
        "schema_version": 1,
        "checkpoint_id": checkpoint_id,
        "created_at": utc_now(),
        "reason": reason,
        "fingerprint": fingerprint,
        "previous_checkpoint_id": (
            previous["checkpoint_id"]
            if previous else None
        ),
        "verification_status": "OBSERVED_ONLY",
        "source_backup": False,
        "snapshot": snapshot
    }

    destination = CHECKPOINTS / (
        checkpoint_id + ".json"
    )

    temporary = CHECKPOINTS / (
        "." + checkpoint_id + ".tmp"
    )

    with temporary.open("x", encoding="utf-8") as f:
        json.dump(
            checkpoint,
            f,
            indent=2,
            ensure_ascii=False
        )
        f.write("\n")
        f.flush()
        os.fsync(f.fileno())

    # Publish without replacing an existing checkpoint.
    os.link(temporary, destination)

    # Remove only the temporary file created by this run.
    temporary.unlink()

    return {
        "status": "CREATED",
        "checkpoint_id": checkpoint_id,
        "files_observed": len(snapshot["manifest"]),
        "git_head": snapshot["git"]["head"],
        "verification_status": "OBSERVED_ONLY",
        "path": str(destination)
    }

def main():
    parser = argparse.ArgumentParser(
        description="PMCM development checkpoint utility"
    )

    parser.add_argument(
        "--reason",
        default="manual"
    )

    parser.add_argument(
        "--force",
        action="store_true"
    )

    parser.add_argument(
        "--latest",
        action="store_true"
    )

    args = parser.parse_args()

    if args.latest:
        checkpoint = latest_valid_checkpoint()

        if checkpoint is None:
            print("No valid checkpoint found.")
            raise SystemExit(1)

        result = {
            "checkpoint_id": checkpoint["checkpoint_id"],
            "created_at": checkpoint["created_at"],
            "reason": checkpoint["reason"],
            "verification_status": (
                checkpoint["verification_status"]
            ),
            "fingerprint": checkpoint["fingerprint"],
            "files_observed": len(
                checkpoint["snapshot"]["manifest"]
            )
        }
    else:
        result = create_checkpoint(
            reason=args.reason,
            force=args.force
        )

    print(json.dumps(
        result,
        indent=2,
        ensure_ascii=False
    ))

if __name__ == "__main__":
    main()
