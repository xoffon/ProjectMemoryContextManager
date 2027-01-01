"""Dependency scheduling and explicit acceptance of task evidence."""

from .errors import Conflict, PMCMError
from .projects import require_project
from .records import get_record, put_record, record_view
from .util import integer, scoped_path, text

TRANSITIONS = {
    "PENDING": {"IN_PROGRESS", "BLOCKED"},
    "IN_PROGRESS": {"COMPLETED", "BLOCKED", "FAILED"},
    "BLOCKED": {"PENDING", "IN_PROGRESS"},
    "FAILED": {"PENDING", "IN_PROGRESS"},
    "COMPLETED": {"IN_PROGRESS", "VERIFIED"},
    "VERIFIED": set(),
}


def string_list(values, name, *, maximum=100, size=128, required=False):
    if values is None and not required:
        return []
    if not isinstance(values, (list, tuple)) or len(values) > maximum or (required and not values):
        raise PMCMError(f"{name} must be a list with {'1' if required else '0'}–{maximum} entries.")
    return list(dict.fromkeys(text(value, name, size) for value in values))


def task_graph(db, project_id):
    return {row["id"]: record_view(row) for row in db.execute(
        "SELECT * FROM records WHERE project_id = ? AND kind = 'task' ORDER BY id", (project_id,)
    )}


def eligible(task, graph):
    return all(graph[dep]["metadata"]["status"] == "VERIFIED" for dep in task["metadata"]["dependencies"])


def ordered_tasks(graph):
    return sorted(graph.values(), key=lambda task: (task["metadata"]["priority"], task["id"]))


def next_task(graph):
    tasks = ordered_tasks(graph)
    for status in ("IN_PROGRESS", "PENDING"):
        for task in tasks:
            if task["metadata"]["status"] == status and eligible(task, graph):
                return task
    return None


def check_dependencies(graph, task_id, dependencies):
    pending = list(dependencies)
    seen = set()
    while pending:
        dep = pending.pop()
        if dep == task_id:
            raise Conflict("Task dependencies would form a cycle.")
        if dep not in graph:
            raise PMCMError("Every dependency must identify a task in the selected project.")
        if dep not in seen:
            seen.add(dep)
            pending.extend(graph[dep]["metadata"]["dependencies"])


def run_covers(run, requirement):
    req_id = requirement["id"]
    if req_id not in run.get("requirement_ids", []):
        return False
    revisions = run.get("requirement_revisions")
    if revisions is not None:
        return revisions.get(req_id) == requirement["revision"]
    # Old evidence has no revision map. An earlier command cannot verify a later amendment.
    return bool(run.get("started_at") and run["started_at"] >= requirement["created_at"])


def accepted_requirement(db, project_id, task, requirement):
    data = task["metadata"]
    if data["status"] != "VERIFIED" or not data.get("evidence"):
        return False
    versions = data.get("accepted_requirements")
    if versions is not None and versions.get(requirement["id"]) != requirement["revision"]:
        return False
    for run_id in data["evidence"]:
        run = get_record(db, project_id, "verification", run_id)["metadata"]
        if (run.get("task_id") == task["id"] and run.get("status") == "PASSED" and run.get("exit_code") == 0
                and run.get("completed_at") and run_covers(run, requirement)):
            return True
    return False


