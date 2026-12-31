"""Validate service-level relationships before a restored project becomes visible."""

from collections import defaultdict, deque
import json

from .errors import IntegrityError
from .records import record_view


def check_graph(graph, label):
    incoming = {node: len(edges) for node, edges in graph.items()}
    reverse = defaultdict(list)
    for node, edges in graph.items():
        for edge in edges:
            if edge not in graph:
                raise IntegrityError(f"Restored {label} points to an unknown record.")
            reverse[edge].append(node)
    ready = deque(node for node, count in incoming.items() if count == 0)
    visited = 0
    while ready:
        visited += 1
        for dependent in reverse[ready.popleft()]:
            incoming[dependent] -= 1
            if incoming[dependent] == 0:
                ready.append(dependent)
    if visited != len(graph):
        raise IntegrityError(f"Restored {label} contains a dependency cycle.")


def check_relationships(db, project_id):
    relevant = ("requirement", "task", "session", "verification", "operation", "archive",
                "archive_message", "archive_session", "checkpoint", "sync_entry")
    grouped = defaultdict(dict)
    for row in db.execute(
        """SELECT * FROM records WHERE project_id=? AND
           (session_id IS NOT NULL OR kind IN (SELECT value FROM json_each(?)))""",
        (project_id, json.dumps(relevant)),
    ):
        record = record_view(row)
        grouped[record["kind"]][record["id"]] = record
    originals = {(row["kind"], row["id"]) for row in db.execute(
        "SELECT kind,id FROM originals WHERE project_id=?", (project_id,)
    )}
    sessions = grouped["session"]
    if sum(item["metadata"].get("status") == "ACTIVE" for item in sessions.values()) > 1:
        raise IntegrityError("Restored project contains multiple active sessions.")
    for records in grouped.values():
        for record in records.values():
            if record["session_id"] is not None and record["kind"] not in {"archive_message", "archive_session"}:
                if record["session_id"] not in sessions:
                    raise IntegrityError("Restored record points to an unknown session.")
    requirements = grouped["requirement"]
    parents = {}
    for rid, record in requirements.items():
        data = record["metadata"]
        parents[rid] = [data["parent"]] if data.get("parent") else []
        if ("requirements", data.get("source_id")) not in originals:
            raise IntegrityError("Restored requirement is missing its original baseline.")
    check_graph(parents, "requirement parent graph")
    tasks = grouped["task"]
    check_graph({tid: record["metadata"]["dependencies"] for tid, record in tasks.items()}, "task graph")
    runs = grouped["verification"]
    for tid, record in tasks.items():
        data = record["metadata"]
        if not set(data["requirements"]) <= requirements.keys():
            raise IntegrityError("Restored task is missing a linked requirement.")
        for run_id in data.get("evidence", []):
            if run_id not in runs or runs[run_id]["metadata"].get("task_id") != tid:
                raise IntegrityError("Restored task evidence belongs to another task or is missing.")
    for record in [*runs.values(), *grouped["operation"].values()]:
        data = record["metadata"]
        if data.get("task_id") is not None and data["task_id"] not in tasks:
            raise IntegrityError("Restored operation is missing a linked task.")
        if not set(data.get("requirement_ids", [])) <= requirements.keys():
            raise IntegrityError("Restored verification evidence is missing a linked requirement.")
    for kind in ("archive_message", "archive_session"):
        for record in grouped[kind].values():
            if record["metadata"].get("archive_id") not in grouped["archive"]:
                raise IntegrityError("Restored conversation record is missing its source archive.")
    for aid in grouped["archive"]:
        if ("archive", aid) not in originals:
            raise IntegrityError("Restored archive is missing its original source.")
    for ledger in grouped["sync_entry"].values():
        data = ledger["metadata"]
        if not db.execute("SELECT 1 FROM records WHERE project_id=? AND kind=? AND id=?",
                          (project_id, data["kind"], data["target_id"])).fetchone():
            raise IntegrityError("Restored synchronization record is missing its target.")
    for kind, field in (("session", "previous"), ("checkpoint", "previous")):
        check_graph({rid: [record["metadata"][field]] if record["metadata"].get(field) else []
                     for rid, record in grouped[kind].items()}, kind + " history")
