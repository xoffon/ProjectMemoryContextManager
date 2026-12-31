#!/usr/bin/env python3

import json
from collections import Counter

from checkpoint import MEM
from recover import generate_report
from verify_integrity import verify

def latest_test():
    directory = MEM / "test-evidence"

    if directory.is_symlink():
        return None

    for run in sorted(
        directory.iterdir(), reverse=True
    ):
        if run.is_symlink() or not run.is_dir():
            continue

        result = run / "RESULT.json"

        if result.is_symlink():
            continue

        if not result.exists():
            if (run / "STARTED.json").is_file():
                return {
                    "run_id": run.name,
                    "status": "NO_FINAL_RESULT"
                }
            continue

        try:
            data = json.loads(
                result.read_text(encoding="utf-8")
            )

            return {
                "label": data.get("label"),
                "status": data.get("status"),
                "exit_code": data.get("exit_code"),
                "completed_at": data.get("completed_at"),
                "evidence": str(run)
            }

        except (OSError, ValueError):
            continue

    return None

def main():
    recovery = generate_report()
    integrity = verify()

    queue_path = MEM / "TASK_QUEUE.json"
    counts = Counter()

    try:
        if queue_path.is_symlink():
            raise ValueError("Unsafe task queue")

        queue = json.loads(
            queue_path.read_text(encoding="utf-8")
        )

        counts.update(
            task.get("status", "UNKNOWN")
            for task in queue.get("tasks", [])
            if isinstance(task, dict)
        )

    except (OSError, ValueError, TypeError):
        counts["UNAVAILABLE"] = 1

    changes = recovery.get(
        "changes_since_checkpoint"
    )

    result = {
        "project": "PMCM",
        "phase": recovery["authorized_phase"],
        "development_status": recovery[
            "development_status"
        ],
        "current_task": recovery["current_task_id"],
        "git_branch": recovery["git"]["branch"],
        "git_head": recovery["git"]["head"],
        "checkpoint": recovery["latest_checkpoint"],
        "integrity": integrity["status"],
        "requirements": recovery[
            "requirements_integrity"
        ]["status"],
        "interrupted_operation": recovery[
            "interrupted_operation"
        ],
        "task_counts": dict(counts),
        "file_changes": {
            key: len(value)
            for key, value in changes.items()
        } if changes is not None else None,
        "latest_test": latest_test(),
        "ready_tasks": recovery["ready_tasks"][:5],
        "next_actions": recovery["next_actions"][:5],
        "warnings": recovery["warnings"],
        "integrity_errors": integrity["errors"]
    }

    print(json.dumps(
        result,
        indent=2,
        ensure_ascii=False
    ))

if __name__ == "__main__":
    main()
