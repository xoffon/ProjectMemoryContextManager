"""Persist trusted local verification commands, outcomes and requirement links."""

import time

from .errors import PMCMError
from .processes import capture
from .projects import require_project
from .records import get_record, put_record, record_view
from .requirements import coverage
from .security import process_environment, redact, safe_command
from .tasks import string_list
from .util import checked_path, identifier, integer, text, timestamp


def evidence_output(value):
    cleaned = "".join(char if char.isprintable() or char in "\r\n\t" else "?"
                      for char in value.decode("utf-8", errors="replace"))
    return redact(cleaned)


class Verification:
    def __init__(self, store):
        self.store = store

    def run(self, selector, argv, *, task_id=None, requirement_ids=None, timeout=120, label="verification"):
        integer(timeout, "Timeout in seconds", 1, 3600)
        text(label, "Verification label", 128)
        if not isinstance(argv, (list, tuple)) or not 1 <= len(argv) <= 128:
            raise PMCMError("Supply a trusted command and its arguments.")
        argv = [text(arg, "Command argument", 4096, empty=i > 0) for i, arg in enumerate(argv)]
        linked = string_list(requirement_ids, "Requirement IDs")
        run_id = identifier()
        with self.store.transaction(write=True) as db:
            project = require_project(db, selector)
            project_id = project["id"]
            cwd = checked_path(project["root"])
            if task_id is not None:
                task = get_record(db, project_id, "task", task_id)
                linked = linked or task["metadata"]["requirements"]
                if not set(linked).issubset(task["metadata"]["requirements"]):
                    raise PMCMError("Verification requirements must belong to the selected task.")
            for req in linked:
                get_record(db, project_id, "requirement", req)
            details = {"status": "RUNNING", "command": safe_command(argv), "task_id": task_id,
                       "requirement_ids": linked, "started_at": timestamp(), "timeout_seconds": timeout}
            put_record(db, project_id, "verification", label, record_id=run_id, metadata=details)
        start = time.monotonic()
        try:
            result = capture(argv, cwd, timeout, process_environment())
        except (OSError, ValueError):
            result = {"status": "FAILED", "exit_code": None, "stdout": b"",
                      "stderr": b"Unable to start verification command.", "truncated": False}
        except KeyboardInterrupt:
            result = {"status": "INTERRUPTED", "exit_code": None, "stdout": b"",
                      "stderr": b"", "truncated": False}
        details.update(status=result["status"], exit_code=result["exit_code"],
                       completed_at=timestamp(), duration_seconds=round(time.monotonic() - start, 6),
                       stdout=evidence_output(result["stdout"]),
                       stderr=evidence_output(result["stderr"]),
                       truncated=result["truncated"])
        with self.store.transaction(write=True) as db:
            return put_record(db, project_id, "verification", label, record_id=run_id, metadata=details,
                              expected_revision=1)

    def report(self, selector):
        with self.store.transaction() as db:
            project_id = require_project(db, selector)["id"]
            runs = [record_view(row) for row in db.execute(
                """SELECT * FROM records WHERE project_id = ? AND kind = 'verification'
                   ORDER BY created_at DESC, id DESC LIMIT 100""", (project_id,)
            )]
            return {"runs": runs, "incomplete": [run["id"] for run in runs
                                                  if not run["metadata"].get("completed_at")],
                    "coverage": coverage(db, project_id)}
