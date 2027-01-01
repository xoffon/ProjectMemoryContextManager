"""Project-local synchronization of development memory as sourced observations."""

from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass
import json
from pathlib import Path
import os

from .errors import Conflict, IntegrityError, LimitExceeded, PMCMError
from .imports import get_original, open_input, open_regular, original_by_digest
from .projects import Projects, require_project
from .records import MAX_BODY, put_record, record_digest, record_view
from .requirements import MAX_SOURCE, parse_requirements
from .security import excluded, redact, safe_command
from .store import append_event
from .util import identifier, integer, json_text, scoped_path, sha256, text, timestamp

FOLDER = ".project-memory"
MAX_FILE = 8 * 1024 * 1024
MAX_TOTAL = 96 * 1024 * 1024
MAX_FILES = 1200
MAX_ITEMS = 20_000
ROOT_KINDS = {
    "PROJECT_OVERVIEW.md": "overview", "CURRENT_STATE.md": "current_state",
    "ARCHITECTURE_DECISIONS.md": "decision", "IMPLEMENTATION_PROGRESS.md": "progress",
    "COMPLETED_TASKS.md": "source_task_summary", "PENDING_TASKS.md": "source_task_summary",
    "KNOWN_ISSUES.md": "issue", "TEST_RESULTS.md": "source_verification",
    "NEXT_ACTIONS.md": "next_action", "SESSION_HANDOFF.md": "handoff",
    "CONTEXT_POLICY.md": "source_policy", "RECOVERY_STATE.json": "source_recovery",
    "ACTIVE_OPERATION.json": "source_operation", "PROJECT_IDENTITY.json": "source_project",
    "DEVELOPMENT_POLICY.json": "source_policy", "ENVIRONMENT.json": "source_environment",
    "FILE_MANIFEST.json": "source_manifest", "PHASE_1_1_AUDIT.json": "source_audit",
}
DIRECTORIES = {"archives", "checkpoints", "decisions", "requirements", "sessions", "recovery-history"}
SUFFIXES = {".md", ".markdown", ".json", ".jsonl", ".txt"}


@dataclass(frozen=True)
class Source:
    path: str
    digest: str
    raw: bytes


@dataclass(frozen=True)
class Entry:
    key: str
    source: str
    filename: str
    kind: str
    title: str
    body: str
    data: dict

    @property
    def id(self):
        return "sync-" + sha256(self.key.encode())[:32]

    @property
    def signature(self):
        return sha256(json_text([self.source, self.kind, self.title, self.body, self.data]).encode())


def bounded_text(value, limit=MAX_BODY):
    safe = redact(value.replace("\x00", "\ufffd"))
    encoded = safe.encode("utf-8", errors="replace")
    if len(encoded) <= limit:
        return safe
    return encoded[:limit - 32].decode("utf-8", errors="ignore") + "\n[Preview truncated]\n"


def source_files(root):
    folder = scoped_path(root, FOLDER)
    if not folder.is_dir():
        raise PMCMError("The registered root has no .project-memory directory.")

    def walk(path, depth):
        if not depth:
            return
        for child in sorted(path.iterdir(), key=lambda p: p.name):
            if child.name.startswith(".") or excluded(child.name):
                continue
            if child.is_symlink() or child.is_junction():
                yield child
            elif child.is_dir():
                yield from walk(child, depth - 1)
            elif child.suffix.lower() in SUFFIXES:
                yield child

    for path in sorted(folder.iterdir(), key=lambda p: p.name):
        if path.name.startswith(".") or (path.is_file() and excluded(path.name)):
            continue
        if path.name in DIRECTORIES and path.is_dir() and not path.is_symlink() and not path.is_junction():
            yield from walk(path, 4)
        elif path.name == "test-evidence" and path.is_dir() and not path.is_symlink() and not path.is_junction():
            for run in sorted(path.iterdir(), key=lambda p: p.name):
                if run.is_symlink() or run.is_junction():
                    yield run
                elif run.is_dir():
                    result = run / "RESULT.json"
                    started = run / "STARTED.json"
                    if result.exists() or result.is_symlink():
                        yield result
                    elif started.exists() or started.is_symlink():
                        yield started
        elif path.suffix.lower() in SUFFIXES or path.name in DIRECTORIES | {"test-evidence"}:
            yield path
    supervisor = folder / "logs" / "supervisor.jsonl"
    if supervisor.is_file() or supervisor.is_symlink():
        yield supervisor


