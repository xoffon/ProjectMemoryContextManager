"""Persistent logical session lifecycle and atomic rollover."""

from .adapters import LogicalTransitions
from .context import Context
from .errors import Conflict
from .projects import require_project
from .records import get_record, put_record, record_view
from .store import append_event
from .util import identifier, timestamp


def active_session(db, project_id):
    row = db.execute(
        """SELECT * FROM records WHERE project_id = ? AND kind = 'session'
           AND json_extract(metadata, '$.status') = 'ACTIVE' LIMIT 1""", (project_id,)
    ).fetchone()
    return record_view(row) if row else None


class Sessions:
    def __init__(self, store, *, orchestrator=None, context=None):
        self.store = store
        self.orchestrator = orchestrator or LogicalTransitions()
        self.context = context or Context(store)

    def start(self, selector, title="Project session"):
        with self.store.transaction(write=True) as db:
            project_id = require_project(db, selector)["id"]
            if active_session(db, project_id):
                raise Conflict("A session is already active. Continue it or roll it over.")
            return put_record(db, project_id, "session", title,
                              metadata={"status": "ACTIVE", "started_at": timestamp(), "previous": None})

    def list(self, selector):
        with self.store.transaction() as db:
            return [record_view(row) for row in db.execute(
                """SELECT * FROM records WHERE project_id = ? AND kind = 'session'
                   ORDER BY json_extract(metadata, '$.started_at') DESC, id""",
                (require_project(db, selector)["id"],),
            )]

    def continue_session(self, selector, session_id):
        with self.store.transaction(write=True) as db:
            project = require_project(db, selector)
            session = get_record(db, project["id"], "session", session_id)
            if session["metadata"]["status"] != "ACTIVE":
                raise Conflict("Only an active logical session can be continued.")
            context = self.context.build(db, project, session_id=session_id, compact=True)
            put_record(db, project["id"], "context", "Continuation context", context["content"],
                       metadata={"usage": context["usage"], "omitted": context["omitted"]},
                       session_id=session_id)
            append_event(db, project["id"], "session.continued", {"session_id": session_id})
            return {"session": session, "context": context}

    def rollover(self, selector, session_id, title="Continuation session"):
        with self.store.transaction(write=True) as db:
            project = require_project(db, selector)
            project_id = project["id"]
            previous = get_record(db, project_id, "session", session_id)
            if previous["metadata"]["status"] != "ACTIVE":
                raise Conflict("Only an active logical session can roll over.")
            successor = identifier()
            transition = self.orchestrator.transition(session_id, successor)
            put_record(db, project_id, "session", previous["title"], record_id=session_id,
                       metadata=previous["metadata"] | {"status": "ROLLED_OVER", "finished_at": timestamp(),
                                                        "successor": successor})
            current = put_record(db, project_id, "session", title, record_id=successor,
                                 metadata={"status": "ACTIVE", "started_at": timestamp(), "previous": session_id})
            context = self.context.build(db, project, session_id=successor, compact=True)
            put_record(db, project_id, "context", "Rollover package", context["content"],
                       metadata={"usage": context["usage"], "omitted": context["omitted"],
                                 "previous_session_id": session_id}, session_id=successor)
            append_event(db, project_id, "session.rolled_over", transition)
            return {"session": current, "transition": transition, "context": context}
