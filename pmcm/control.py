"""Read models for the local project control center."""

from collections import Counter

from .memory_sync import observations
from .projects import project_view, require_project
from .records import record_view
from .requirements import coverage


def documents(db, project_id, kind, canonical_name):
    rows = [record_view(row) for row in db.execute(
        """SELECT * FROM records WHERE project_id=? AND kind=?
           ORDER BY created_at DESC,id LIMIT 50""", (project_id, kind)
    )]
    sourced = observations(db, project_id, kind, limit=50)
    current = next((item for item in sourced if item["provenance"]["source"] == canonical_name
                    and not item["provenance"]["locally_changed"]), None)
    if current is None:
        current = next((row for row in rows if row["metadata"].get("origin") != "project_memory"), None)
    history = [row for row in rows if not current or row["id"] != current["id"]]
    return {"current": current, "history": history}


def summary(db, project):
    project_id = project["id"]
    report = coverage(db, project_id, include_details=False)
    counts = report["counts"]
    total = sum(counts.values())
    native = Counter(row[0] for row in db.execute(
        """SELECT json_extract(metadata,'$.status') FROM records
           WHERE project_id=? AND kind='task'""", (project_id,)
    ))
    imported = Counter(item["metadata"].get("status", "UNKNOWN") for item in
                       observations(db, project_id, "source_task", limit=20_000))
    return {"id": project_id, "name": project["name"], "root": project["root"], "status": project["status"],
            "description": project["description"], "coverage": counts, "source_coverage": report["source_counts"],
            "total_requirements": total, "progress_percent": round(100 * counts["verified"] / total, 1) if total else None,
            "task_status": dict(native), "source_task_status": dict(imported)}


class Control:
    def __init__(self, store):
        self.store = store

    def portfolio(self):
        with self.store.transaction() as db:
            return [summary(db, project_view(row)) for row in
                    db.execute("SELECT * FROM projects ORDER BY name_key,id")]

    def project(self, selector):
        with self.store.transaction() as db:
            project = require_project(db, selector)
            pid = project["id"]
            return {"project": project, "summary": summary(db, project),
                    "overview": documents(db, pid, "overview", ".project-memory/PROJECT_OVERVIEW.md"),
                    "current_state": documents(db, pid, "current_state", ".project-memory/CURRENT_STATE.md"),
                    "next_actions": observations(db, pid, "next_action", limit=15)}

    def source(self, selector, pane):
        kinds = {
            "tasks": ("source_task", "source_task_summary"),
            "sessions": ("source_session", "source_checkpoint", "source_history"),
            "recovery": ("source_recovery", "source_operation", "handoff"),
            "verification": ("source_verification", "requirement_claim"),
        }[pane]
        with self.store.transaction() as db:
            pid = require_project(db, selector)["id"]
            return {kind: observations(db, pid, kind, limit=1000 if kind == "source_task" else 100) for kind in kinds}