def load_sources(root, limits):
    sources, skipped = {}, []
    total = 0
    for index, path in enumerate(source_files(root), 1):
        if index > limits.get("max_files", MAX_FILES):
            raise LimitExceeded("Project memory exceeds the synchronization file count limit.")
        relative = path.relative_to(root).as_posix()
        if path.is_symlink() or path.is_junction():
            skipped.append({"source": relative, "reason": "Link excluded"})
            continue
        try:
            with open_input(scoped_path(root, relative), MAX_FILE) as (_, stream, size):
                if total + size > limits.get("max_total_bytes", MAX_TOTAL):
                    raise LimitExceeded("Project memory exceeds the synchronization size limit.")
                before = os.fstat(stream.fileno())
                data = stream.read(size + 1)
                after = os.fstat(stream.fileno())
                if len(data) != size or (before.st_mtime_ns, before.st_size) != (after.st_mtime_ns, after.st_size):
                    raise Conflict("A source changed during the scan. Retry synchronization.")
        except LimitExceeded:
            raise
        except OSError as exc:
            raise Conflict("A project memory source became unavailable during the scan.") from exc
        total += size
        sources[relative] = Source(relative, sha256(data), data)
    return sources, skipped


def decoded(source):
    try:
        return source.raw.decode("utf-8-sig")
    except UnicodeError as exc:
        raise IntegrityError(f"{source.path} is not valid UTF-8.") from exc


def object_value(source):
    try:
        value = json.loads(decoded(source))
        if not isinstance(value, dict):
            raise ValueError("expected object")
        return value
    except (ValueError, RecursionError) as exc:
        raise IntegrityError(f"{source.path} does not contain a valid JSON object.") from exc


def subset(value, keys):
    return {key: value[key] for key in keys if key in value}


def safe_details(value):
    return bounded_text(json_text(value), 40_000)


def safe_fields(value):
    def clean(item, depth):
        if depth > 6:
            return "[Depth limit]"
        if isinstance(item, str):
            return bounded_text(item, 2048)
        if isinstance(item, list):
            return [clean(individual, depth + 1) for individual in item[:2000]]
        if isinstance(item, dict):
            return {bounded_text(key, 256): clean(val, depth + 1) for key, val in list(item.items())[:100]}
        return item
    return clean(value, 0)


def entry(source, kind, title, body, data=None, *, part=""):
    key = f"{source.path}#{part}" if part else source.path
    return Entry(key, key, source.path, kind, bounded_text(title, 512), bounded_text(body), data or {})


def validate_claim(item, *, list_fields):
    if "status" in item:
        text(item["status"], "Source status", 64)
    for key in list_fields:
        if key in item and (not isinstance(item[key], list) or not all(isinstance(val, str) for val in item[key])):
            raise IntegrityError(f"Source {key} must be a list of strings.")
    if "verification_evidence" in item and not isinstance(item["verification_evidence"], list):
        raise IntegrityError("Source verification evidence must be a list.")


