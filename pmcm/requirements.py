"""Immutable requirements baselines and explicit, versioned amendments."""

import json
import re

from .errors import Conflict, PMCMError
from .imports import get_original, open_input
from .projects import require_project
from .records import get_record, put_record, record_history, record_view
from .store import append_event
from .util import identifier, sha256, text, timestamp

ID_PATTERN = re.compile(r"[A-Za-z][A-Za-z0-9_.-]{0,63}\Z")
MARKDOWN = re.compile(r"^\s*(?:[-*]\s+)?(REQ-[0-9]+(?:[.-][A-Za-z0-9]+)*)\s*:\s*(\S.*)$", re.I)
MAX_SOURCE = 4 * 1024 * 1024


def parse_requirements(raw, suffix):
    try:
        decoded = raw.decode("utf-8-sig")
        if suffix == ".json":
            value = json.loads(decoded)
            items = value["requirements"]
            if not isinstance(items, list):
                raise ValueError("Expected requirements list")
            result = [(item["id"], item["text"], item.get("parent"), f"/requirements/{i}")
                      for i, item in enumerate(items)]
        elif suffix in (".md", ".markdown", ".txt"):
            result = [(match[1], match[2], None, f"L{number}")
                      for number, line in enumerate(decoded.splitlines(), 1) if (match := MARKDOWN.match(line))]
        else:
            raise ValueError("Unsupported suffix")
    except (UnicodeError, KeyError, AttributeError, TypeError, ValueError, RecursionError) as exc:
        raise PMCMError("Expected a UTF-8 Markdown or text requirements baseline, or JSON with a requirements array.") from exc
    if not result or len(result) > 10_000:
        raise PMCMError("A baseline must contain 1 to 10000 identified requirements.")
    parents = {}
    for req_id, body, parent, _ in result:
        if not isinstance(req_id, str) or not ID_PATTERN.fullmatch(req_id) or req_id in parents:
            raise PMCMError("Requirement IDs must be unique, 1–64 characters and start with a letter.")
        text(body, f"Requirement {req_id}", 65_536)
        if parent is not None and not isinstance(parent, str):
            raise PMCMError("A parent requirement must be identified by a string.")
        parents[req_id] = parent
    resolved = set()
    for req_id in parents:
        ancestors = set()
        current = req_id
        while current is not None and current not in resolved:
            if current in ancestors or current not in parents:
                raise PMCMError("Baseline parents must exist in the baseline and form an acyclic tree.")
            ancestors.add(current)
            current = parents[current]
        resolved.update(ancestors)
    return result


