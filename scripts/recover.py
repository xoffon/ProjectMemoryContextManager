#!/usr/bin/env python3

import argparse
import json
from pathlib import Path

from dev_state import locked, operation_health, pending

from checkpoint import (
    ROOT,
    MEM,
    collect_snapshot,
    latest_valid_checkpoint,
    inspect_file,
    utc_now,
)

COMPLETED_STATUSES = {
    "COMPLETED",
    "VERIFIED",
    "DONE",
}

READY_STATUSES = {
    "PENDING",
    "READY",
    "NOT_STARTED",
    "IN_PROGRESS",
}

def load_state(name, checkpoint, *, checkpoint_only=False):
    path = MEM / name

    try:
        if checkpoint_only or path.is_symlink():
            raise ValueError("Symlink excluded")

        data = json.loads(
            path.read_text(encoding="utf-8")
        )

        if not isinstance(data, dict):
            raise ValueError("Expected JSON object")

        if data.get("schema_version") != 1:
            raise ValueError("Unsupported schema")

        return data, "CURRENT"

    except (OSError, ValueError):
        if checkpoint:
            record = (
                checkpoint["snapshot"]
                .get("development_state", {})
                .get(name, {})
            )

            data = record.get("data")

            if (
                record.get("status") == "OK"
                and isinstance(data, dict)
                and data.get("schema_version") == 1
            ):
                return data, "CHECKPOINT_FALLBACK"

        return {}, "UNAVAILABLE"

def compare_manifests(previous, current):
    old_names = set(previous)
    new_names = set(current)

    return {
        "new_files": sorted(new_names - old_names),
        "missing_files": sorted(
            (old_names - new_names)
            | {
                name for name in new_names
                if current[name].get("status") == "MISSING"
            }
        ),
        "changed_files": sorted(
            name
            for name in old_names & new_names
            if previous[name] != current[name]
            and current[name].get("status") == "OK"
        ),
        "unverified_files": sorted(
            name
            for name, record in current.items()
            if record.get("status") != "OK"
        )
    }

def requirements_integrity(matrix):
    master = inspect_file(
        ".project-memory/MASTER_REQUIREMENTS.md"
    )

    expected = matrix.get("source_sha256")

    if master.get("status") == "MISSING":
        return {
            "status": "NOT_IMPORTED"
            if not expected else "MISSING",
            "expected_sha256": expected
        }

    if master.get("status") != "OK":
        return {
            "status": "UNVERIFIABLE",
            "details": master
        }

    actual = master.get("sha256")

    if not expected:
        status = "BASELINE_NOT_REGISTERED"
    elif expected == actual:
        status = "VALID"
    else:
        status = "HASH_MISMATCH"

    return {
        "status": status,
        "expected_sha256": expected,
        "actual_sha256": actual
    }

def find_ready_tasks(queue, phase=1, stage=None):
    tasks = queue.get("tasks", [])

    if not isinstance(tasks, list):
        return []

    tasks = [
        task for task in tasks
        if isinstance(task, dict)
        and task.get("task_id")
    ]

    completed = {
        task["task_id"]
        for task in tasks
        if task.get("status") in COMPLETED_STATUSES
    }

    ready = []

    for task in tasks:
        if task.get("status") not in READY_STATUSES:
            continue

        if task.get("phase", 1) != phase or (phase == 2 and task.get("stage") != stage):
            continue

        dependencies = task.get("dependencies", [])

        if not isinstance(dependencies, list):
            continue

        if not all(
            isinstance(dep, str)
            for dep in dependencies
        ):
            continue

        if not set(dependencies).issubset(completed):
            continue

        ready.append({
            "task_id": task["task_id"],
            "title": task.get("title"),
            "status": task.get("status"),
            "priority": task.get("priority"),
            "dependencies": dependencies
        })

    return ready

def generate_report():
    with locked(MEM):
        return _generate_report()