def matrix_entries(source, baseline, requirement_ids):
    value = object_value(source)
    if not baseline or value.get("source_sha256") != baseline.digest:
        raise IntegrityError("Requirements matrix fingerprint does not match the project memory baseline.")
    items = value.get("requirements")
    if not isinstance(items, list):
        raise IntegrityError("The requirements matrix must contain a requirements list.")
    seen = set()
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get("requirement_id"), str):
            raise IntegrityError("Invalid requirement matrix item.")
        req_id = item["requirement_id"]
        if req_id in seen or req_id not in requirement_ids:
            raise IntegrityError("The requirements matrix contains a duplicate or missing baseline ID.")
        seen.add(req_id)
        validate_claim(item, list_fields=("task_ids", "acceptance_criteria", "implementation_files"))
        data = safe_fields(subset(item, ("requirement_id", "task_ids", "source_line",
                                                    "status", "acceptance_criteria", "implementation_files")))
        data["evidence_count"] = len(item.get("verification_evidence", []))
        yield entry(source, "requirement_claim", req_id + " source status", str(data.get("status", "UNKNOWN")),
                    data, part=req_id)


def queue_entries(source):
    items = object_value(source).get("tasks")
    if not isinstance(items, list):
        raise IntegrityError("The task queue must contain a tasks list.")
    seen = set()
    for item in items:
        if (not isinstance(item, dict) or not isinstance(item.get("task_id"), str)
                or not 0 < len(item["task_id"]) <= 128 or item["task_id"] in seen):
            raise IntegrityError("A source task ID is missing, invalid or repeated.")
        seen.add(item["task_id"])
        validate_claim(item, list_fields=("dependencies", "requirement_ids", "acceptance_criteria", "implementation_files"))
        if "priority" in item:
            integer(item["priority"], "Source task priority", 0, 10_000)
        data = safe_fields(subset(item, ("task_id", "status", "priority", "dependencies", "requirement_ids",
                                                    "acceptance_criteria", "implementation_files", "stage")))
        data["evidence_count"] = len(item.get("verification_evidence", []))
        title = item.get("title") or item["task_id"]
        if not isinstance(title, str):
            raise IntegrityError("A source task title must be text.")
        yield entry(source, "source_task", title, safe_details(data), data, part=item["task_id"])


def event_entries(source, kind):
    seen = Counter()
    for number, line in enumerate(decoded(source).splitlines(), 1):
        if not line.strip():
            continue
        try:
            value = json.loads(line)
            if not isinstance(value, dict):
                raise ValueError("expected object")
            signature = sha256(json_text(value).encode())[:32]
        except (ValueError, TypeError, RecursionError, PMCMError) as exc:
            raise IntegrityError(f"Invalid JSONL in {source.path} at line {number}.") from exc
        seen[signature] += 1
        part = f"{signature}-{seen[signature]}"
        body = safe_details(value)
        title = str(value.get("event_type") or value.get("role") or Path(source.path).stem)
        yield entry(source, kind, title, body, {"line": number, "timestamp": value.get("timestamp")}
                    if isinstance(value.get("timestamp"), str) else {"line": number}, part=part)


def document_entries(source, baseline, requirement_ids):
    path = Path(source.path)
    name = path.name
    section = path.parts[1] if len(path.parts) > 2 else ""
    if source is baseline:
        return
    if name == "REQUIREMENTS_MATRIX.json" and not section:
        yield from matrix_entries(source, baseline, requirement_ids)
        return
    if name == "TASK_QUEUE.json" and not section:
        yield from queue_entries(source)
        return
    if path.suffix.lower() == ".jsonl":
        yield from event_entries(source, "source_archive" if section == "archives" else "source_event")
        return
    kind = ROOT_KINDS.get(name, "source_document") if not section else {
        "sessions": "source_session", "checkpoints": "source_checkpoint", "archives": "source_archive",
        "decisions": "decision", "test-evidence": "source_verification",
        "recovery-history": "source_history",
    }.get(section, "source_document")
    title = name.removesuffix(path.suffix).replace("_", " ").replace("-", " ").capitalize()
    if path.suffix.lower() != ".json":
        body = decoded(source)
        heading = next((line[2:] for line in body.splitlines() if line.startswith("# ")), title)
        yield entry(source, kind, heading, body)
        return
    value = object_value(source)
    if section == "checkpoints":
        snapshot = value.get("snapshot")
        if not isinstance(snapshot, dict) or sha256(json_text(snapshot).encode()) != value.get("fingerprint"):
            raise IntegrityError(f"Checkpoint fingerprint mismatch in {source.path}.")
        data = subset(value, ("checkpoint_id", "previous_checkpoint_id", "created_at", "reason", "verification_status"))
        data["observed_files"] = len(snapshot.get("manifest", {}))
        data["git"] = subset(snapshot.get("git", {}), ("branch", "head"))
        yield entry(source, kind, "Checkpoint " + path.stem, safe_details(data), data)
    elif section == "test-evidence":
        data = subset(value, ("run_id", "label", "status", "started_at", "completed_at", "exit_code", "duration_seconds"))
        command = value.get("command")
        if isinstance(command, list) and all(isinstance(arg, str) for arg in command):
            data["command"] = safe_command([bounded_text(arg, 512) for arg in command[:32]])
        yield entry(source, kind, str(data.get("label", path.parent.name)), safe_details(data), data)
    elif not section and name == "RECOVERY_STATE.json":
        data = subset(value, ("development_status", "current_step", "current_task_id", "next_actions", "product_version"))
        yield entry(source, kind, title, safe_details(data), data)
    else:
        yield entry(source, kind, title, safe_details(value))