class Tasks:
    def __init__(self, store):
        self.store = store

    def create(self, selector, title, criteria, *, body="", requirements=None, dependencies=None, priority=100):
        criteria = string_list(criteria, "Acceptance criteria", size=8192, required=True)
        requirements = string_list(requirements, "Requirement IDs")
        dependencies = string_list(dependencies, "Dependency IDs")
        integer(priority, "Priority", 0, 10000)
        with self.store.transaction(write=True) as db:
            project_id = require_project(db, selector)["id"]
            for req_id in requirements:
                get_record(db, project_id, "requirement", req_id)
            check_dependencies(task_graph(db, project_id), None, dependencies)
            return put_record(db, project_id, "task", title, body, metadata={
                "criteria": criteria, "requirements": requirements, "dependencies": dependencies,
                "priority": priority, "status": "PENDING", "progress": 0, "evidence": [],
                "implementation": [], "reason": None,
            })

    def dependencies(self, selector, task_id, values):
        values = string_list(values, "Dependency IDs")
        with self.store.transaction(write=True) as db:
            project_id = require_project(db, selector)["id"]
            graph = task_graph(db, project_id)
            task = get_record(db, project_id, "task", task_id)
            if task["metadata"]["status"] not in ("PENDING", "BLOCKED", "FAILED"):
                raise Conflict("Dependencies can only be edited for pending, blocked or failed tasks.")
            check_dependencies(graph, task_id, values)
            return put_record(db, project_id, "task", task["title"], task["body"], record_id=task_id,
                              metadata=task["metadata"] | {"dependencies": values}, session_id=task["session_id"])

    def update(self, selector, task_id, status, *, reason=None, progress=None, evidence=None,
               implementation=None, session_id=None):
        with self.store.transaction(write=True) as db:
            project = require_project(db, selector)
            project_id = project["id"]
            task = get_record(db, project_id, "task", task_id)
            data = task["metadata"].copy()
            current = data["status"]
            if status != current and status not in TRANSITIONS[current]:
                raise Conflict(f"Cannot change task status from {current} to {status}.")
            if status in {"IN_PROGRESS", "VERIFIED"} and not eligible(task, task_graph(db, project_id)):
                raise Conflict("The task has unverified dependencies.")
            if reason is not None or status in {"BLOCKED", "FAILED", "VERIFIED"}:
                text(reason, "Status reason", 8192)
            if progress is not None:
                integer(progress, "Progress", 0, 100)
                data["progress"] = progress
            if status in {"COMPLETED", "VERIFIED"}:
                data["progress"] = 100
            if session_id is not None:
                session = get_record(db, project_id, "session", session_id)
                if session["metadata"]["status"] != "ACTIVE":
                    raise Conflict("Choose an active session when associating a task.")
            if implementation is not None:
                data["implementation"] = string_list(implementation, "Implementation paths", size=2048)
                for name in data["implementation"]:
                    if not scoped_path(project["root"], name).is_file():
                        raise PMCMError("Implementation paths must identify project files.")
            if evidence is not None:
                data["evidence"] = string_list(evidence, "Verification evidence IDs")
                for run_id in data["evidence"]:
                    run = get_record(db, project_id, "verification", run_id)
                    if run["metadata"].get("task_id") != task_id:
                        raise PMCMError("Evidence must belong to this task.")
            if status == "VERIFIED":
                if not data["evidence"] or not data["implementation"]:
                    raise Conflict("Accepting a task requires successful evidence and implementation paths.")
                requirements = {req: get_record(db, project_id, "requirement", req)
                                for req in data["requirements"]}
                covered = set()
                for run_id in data["evidence"]:
                    result = get_record(db, project_id, "verification", run_id)["metadata"]
                    if result.get("status") != "PASSED" or result.get("exit_code") != 0 or not result.get("completed_at"):
                        raise Conflict("All selected verification runs must be complete and passed.")
                    if result.get("task_id") != task_id:
                        raise Conflict("All selected evidence must belong to this task.")
                    covered.update(req for req, record in requirements.items() if run_covers(result, record))
                if not set(data["requirements"]).issubset(covered):
                    raise Conflict("Verification evidence must cover the current revision of all linked requirements.")
                data["accepted_requirements"] = {req: value["revision"] for req, value in requirements.items()}
            if status in {"COMPLETED", "VERIFIED"}:
                from .git import inspect_git
                data["git_commit"] = inspect_git(project["root"]).get("commit")
            data.update(status=status, reason=reason)
            return put_record(db, project_id, "task", task["title"], task["body"], record_id=task_id,
                              metadata=data, session_id=session_id or task["session_id"])

    def list(self, selector, *, limit=None, offset=0):
        with self.store.transaction() as db:
            graph = task_graph(db, require_project(db, selector)["id"])
            return [task | {"eligible": task["metadata"]["status"] in {"PENDING", "IN_PROGRESS"}
                            and eligible(task, graph)} for task in ordered_tasks(graph)[offset:offset + limit if limit is not None else None]]

    def next(self, selector):
        with self.store.transaction() as db:
            return next_task(task_graph(db, require_project(db, selector)["id"]))