class Requirements:
    def __init__(self, store):
        self.store = store

    def import_source(self, selector, source_path):
        with open_input(source_path, MAX_SOURCE) as (path, stream, size):
            raw = stream.read(size + 1)
        if len(raw) != size:
            raise PMCMError("The requirements source changed during import.")
        digest = sha256(raw)
        requirements = parse_requirements(raw, path.suffix.lower())
        with self.store.transaction(write=True) as db:
            project_id = require_project(db, selector)["id"]
            existing = db.execute(
                "SELECT id FROM originals WHERE project_id = ? AND kind = 'requirements' AND digest = ?",
                (project_id, digest),
            ).fetchone()
            if existing:
                return {"id": existing["id"], "sha256": digest, "count": len(requirements), "duplicate": True}
            source_id = identifier()
            db.execute(
                """INSERT INTO originals(project_id, kind, id, filename, digest, content, created_at)
                   VALUES (?, 'requirements', ?, ?, ?, ?, ?)""",
                (project_id, source_id, path.name, digest, raw, timestamp()),
            )
            for req_id, body, parent, location in requirements:
                if db.execute("SELECT 1 FROM records WHERE project_id = ? AND kind = 'requirement' AND id = ?",
                              (project_id, req_id)).fetchone():
                    raise Conflict(f"Requirement {req_id} already exists. Record an explicit amendment.")
                put_record(db, project_id, "requirement", req_id, body, record_id=req_id,
                           metadata={"parent": parent, "source_id": source_id, "implementation": []},
                           source=f"requirements/{source_id}#{location}", audit=False)
            append_event(db, project_id, "requirements.imported", {"id": source_id, "count": len(requirements)})
            return {"id": source_id, "sha256": digest, "count": len(requirements), "duplicate": False}

    def decompose(self, selector, parent, req_id, body, rationale):
        text(rationale, "Decomposition rationale", 8192)
        text(body, "Child requirement", 65536)
        if not isinstance(req_id, str) or not ID_PATTERN.fullmatch(req_id):
            raise PMCMError("Invalid child requirement ID.")
        with self.store.transaction(write=True) as db:
            project_id = require_project(db, selector)["id"]
            ancestor = get_record(db, project_id, "requirement", parent)
            return put_record(db, project_id, "requirement", req_id, body, record_id=req_id,
                              metadata={"parent": parent, "source_id": ancestor["metadata"]["source_id"],
                                        "rationale": rationale, "implementation": []},
                              source=ancestor["source"], expected_revision=0)

    def amend(self, selector, req_id, body, rationale, expected_revision):
        text(body, "Amended requirement", 65_536)
        text(rationale, "Amendment rationale", 8192)
        with self.store.transaction(write=True) as db:
            project_id = require_project(db, selector)["id"]
            old = get_record(db, project_id, "requirement", req_id)
            return put_record(db, project_id, "requirement", req_id, body, record_id=req_id,
                              metadata=old["metadata"] | {"rationale": rationale}, source=old["source"],
                              expected_revision=expected_revision)

    def original(self, selector, source_id):
        with self.store.transaction() as db:
            return get_original(db, require_project(db, selector)["id"], "requirements", source_id)

    def history(self, selector, req_id):
        with self.store.transaction() as db:
            return record_history(db, require_project(db, selector)["id"], "requirement", req_id)

    def coverage(self, selector, *, limit=None, offset=0):
        with self.store.transaction() as db:
            return coverage(db, require_project(db, selector)["id"], limit=limit, offset=offset)


def coverage(db, project_id, *, include_details=True, limit=None, offset=0):
    from .tasks import accepted_requirement

    requirements = {row["id"]: record_view(row) | {"tasks": []} for row in db.execute(
        "SELECT * FROM records WHERE project_id = ? AND kind = 'requirement' ORDER BY id", (project_id,)
    )}
    for row in db.execute("SELECT * FROM records WHERE project_id = ? AND kind = 'task' ORDER BY id",
                          (project_id,)):
        task = record_view(row)
        data = task["metadata"]
        for req_id in data["requirements"]:
            if req_id in requirements:
                current = accepted_requirement(db, project_id, task, requirements[req_id])
                status = "STALE" if data["status"] == "VERIFIED" and not current else data["status"]
                requirements[req_id]["tasks"].append(
                    {"id": task["id"], "status": status, "evidence": data.get("evidence", []),
                     "implementation": data.get("implementation", []), "reason": data.get("reason")})
    from collections import Counter
    from .memory_sync import observations

    source_tasks = {}
    if include_details:
        for item in observations(db, project_id, "source_task", limit=20_000):
            for req_id in item["metadata"].get("requirement_ids", []):
                if isinstance(req_id, str):
                    source_tasks.setdefault(req_id, []).append({
                        "id": item["id"], "title": item["title"], "metadata": item["metadata"],
                        "provenance": item["provenance"],
                    })
    claims = {item["metadata"]["requirement_id"]: item
              for item in observations(db, project_id, "requirement_claim", limit=20_000)}
    source_counts = Counter()
    counts = {"verified": 0, "blocked": 0, "open": 0}
    for req in requirements.values():
        tasks = req["tasks"]
        if tasks and all(task["status"] == "VERIFIED" and task["evidence"] for task in tasks):
            status = "verified"
        elif any(task["status"] in {"BLOCKED", "FAILED"} for task in tasks):
            status = "blocked"
        else:
            status = "open"
        req["coverage"] = status
        counts[status] += 1
        req["imported_claim"] = claims.get(req["id"])
        req["source_tasks"] = source_tasks.get(req["id"], [])
        if req["imported_claim"]:
            source_counts[req["imported_claim"]["metadata"].get("status", "UNKNOWN")] += 1
    page = list(requirements.values())[offset:offset + limit if limit is not None else None] if include_details else []
    return {"counts": counts, "source_counts": dict(source_counts), "requirements": page,
            "total_requirements": len(requirements)}