@contextmanager
def source_lock(root):
    lock_path = scoped_path(root, f"{FOLDER}/logs/development-state.lock", allow_missing=True)
    if not lock_path.exists():
        yield
        return
    try:
        import fcntl
    except ImportError:
        yield
        return
    fd = open_regular(lock_path)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise Conflict("The source project is updating its memory. Retry the preview.") from exc
        pointer = scoped_path(root, f"{FOLDER}/logs/state-transaction.json", allow_missing=True)
        if pointer.exists():
            with open_input(pointer, 4096) as (_, stream, _):
                try:
                    if json.load(stream).get("status") == "APPLYING":
                        raise Conflict("The source project has an unfinished memory batch. Reconcile it first.")
                except (ValueError, AttributeError) as exc:
                    raise IntegrityError("The source transaction journal is invalid.") from exc
        yield
    finally:
        os.close(fd)


def catalog(root, limits):
    sources, skipped = load_sources(root, limits)
    baseline = sources.get(f"{FOLDER}/MASTER_REQUIREMENTS.md")
    requirements = []
    if baseline:
        if len(baseline.raw) > MAX_SOURCE:
            raise LimitExceeded("The requirements baseline exceeds the source limit.")
        requirements = parse_requirements(baseline.raw, ".md")
    ids = {item[0] for item in requirements}
    entries = []
    for source in sources.values():
        try:
            entries.extend(document_entries(source, baseline, ids))
        except (TypeError, KeyError, ValueError, AttributeError, RecursionError) as exc:
            raise IntegrityError(f"Invalid structured data in {source.path}.") from exc
        if len(entries) > MAX_ITEMS:
            raise LimitExceeded("The project memory exceeds the synchronization item limit.")
    keys = {entry.key for entry in entries}
    if len(keys) != len(entries):
        raise IntegrityError("Project memory contains duplicate source keys.")
    return sources, skipped, baseline, requirements, entries


def find(db, project_id, kind, record_id):
    row = db.execute("SELECT * FROM records WHERE project_id=? AND kind=? AND id=?",
                     (project_id, kind, record_id)).fetchone()
    return record_view(row) if row else None


