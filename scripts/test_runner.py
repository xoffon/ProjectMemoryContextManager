#!/usr/bin/env python3

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from uuid import uuid4

from checkpoint import (
    ROOT,
    MEM,
    create_checkpoint,
)

EVIDENCE = MEM / "test-evidence"

def utc_now():
    return datetime.now(timezone.utc).isoformat()

def save_json(path, data):
    with path.open("x", encoding="utf-8") as f:
        json.dump(
            data,
            f,
            indent=2,
            ensure_ascii=False
        )
        f.write("\n")
        f.flush()
        os.fsync(f.fileno())

def main():
    parser = argparse.ArgumentParser(
        description="PMCM verification evidence runner"
    )

    parser.add_argument(
        "--label",
        required=True
    )

    parser.add_argument(
        "--timeout",
        type=int,
        default=1800
    )

    parser.add_argument(
        "command",
        nargs=argparse.REMAINDER
    )

    args = parser.parse_args()
    command = args.command

    if command and command[0] == "--":
        command = command[1:]

    if not command:
        parser.error("Command required after --")

    if args.timeout <= 0:
        parser.error("Timeout must be positive")

    if EVIDENCE.is_symlink() or MEM.is_symlink():
        raise RuntimeError("Unsafe evidence directory")

    run_id = (
        datetime.now(timezone.utc).strftime(
            "%Y%m%dT%H%M%S%fZ"
        )
        + "-" + uuid4().hex[:8]
    )

    directory = EVIDENCE / run_id
    directory.mkdir(exist_ok=False, mode=0o700)

    before = create_checkpoint(
        "before-verification"
    )

    started = utc_now()
    clock = time.monotonic()

    save_json(directory / "STARTED.json", {
        "run_id": run_id,
        "label": args.label,
        "command": command,
        "started_at": started,
        "checkpoint": before,
        "status": "RUNNING"
    })

    exit_code = None
    status = "ERROR"
    error = None

    try:
        with (
            (directory / "stdout.log").open("xb") as stdout,
            (directory / "stderr.log").open("xb") as stderr
        ):
            result = subprocess.run(
                command,
                cwd=ROOT,
                stdout=stdout,
                stderr=stderr,
                timeout=args.timeout,
                shell=False
            )

        exit_code = result.returncode
        status = (
            "PASSED" if exit_code == 0
            else "FAILED"
        )

    except subprocess.TimeoutExpired:
        status = "TIMEOUT"

    except KeyboardInterrupt:
        status = "INTERRUPTED"

    except OSError as exc:
        error = str(exc)

    report = {
        "schema_version": 1,
        "run_id": run_id,
        "label": args.label,
        "command": command,
        "started_at": started,
        "completed_at": utc_now(),
        "duration_seconds": round(
            time.monotonic() - clock, 3
        ),
        "status": status,
        "exit_code": exit_code,
        "error": error,
        "checkpoint_before": before,
        "stdout": str(directory / "stdout.log"),
        "stderr": str(directory / "stderr.log")
    }

    save_json(directory / "RESULT.json", report)

    after = create_checkpoint(
        "after-verification"
    )

    save_json(
        directory / "CHECKPOINT_AFTER.json",
        after
    )

    print(json.dumps(
        report,
        indent=2,
        ensure_ascii=False
    ))

    print("\nEvidence:", directory)

    if status != "PASSED":
        sys.exit(1)

if __name__ == "__main__":
    main()