def _generate_report():
    checkpoint = latest_valid_checkpoint()
    current = collect_snapshot()
    interrupted_batch = pending(MEM) is not None

    recovery, recovery_source = load_state(
        "RECOVERY_STATE.json", checkpoint, checkpoint_only=interrupted_batch
    )

    operation, operation_source = load_state(
        "ACTIVE_OPERATION.json", checkpoint, checkpoint_only=interrupted_batch
    )

    queue, queue_source = load_state(
        "TASK_QUEUE.json", checkpoint, checkpoint_only=interrupted_batch
    )

    matrix, matrix_source = load_state(
        "REQUIREMENTS_MATRIX.json", checkpoint, checkpoint_only=interrupted_batch
    )

    policy, policy_source = load_state("DEVELOPMENT_POLICY.json", checkpoint, checkpoint_only=interrupted_batch)
    scope = (policy.get("authorized_phase"), policy.get("phase_2_authorized"),
             policy.get("authorized_stage"), policy.get("authorized_integration"))
    phase, stage = (2, "2.1") if scope == (2, True, "2.1", "opencode") else (1, None)
    warnings = []

    if checkpoint:
        previous = checkpoint["snapshot"]["manifest"]

        changes = compare_manifests(
            previous,
            current["manifest"]
        )
    else:
        changes = None
        warnings.append("No valid checkpoint found.")

    for name, source in {
        "Recovery state": recovery_source,
        "Active operation": operation_source,
        "Task queue": queue_source,
        "Requirements matrix": matrix_source
    }.items():
        if source != "CURRENT":
            warnings.append(f"{name}: {source}")

    health = operation_health(operation)
    interrupted = health == "EXPIRED"
    if interrupted:
        warnings.append("The development operation lease expired. Reconcile it before resuming.")
    if health == "UNCONFIRMED":
        warnings.append("The recorded operation has no verifiable lease.")
    if interrupted_batch:
        warnings.append("A development-state batch is incomplete. Run scripts/dev_state.py reconcile.")
    integrity = requirements_integrity(matrix)

    if integrity["status"] != "VALID":
        warnings.append(
            "Requirements integrity: "
            + integrity["status"]
        )

    if recovery.get("authorized_phase") != phase or policy_source == "UNAVAILABLE":
        warnings.append(
            "Authorized phase requires inspection."
        )

    if changes and any(changes.values()):
        warnings.append(
            "Repository differs from latest checkpoint."
        )

    ready_tasks = [] if interrupted_batch else find_ready_tasks(queue, phase, stage)

    return {
        "schema_version": 1,
        "generated_at": utc_now(),
        "project_root": str(ROOT),
        "mode": "READ_ONLY_RECOVERY_ANALYSIS",
        "authorized_phase": phase,
        "authorized_stage": stage,
        "phase_2_authorized": phase == 2,
        "latest_checkpoint": {
            "checkpoint_id": checkpoint["checkpoint_id"],
            "created_at": checkpoint["created_at"],
            "verification_status": (
                checkpoint["verification_status"]
            )
        } if checkpoint else None,
        "git": current["git"],
        "changes_since_checkpoint": changes,
        "state_sources": {
            "recovery": recovery_source,
            "operation": operation_source,
            "task_queue": queue_source,
            "requirements": matrix_source
        },
        "development_status": recovery.get(
            "development_status"
        ),
        "current_objective": recovery.get(
            "current_objective"
        ),
        "current_task_id": recovery.get(
            "current_task_id"
        ),
        "last_verified_git_commit": recovery.get(
            "last_verified_git_commit"
        ),
        "last_verified_checkpoint": recovery.get(
            "last_verified_checkpoint"
        ),
        "active_operation": operation,
        "interrupted_operation": interrupted,
        "operation_health": health,
        "state_transaction_pending": interrupted_batch,
        "requirements_integrity": integrity,
        "ready_tasks": ready_tasks,
        "next_actions": recovery.get(
            "next_actions", []
        ),
        "warnings": warnings,
        "automatic_source_restoration": False
    }

def print_summary(report):
    print("=== PMCM RECOVERY REPORT ===")
    print("Project:", report["project_root"])
    print("Authorized phase:", report["authorized_phase"])
    print("Development:", report["development_status"])
    print("Objective:", report["current_objective"])
    print("Current task:", report["current_task_id"])
    print("Git branch:", report["git"]["branch"])
    print("Git HEAD:", report["git"]["head"])

    checkpoint = report["latest_checkpoint"]

    print(
        "Latest checkpoint:",
        checkpoint["checkpoint_id"]
        if checkpoint else "NONE"
    )

    print(
        "Requirements:",
        report["requirements_integrity"]["status"]
    )

    print(
        "Interrupted operation:",
        report["interrupted_operation"]
    )

    print("\n=== FILE CHANGES ===")

    changes = report["changes_since_checkpoint"]

    if changes is None:
        print("No checkpoint baseline available.")
    else:
        for category, files in changes.items():
            print(f"{category}: {len(files)}")

            for name in files[:20]:
                print("  -", name)

            if len(files) > 20:
                print("  ... use --json for full list")

    print("\n=== STATE SOURCES ===")

    for name, source in report["state_sources"].items():
        print(f"{name}: {source}")

    print("\n=== READY TASKS ===")

    for task in report["ready_tasks"][:10]:
        print(
            task["task_id"],
            task["status"],
            task["title"]
        )

    if not report["ready_tasks"]:
        print("No eligible tasks registered.")

    print("\n=== NEXT ACTIONS ===")

    for action in report["next_actions"]:
        print("-", action)

    print("\n=== WARNINGS ===")

    for warning in report["warnings"]:
        print("-", warning)

    if not report["warnings"]:
        print("None")

    print("\n=== RECOVERY ANALYSIS COMPLETE ===")
    print("No source files modified or restored.")

def main():
    parser = argparse.ArgumentParser(
        description="PMCM read-only recovery analysis"
    )

    parser.add_argument(
        "--json",
        action="store_true",
        help="Output complete machine-readable report"
    )

    args = parser.parse_args()
    report = generate_report()

    if args.json:
        print(json.dumps(
            report,
            indent=2,
            ensure_ascii=False
        ))
    else:
        print_summary(report)

if __name__ == "__main__":
    main()