def one_entry(db, project_id, item, ledger):
    if ledger is not None:
        old = ledger["metadata"]
        target = find(db, project_id, old["kind"], old["target_id"])
        needs_update = old["item_sha256"] != item.signature or old.get("missing")
        if old["owned"] and (target is None or record_digest(target) != old["target_sha256"]):
            return "conflict", target, False, "The previously synchronized record was changed locally."
        if not needs_update and target is not None and record_digest(target) == old["target_sha256"]:
            return "unchanged", target, old["owned"], ""
        if old["owned"]:
            return "update", target, True, ""
    collision = find(db, project_id, item.kind, item.id)
    if collision:
        return "conflict", collision, False, "The synchronization record ID is already in use."
    if item.kind in ROOT_KINDS.values() and item.kind in {"overview", "current_state", "decision", "progress",
                                                         "issue", "next_action", "handoff"}:
        for row in db.execute(
            """SELECT * FROM records WHERE project_id=? AND kind=? AND body=?
               AND id NOT LIKE 'sync-%' ORDER BY id LIMIT 1""", (project_id, item.kind, item.body)
        ):
            return "adopt", record_view(row), False, "Preserve and reference the identical manual record."
        if item.kind in {"overview", "current_state"}:
            for row in db.execute("""SELECT * FROM records WHERE project_id=? AND kind=?
                                    AND id NOT LIKE 'sync-%' ORDER BY created_at DESC LIMIT 50""",
                                  (project_id, item.kind)):
                candidate = record_view(row)
                if candidate["body"].strip() == item.body.strip():
                    return "adopt", candidate, False, "Preserve and reference the identical manual record."
    return "create", None, True, ""


def baseline_plan(db, project_id, baseline, requirements):
    if not baseline:
        return [], None
    original = original_by_digest(db, project_id, "requirements", baseline.digest)
    if original:
        get_original(db, project_id, "requirements", original["id"])
    plan = []
    for req_id, body, parent, location in requirements:
        current = find(db, project_id, "requirement", req_id)
        if not current:
            action = "create"
        elif current["body"] == body and current["metadata"].get("parent") == parent:
            action = "unchanged"
        else:
            action = "conflict"
        plan.append((action, current, req_id, body, parent, location))
    return plan, original


