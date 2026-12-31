"""Product-level observations, recovery analysis and portable handoff."""

from datetime import datetime, timedelta, timezone
import os
from pathlib import Path

from .context import Context
from .errors import Conflict, IntegrityError, PMCMError
from .git import inspect_git
from .imports import open_input, stream_hash
from .projects import Projects, require_project
from .records import get_record, put_record, record_view
from .security import excluded
from .tasks import next_task, ordered_tasks, task_graph
from .util import checked_path, integer, json_text, publish_text, sha256, text, timestamp

MAX_FILES = 1000
MAX_FILE = 16 * 1024 * 1024
MAX_BYTES = 128 * 1024 * 1024


def file_manifest(root):
    entries = {}
    warnings = set()
    used = 0
    examined = 0
    root = checked_path(root)
    if not root.is_dir():
        raise PMCMError("The registered root is not a directory.")

    def inaccessible(_error):
        warnings.add("One or more directories could not be read.")

    for directory, dirs, files in os.walk(root, followlinks=False, onerror=inaccessible):
        dirs[:] = sorted(name for name in dirs if not excluded(name)
                         and not (Path(directory) / name).is_symlink()
                         and not (Path(directory) / name).is_junction())
        examined += 1
        for name in sorted(files):
            if excluded(name):
                continue
            examined += 1
            path = Path(directory) / name
            relative = path.relative_to(root).as_posix()
            if len(relative.encode("utf-8", errors="replace")) > 256:
                warnings.add("Some paths exceed the checkpoint path limit.")
                continue
            if examined > MAX_FILES or used >= MAX_BYTES:
                warnings.add("Checkpoint scan resource limit reached.")
                return {"files": entries, "warnings": sorted(warnings)}
            if path.is_symlink() or path.is_junction():
                warnings.add("Symbolic links and junctions were skipped.")
                continue
            try:
                with open_input(path, min(MAX_FILE, MAX_BYTES - used)) as (_, stream, size):
                    used += size
                    entries[relative] = {"sha256": stream_hash(stream, size), "size": size}
            except (OSError, PMCMError, UnicodeError):
                warnings.add("Some files were inaccessible, nonregular, unstable or over the size limit.")
        if examined > MAX_FILES:
            warnings.add("Checkpoint scan resource limit reached.")
            break
    return {"files": entries, "warnings": sorted(warnings)}


def last_checkpoint(db, project_id):
    row = db.execute(
        """SELECT * FROM records WHERE project_id = ? AND kind = 'checkpoint'
           ORDER BY created_at DESC, id DESC LIMIT 1""", (project_id,)
    ).fetchone()
    return validate_checkpoint(record_view(row)) if row else None


def validate_checkpoint(record):
    data = record["metadata"]
    if data.get("schema_version") != 1 or sha256(json_text(data.get("snapshot")).encode()) != data.get("sha256"):
        raise IntegrityError("Checkpoint fingerprint or schema is invalid.")
    return record


def operation_health(record, now):
    lease = record["metadata"].get("lease") or {}
    try:
        expires = datetime.fromisoformat(lease["expires_at"])
        return "ACTIVE" if expires > now else "EXPIRED"
    except (KeyError, ValueError, TypeError):
        return "UNCONFIRMED"


def active_operations(db, project_id, now):
    records = [record_view(row) for row in db.execute(
        """SELECT * FROM records WHERE project_id = ? AND kind IN ('operation', 'verification')
           AND json_extract(metadata, '$.status') IN ('ACTIVE','RUNNING') ORDER BY kind, id""",
        (project_id,),
    )]
    return [record | {"activity": operation_health(record, now)} for record in records]


