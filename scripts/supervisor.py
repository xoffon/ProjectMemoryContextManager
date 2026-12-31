#!/usr/bin/env python3

import argparse
import fcntl
import json
import os
import signal
import subprocess
import sys
import threading
from pathlib import Path
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parent.parent
MEM = ROOT / ".project-memory"
LOGS = MEM / "logs"

POLICY = MEM / "DEVELOPMENT_POLICY.json"
LOCK = LOGS / "supervisor.lock"
LOG = LOGS / "supervisor.jsonl"
CHECKPOINT = ROOT / "scripts" / "checkpoint.py"

STOP = threading.Event()

def utc_now():
    return datetime.now(timezone.utc).isoformat()

def validate_paths():
    for path in (MEM, LOGS, POLICY, LOCK, LOG, CHECKPOINT):
        if path.is_symlink():
            raise RuntimeError(f"Unsafe symlink: {path}")

        if not path.resolve().is_relative_to(ROOT):
            raise RuntimeError(f"Unsafe path: {path}")

def write_event(event_type, **details):
    event = {
        "timestamp": utc_now(),
        "event_type": event_type,
        "pid": os.getpid(),
        **details
    }

    flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND
    flags |= getattr(os, "O_NOFOLLOW", 0)

    fd = os.open(LOG, flags, 0o600)

    with os.fdopen(fd, "a", encoding="utf-8") as f:
        f.write(json.dumps(event, ensure_ascii=False) + "\n")
        f.flush()
        os.fsync(f.fileno())

def read_policy():
    data = json.loads(
        POLICY.read_text(encoding="utf-8")
    )

    interval = data.get(
        "checkpoint_interval_seconds", 300
    )

    if (
        type(interval) is not int
        or not 10 <= interval <= 86400
    ):
        raise ValueError("Invalid checkpoint interval")

    return interval

def checkpoint_once(reason):
    result = subprocess.run(
        [
            sys.executable,
            str(CHECKPOINT),
            "--reason",
            reason
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=180
    )

    if result.returncode != 0:
        raise RuntimeError(
            result.stderr.strip() or
            "Checkpoint command failed"
        )

    data = json.loads(result.stdout)

    write_event(
        "CHECKPOINT_CHECK",
        result=data
    )

    return data

def stop_handler(signum, frame):
    STOP.set()

def open_lock():
    flags = os.O_RDWR | os.O_CREAT
    flags |= getattr(os, "O_NOFOLLOW", 0)

    fd = os.open(LOCK, flags, 0o600)
    return os.fdopen(fd, "r+")

def acquire_lock():
    handle = open_lock()

    try:
        fcntl.flock(
            handle.fileno(),
            fcntl.LOCK_EX | fcntl.LOCK_NB
        )
    except BlockingIOError:
        handle.close()
        raise RuntimeError(
            "Another supervisor is already running."
        )

    return handle

def show_status():
    if not LOCK.exists():
        print(json.dumps({
            "running": False,
            "project": str(ROOT)
        }, indent=2))
        return

    with open_lock() as handle:
        try:
            fcntl.flock(
                handle.fileno(),
                fcntl.LOCK_EX | fcntl.LOCK_NB
            )
            running = False
        except BlockingIOError:
            running = True

        print(json.dumps({
            "running": running,
            "project": str(ROOT),
            "interval_seconds": read_policy(),
            "log": str(LOG)
        }, indent=2))

def run_supervisor(once=False, override=None):
    interval = override if override is not None else read_policy()

    if not 10 <= interval <= 86400:
        raise ValueError("Invalid interval")

    with acquire_lock():
        signal.signal(signal.SIGTERM, stop_handler)
        signal.signal(signal.SIGINT, stop_handler)

        write_event(
            "SUPERVISOR_STARTED",
            interval_seconds=interval,
            once=once
        )

        print(
            f"PMCM Supervisor started. PID={os.getpid()}",
            flush=True
        )

        print(
            f"Checkpoint interval: {interval} seconds",
            flush=True
        )

        try:
            while not STOP.is_set():
                try:
                    result = checkpoint_once(
                        "supervisor-periodic"
                    )

                    print(
                        utc_now(),
                        result["status"],
                        result.get("checkpoint_id"),
                        flush=True
                    )

                except Exception as exc:
                    write_event(
                        "CHECKPOINT_ERROR",
                        error=str(exc)
                    )

                    print(
                        f"Checkpoint error: {exc}",
                        file=sys.stderr,
                        flush=True
                    )

                    if once:
                        raise

                if once:
                    break

                STOP.wait(interval)

        finally:
            write_event("SUPERVISOR_STOPPED")

            print(
                "PMCM Supervisor stopped.",
                flush=True
            )

def main():
    parser = argparse.ArgumentParser(
        description="Independent PMCM development supervisor"
    )

    parser.add_argument(
        "--once",
        action="store_true"
    )

    parser.add_argument(
        "--status",
        action="store_true"
    )

    parser.add_argument(
        "--interval",
        type=int
    )

    args = parser.parse_args()

    validate_paths()

    if args.status:
        show_status()
    else:
        run_supervisor(
            once=args.once,
            override=args.interval
        )

if __name__ == "__main__":
    main()