class MemorySync:
    def __init__(self, store):
        self.store = store

    def configure(self, selector, *, max_files=MAX_FILES, max_total_mib=96):
        limits = {"max_files": integer(max_files, "Memory source limit", 1, MAX_FILES),
                  "max_total_bytes": integer(max_total_mib, "Memory MiB limit", 1, 96) * 1048576}
        Projects(self.store).configure(selector, "memory", limits)
        return limits

    def run(self, selector, *, dry_run=True, expected=None):
        with self.store.transaction() as db:
            project = require_project(db, selector)
        root = Path(project["root"])
        limits = project["settings"].get("memory", {})
        with source_lock(root):
            sources, skipped, baseline, requirements, entries = catalog(root, limits)
        project_id = project["id"]
        with self.store.transaction(write=not dry_run) as db:
            project = require_project(db, project_id)
            if project["root"] != str(root) or project["settings"].get("memory", {}) != limits:
                raise Conflict("The project root or memory limits changed during synchronization.")
            ledgers = {row["id"]: record_view(row) for row in db.execute(
                "SELECT * FROM records WHERE project_id=? AND kind='sync_entry'", (project_id,)
            )}
            req_plan, original = baseline_plan(db, project_id, baseline, requirements)
            planned = []
            for item in entries:
                ledger = ledgers.pop(item.id, None)
                action, target, owned, detail = one_entry(db, project_id, item, ledger)
                planned.append((item, ledger, action, target, owned, detail))
            missing = [record for record in ledgers.values()
                       if not record["metadata"].get("missing") and record["source"] not in {item["source"] for item in skipped}]
            skipped_keys = {item["source"] for item in skipped}
            missing = [record for record in missing if not any(
                record["source"].startswith(path + "/") or record["source"].startswith(path + "#")
                for path in skipped_keys)]
            counts = Counter(item[2] for item in planned)
            counts.update(item[0] for item in req_plan)
            counts["missing"] = len(missing)
            conflicts = [{"source": item.source, "reason": detail} for item, _, action, _, _, detail in planned
                         if action == "conflict"]
            conflicts.extend({"source": baseline.path + "#" + loc, "reason": "Existing requirement differs. "
                              "Review its amendment history.", "id": req_id}
                             for action, _, req_id, _, _, loc in req_plan if action == "conflict")
            signature = sha256(json_text({
                "sources": {name: source.digest for name, source in sources.items()}, "skipped": skipped,
                "plan": [(item.key, action, record_digest(target) if target else None)
                         for item, _, action, target, _, _ in planned],
                "baseline": [(action, req_id, record_digest(target) if target else None)
                             for action, target, req_id, _, _, _ in req_plan],
                "missing": sorted(record["id"] for record in missing),
            }).encode())
            report = {"dry_run": dry_run, "project_id": project_id, "fingerprint": signature,
                      "files": len(sources), "counts": dict(counts), "skipped": skipped,
                      "conflicts": conflicts, "missing_sources": sorted({record["source"] for record in missing}),
                      "changed_sources": sorted({item.filename for item, _, action, _, _, _ in planned
                                                 if action in {"create", "update", "adopt"}}),
                      "source_claims_are_verified": False, "applied": False}
            if dry_run:
                return report
            if expected is not None and expected != signature:
                raise Conflict("The preview is stale. Preview the current project memory before applying.")
            if conflicts:
                return report
            self.apply(db, project_id, sources, baseline, original, req_plan, planned, missing, report)
            report["applied"] = True
            return report

    @staticmethod
    def apply(db, project_id, sources, baseline, original, req_plan, planned, missing, report):
        changed = False
        if baseline:
            source_id = original["id"] if original else identifier()
            if not original:
                db.execute("""INSERT INTO originals(project_id, kind, id, filename, digest, content, created_at)
                              VALUES (?, 'requirements', ?, ?, ?, ?, ?)""",
                           (project_id, source_id, Path(baseline.path).name, baseline.digest, baseline.raw, timestamp()))
                changed = True
            for action, _, req_id, body, parent, location in req_plan:
                if action == "create":
                    put_record(db, project_id, "requirement", req_id, body, record_id=req_id,
                               metadata={"parent": parent, "source_id": source_id, "implementation": []},
                               source=f"requirements/{source_id}#{location}", audit=False)
                    changed = True
        for item, ledger, action, target, owned, _ in planned:
            if action == "unchanged":
                continue
            if owned:
                target = put_record(db, project_id, item.kind, item.title, item.body, record_id=item.id,
                                    metadata=item.data | {"origin": "project_memory", "observed_only": True},
                                    source=item.source, audit=False)
            file = sources[item.filename]
            provenance = {"kind": item.kind, "target_id": target["id"], "target_sha256": record_digest(target),
                          "item_sha256": item.signature, "source_sha256": file.digest, "owned": owned,
                          "missing": False, "origin": "project_memory"}
            put_record(db, project_id, "sync_entry", item.title, record_id=item.id, metadata=provenance,
                       source=item.source, audit=False)
            changed = True
        for ledger in missing:
            put_record(db, project_id, "sync_entry", ledger["title"], record_id=ledger["id"],
                       metadata=ledger["metadata"] | {"missing": True}, source=ledger["source"], audit=False)
        if changed or missing:
            append_event(db, project_id, "memory.synchronized",
                         {"files": report["files"], "counts": report["counts"], "fingerprint": report["fingerprint"]})


def observations(db, project_id, kind, *, limit=500):
    """Return current source observations and their independently maintained provenance."""
    records = []
    for row in db.execute(
        """SELECT * FROM records WHERE project_id=? AND kind='sync_entry'
           AND json_extract(metadata,'$.kind')=? AND json_extract(metadata,'$.missing')=0
           ORDER BY created_at DESC,id LIMIT ?""", (project_id, kind, limit)
    ):
        ledger = record_view(row)
        meta = ledger["metadata"]
        record = find(db, project_id, kind, meta["target_id"])
        if record:
            records.append(record | {"provenance": {"source": ledger["source"], "sha256": meta["source_sha256"],
                                                     "observed_at": ledger["created_at"],
                                                     "locally_changed": record_digest(record) != meta["target_sha256"]}})
    return records