class Recovery:
    def __init__(self, store, *, clock=None):
        self.store = store
        self.clock = clock or (lambda: datetime.now(timezone.utc))

    def lease(self, owner, seconds):
        text(owner, "Operation owner", 128)
        integer(seconds, "Operation lease seconds", 1, 86_400)
        now = self.clock()
        return {"owner": owner, "heartbeat_at": now.isoformat(), "expires_at": (now + timedelta(seconds=seconds)).isoformat()}

    def configure(self, selector, interval_seconds):
        integer(interval_seconds, "Checkpoint interval seconds", 0, 604800)
        return Projects(self.store).configure(selector, "checkpoint", {"interval_seconds": interval_seconds})

    def operation(self, selector, title, *, task_id=None, session_id=None,
                  owner="local-operator", lease_seconds=900):
        text(title, "Operation title", 256)
        lease = self.lease(owner, lease_seconds)
        with self.store.transaction(write=True) as db:
            project_id = require_project(db, selector)["id"]
            if task_id:
                get_record(db, project_id, "task", task_id)
            if session_id:
                get_record(db, project_id, "session", session_id)
            return put_record(db, project_id, "operation", title, session_id=session_id,
                              metadata={"status": "ACTIVE", "task_id": task_id, "started_at": self.clock().isoformat(),
                                        "lease": lease})

    def heartbeat(self, selector, operation_id, *, owner="local-operator", lease_seconds=900):
        lease = self.lease(owner, lease_seconds)
        with self.store.transaction(write=True) as db:
            project_id = require_project(db, selector)["id"]
            original = get_record(db, project_id, "operation", operation_id)
            self.check_owner(original, owner)
            return put_record(db, project_id, "operation", original["title"], original["body"],
                              record_id=operation_id, session_id=original["session_id"],
                              metadata=original["metadata"] | {"lease": lease})

    @staticmethod
    def check_owner(operation, owner):
        if operation["metadata"]["status"] != "ACTIVE":
            raise Conflict("The operation is already closed.")
        existing = operation["metadata"].get("lease", {}).get("owner", "local-operator")
        if existing != owner:
            raise Conflict("The operation belongs to a different owner.")

    def finish_operation(self, selector, operation_id, outcome, *, owner="local-operator"):
        text(outcome, "Operation outcome", 8192)
        with self.store.transaction(write=True) as db:
            project_id = require_project(db, selector)["id"]
            original = get_record(db, project_id, "operation", operation_id)
            self.check_owner(original, owner)
            return put_record(db, project_id, "operation", original["title"], outcome, record_id=operation_id,
                              session_id=original["session_id"],
                              metadata=original["metadata"] | {"status": "CLOSED", "completed_at": timestamp()})

    def due(self, project, previous):
        interval = project["settings"].get("checkpoint", {}).get("interval_seconds", 0)
        if not interval:
            return {"status": "DISABLED"}
        if previous:
            age = (self.clock() - datetime.fromisoformat(previous["created_at"])).total_seconds()
            if age < interval:
                return {"status": "NOT_DUE", "id": previous["id"]}
        return None

    def checkpoint(self, selector, *, periodic=False):
        with self.store.transaction() as db:
            project = require_project(db, selector)
            if periodic and (early := self.due(project, last_checkpoint(db, project["id"]))):
                return early
        observation_started = timestamp()
        files = self.observe_files(project)
        with self.store.transaction(write=True) as db:
            current_project = require_project(db, project["id"])
            if current_project["root"] != project["root"]:
                raise Conflict("The project root changed during observation.")
            previous = last_checkpoint(db, project["id"])
            if periodic and (early := self.due(current_project, previous)):
                return early
            snapshot = self.observe(db, current_project, files)
            digest = sha256(json_text(snapshot).encode())
            if previous and previous["metadata"]["sha256"] == digest:
                return {"status": "UNCHANGED", "id": previous["id"], "checkpoint": previous}
            if previous and previous["created_at"] > observation_started:
                return {"status": "SUPERSEDED", "id": previous["id"], "checkpoint": previous}
            current = put_record(db, project["id"], "checkpoint", "Project checkpoint",
                                 metadata={"schema_version": 1, "sha256": digest, "snapshot": snapshot,
                                           "previous": previous["id"] if previous else None,
                                           "observation": "OBSERVED_ONLY", "source_backup": False})
            return {"status": "CREATED", "id": current["id"], "checkpoint": current}

    @staticmethod
    def observe_files(project):
        return {"manifest": file_manifest(project["root"]), "git": inspect_git(project["root"])}

    def observe(self, db, project, files):
        project_id = project["id"]
        tasks = [{"id": task["id"], "revision": task["revision"], "status": task["metadata"]["status"]}
                 for task in ordered_tasks(task_graph(db, project_id)) if task["metadata"]["status"] != "VERIFIED"]
        operations = [{"id": op["id"], "kind": op["kind"], "title": op["title"], "activity": op["activity"],
                       "owner": op["metadata"].get("lease", {}).get("owner")}
                      for op in active_operations(db, project_id, self.clock())]
        hashes = db.execute(
            """SELECT kind, id, digest FROM records WHERE project_id = ? AND kind <> 'checkpoint'
               ORDER BY kind, id""", (project_id,)
        )
        from hashlib import sha256 as stream_sha256
        digest = stream_sha256()
        for row in hashes:
            digest.update(json_text(list(row)).encode())
            digest.update(b"\n")
        return {**files, "operations": operations,
                "unfinished_tasks": tasks, "memory_sha256": digest.hexdigest(), "settings": project["settings"]}

    def history(self, selector):
        with self.store.transaction() as db:
            return [validate_checkpoint(record_view(row)) for row in db.execute(
                """SELECT * FROM records WHERE project_id = ? AND kind = 'checkpoint'
                   ORDER BY created_at DESC, id DESC LIMIT 100""", (require_project(db, selector)["id"],)
            )]

    def analyze(self, selector):
        with self.store.transaction() as db:
            project = require_project(db, selector)
        files = self.observe_files(project)
        with self.store.transaction() as db:
            return self.analysis(db, require_project(db, project["id"]), files)

    def analysis(self, db, project, files):
        previous = last_checkpoint(db, project["id"])
        graph = task_graph(db, project["id"])
        observed = self.observe(db, project, files)
        old = previous["metadata"]["snapshot"]["manifest"]["files"] if previous else {}
        current = observed["manifest"]["files"]
        changes = {"new": sorted(current.keys() - old.keys()), "missing": sorted(old.keys() - current.keys()),
                   "changed": sorted(name for name in old.keys() & current.keys() if old[name] != current[name])}
        actions = []
        activity = {status: [item for item in observed["operations"] if item["activity"] == status]
                    for status in ("ACTIVE", "EXPIRED", "UNCONFIRMED")}
        if activity["EXPIRED"]:
            actions.append("Reconcile expired operations and incomplete verification runs with the working tree.")
        if activity["UNCONFIRMED"]:
            actions.append("Review operations whose owner or heartbeat is unavailable.")
        if previous is None:
            actions.append("Create the first project checkpoint.")
        elif any(changes.values()):
            actions.append("Review file changes against the last observed checkpoint.")
        task = next_task(graph)
        if task:
            actions.append(f"Resume task {task['id']}: {task['title']}")
        blocked = [t["id"] for t in graph.values() if t["metadata"]["status"] in {"BLOCKED", "FAILED"}]
        if blocked:
            actions.append("Review the reasons recorded for blocked or failed tasks.")
        return {"checkpoint_id": previous["id"] if previous else None, "changes": changes,
                "changed_since_checkpoint": bool(previous and observed != previous["metadata"]["snapshot"]),
                "interrupted_operations": activity["EXPIRED"], "active_operations": activity["ACTIVE"],
                "unconfirmed_operations": activity["UNCONFIRMED"], "next_task": task, "blocked": blocked,
                "next_actions": actions, "git": observed["git"], "warnings": observed["manifest"]["warnings"]}


    def handoff(self, selector, destination=None, *, session_id=None):
        with self.store.transaction() as db:
            project = require_project(db, selector)
        files = self.observe_files(project)
        with self.store.transaction() as db:
            project = require_project(db, project["id"])
            analysis = self.analysis(db, project, files)
            context = Context(self.store).build(db, project, session_id=session_id, compact=True)
        package = {"schema_version": 1, "project": {"id": project["id"], "name": project["name"]},
                   "recovery": analysis, "context": context}
        if destination is not None:
            publish_text(destination, json_text(package) + "\n")
        return package
