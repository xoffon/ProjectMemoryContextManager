#!/usr/bin/env python3

import argparse
import hashlib
import json
import sys

from checkpoint import (
    ROOT,
    MEM,
    CHECKPOINTS,
    json_bytes,
    inspect_file,
)

REQUIRED_FILES = [
    "PROJECT_IDENTITY.json",
    "ENVIRONMENT.json",
    "RECOVERY_STATE.json",
    "ACTIVE_OPERATION.json",
    "TASK_QUEUE.json",
    "REQUIREMENTS_MATRIX.json",
    "FILE_MANIFEST.json",
    "DEVELOPMENT_POLICY.json",
    "DEVELOPMENT_EVENTS.jsonl",
    "PROJECT_OVERVIEW.md",
    "CURRENT_STATE.md",
    "ARCHITECTURE_DECISIONS.md",
    "IMPLEMENTATION_PROGRESS.md",
    "COMPLETED_TASKS.md",
    "PENDING_TASKS.md",
    "KNOWN_ISSUES.md",
    "TEST_RESULTS.md",
    "NEXT_ACTIONS.md",
    "SESSION_HANDOFF.md",
    "CONTEXT_POLICY.md",
]

def verify():
    from dev_state import locked
    with locked(MEM):
        return _verify()


def _verify():
    errors = []
    warnings = []
    valid_checkpoints = 0

    if MEM.is_symlink() or CHECKPOINTS.is_symlink():
        raise RuntimeError("Unsafe memory directory")

    from dev_state import pending
    if pending(MEM):
        errors.append("Development state transaction is incomplete. Run scripts/dev_state.py reconcile.")

    documents = {}

    for name in REQUIRED_FILES:
        path = MEM / name

        if path.is_symlink() or not path.is_file():
            errors.append(f"Missing or unsafe: {name}")
            continue

        if name.endswith(".json"):
            try:
                data = json.loads(
                    path.read_text(encoding="utf-8")
                )

                if not isinstance(data, dict):
                    raise ValueError("Expected object")

                if data.get("schema_version") != 1:
                    raise ValueError("Invalid schema version")

                documents[name] = data

            except (OSError, ValueError) as exc:
                errors.append(f"{name}: {exc}")

        elif name.endswith(".jsonl"):
            try:
                with path.open(encoding="utf-8") as f:
                    for number, line in enumerate(f, 1):
                        if line.strip():
                            data = json.loads(line)

                            if not isinstance(data, dict):
                                raise ValueError(
                                    f"Invalid event at line {number}"
                                )

            except (OSError, ValueError) as exc:
                errors.append(f"{name}: {exc}")

    identity = documents.get(
        "PROJECT_IDENTITY.json", {}
    )

    project_id = identity.get("project_id")

    if not project_id:
        errors.append("Project identity missing")

    for name in (
        "RECOVERY_STATE.json",
        "TASK_QUEUE.json",
        "REQUIREMENTS_MATRIX.json"
    ):
        if documents.get(name, {}).get(
            "project_id"
        ) != project_id:
            errors.append(
                f"Project identity mismatch: {name}"
            )

    policy = documents.get(
        "DEVELOPMENT_POLICY.json", {}
    )

    expected_policy = {
        "allow_existing_file_deletion": False,
        "allow_automatic_push": False,
        "allow_git_history_rewrite": False,
        "allow_unrelated_project_modification": False,
    }

    scope = (policy.get("authorized_phase"), policy.get("phase_2_authorized"),
             policy.get("authorized_stage"), policy.get("authorized_integration"))
    if scope not in ((1, False, None, None), (2, True, "2.1", "opencode")):
        errors.append("Invalid development authorization scope.")
    if scope[0] == 2:
        try:
            scoped = MEM / "PHASE_2_1_REQUIREMENTS.json"
            if scoped.is_symlink():
                raise ValueError("Symbolic link")
            registry = json.loads(scoped.read_text(encoding="utf-8"))
            if registry["stage"] != "2.1" or registry["phase"] != 2 or registry["project_id"] != project_id:
                raise ValueError("Stage or identity mismatch")
            ids = [row["id"] for row in registry["requirements"]]
            if not ids or len(ids) != len(set(ids)) or any(not name.startswith("OC-") for name in ids):
                raise ValueError("Invalid or duplicate OpenCode requirement IDs")
        except (OSError, ValueError, KeyError, TypeError):
            errors.append("Missing or invalid Phase 2.1 requirements registry.")

    for key, expected in expected_policy.items():
        if policy.get(key) != expected:
            errors.append(f"Policy violation: {key}")

    matrix = documents.get(
        "REQUIREMENTS_MATRIX.json", {}
    )

    master = inspect_file(
        ".project-memory/MASTER_REQUIREMENTS.md"
    )

    expected_hash = matrix.get("source_sha256")

    if (
        master.get("status") == "MISSING"
        and not expected_hash
    ):
        warnings.append(
            "Master requirements not imported"
        )

    elif (
        master.get("status") != "OK"
        or not expected_hash
        or master.get("sha256") != expected_hash
    ):
        errors.append(
            "Master requirements integrity failure"
        )

    if expected_hash and master.get("status") == "OK" and master.get("sha256") == expected_hash:
        import re
        source = (MEM / "MASTER_REQUIREMENTS.md").read_text(encoding="utf-8").splitlines()
        baseline = [(index, line) for index, line in enumerate(source, 1) if re.match(r"REQ-\d{3}: ", line)]
        registered = [(item.get("source_line"), f"{item.get('requirement_id')}: {item.get('title')}")
                      for item in matrix.get("requirements", []) if isinstance(item, dict)]
        if registered != baseline or len(registered) != 200:
            errors.append("Registered requirement IDs, titles or source lines differ from the baseline.")

    checkpoint_ids = set()
    checkpoint_records = []

    for path in sorted(CHECKPOINTS.glob("*.json")):
        try:
            if path.is_symlink():
                raise ValueError("Symlink excluded")

            data = json.loads(
                path.read_text(encoding="utf-8")
            )

            actual = hashlib.sha256(
                json_bytes(data["snapshot"])
            ).hexdigest()

            if actual != data["fingerprint"]:
                raise ValueError("Fingerprint mismatch")

            if data["checkpoint_id"] != path.stem:
                raise ValueError("Checkpoint ID mismatch")

            checkpoint_ids.add(data["checkpoint_id"])
            checkpoint_records.append(data)
            valid_checkpoints += 1

        except (OSError, ValueError, KeyError, TypeError) as exc:
            errors.append(f"{path.name}: {exc}")

    for data in checkpoint_records:
        previous = data.get("previous_checkpoint_id")

        if previous and previous not in checkpoint_ids:
            errors.append(
                "Missing previous checkpoint: " + previous
            )

    if not valid_checkpoints:
        warnings.append("No valid checkpoints")

    return {
        "status": (
            "FAILED" if errors else
            "PASS_WITH_WARNINGS" if warnings else
            "PASSED"
        ),
        "required_memory_files": len(REQUIRED_FILES),
        "valid_checkpoints": valid_checkpoints,
        "errors": errors,
        "warnings": warnings,
        "source_files_modified": False
    }

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--strict", action="store_true"
    )
    args = parser.parse_args()

    result = verify()

    print(json.dumps(
        result,
        indent=2,
        ensure_ascii=False
    ))

    if result["errors"]:
        sys.exit(1)

    if args.strict and result["warnings"]:
        sys.exit(2)

if __name__ == "__main__":
    main()
