"""Versioned project records and deterministic FTS retrieval."""

import json
import re

from .errors import Conflict, IntegrityError, NotFound, PMCMError
from .projects import require_project
from .store import append_event
from .util import identifier, integer, json_text, sha256, text, timestamp

MEMORY_KINDS = frozenset({
    "overview", "current_state", "decision", "progress", "issue", "technical_debt",
    "next_action", "handoff", "note", "security_policy",
})
RECORD_FIELDS = ("project_id", "kind", "id", "revision", "title", "body", "metadata",
                 "session_id", "source", "created_at")
MAX_BODY = 262_144
MAX_METADATA = 524_288


def record_digest(record):
    # Hashed content is portable when a backup is imported under a fresh project ID.
    return sha256(json_text({key: record[key] for key in RECORD_FIELDS if key != "project_id"}).encode())


def record_view(row):
    value = {key: row[key] for key in RECORD_FIELDS}
    value["metadata"] = json.loads(value["metadata"])
    if record_digest(value) != row["digest"]:
        raise IntegrityError(f"Record fingerprint mismatch for {value['kind']}/{value['id']}.")
    return value


def get_record(db, project_id, kind, record_id):
    row = db.execute("SELECT * FROM records WHERE project_id = ? AND kind = ? AND id = ?",
                     (project_id, kind, record_id)).fetchone()
    if row is None:
        raise NotFound(f"No {kind} record exists for that ID in the selected project.")
    return record_view(row)


def get_records(db, project_id, kind, limit=100, *, offset=0):
    return [record_view(row) for row in db.execute(
        """SELECT * FROM records WHERE project_id = ? AND kind = ?
           ORDER BY id LIMIT ? OFFSET ?""", (project_id, kind, limit, offset)
    )]


def put_record(db, project_id, kind, title, body="", *, record_id=None, metadata=None,
               session_id=None, source=None, expected_revision=None, audit=True):
    title = text(title, "Record title", 512)
    body = text(body, "Record body", 4 * 1048576 if kind == "context" else MAX_BODY, empty=True)
    record_id = identifier() if record_id is None else text(record_id, "Record ID", 128)
    if session_id is not None:
        text(session_id, "Session ID", 128)
    if source is not None:
        text(source, "Source reference", 2048)
    if metadata is None:
        metadata = {}
    if not isinstance(metadata, dict):
        raise PMCMError("Record metadata must be a JSON object.")
    encoded = text(json_text(metadata), "Record metadata", MAX_METADATA)
    previous = db.execute(
        "SELECT * FROM records WHERE project_id = ? AND kind = ? AND id = ?",
        (project_id, kind, record_id),
    ).fetchone()
    revision = record_view(previous)["revision"] if previous else 0
    if expected_revision is not None and expected_revision != revision:
        raise Conflict("The record changed. Reload its current revision before retrying.")
    record = dict(zip(RECORD_FIELDS, (
        project_id, kind, record_id, revision + 1, title, body, metadata, session_id, source, timestamp(),
    ), strict=True))
    digest = record_digest(record)
    db.execute(
        """INSERT INTO records(project_id, kind, id, revision, title, body, metadata,
                               session_id, source, created_at, digest)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(project_id, kind, id) DO UPDATE SET revision = excluded.revision,
               title = excluded.title, body = excluded.body, metadata = excluded.metadata,
               session_id = excluded.session_id, source = excluded.source,
               created_at = excluded.created_at, digest = excluded.digest""",
        (project_id, kind, record_id, revision + 1, title, body, encoded, session_id,
         source, record["created_at"], digest),
    )
    db.execute("INSERT INTO record_history VALUES (?, ?, ?, ?, ?, ?)",
               (project_id, kind, record_id, revision + 1, json_text(record), digest))
    if audit:
        append_event(db, project_id, f"{kind}.recorded", {"id": record_id, "revision": revision + 1,
                                                       **({"session_id": session_id} if session_id else {})})
    return record


def record_history(db, project_id, kind, record_id):
    current = get_record(db, project_id, kind, record_id)
    revisions = []
    for row in db.execute(
        """SELECT revision, record, digest FROM record_history
           WHERE project_id = ? AND kind = ? AND id = ? ORDER BY revision""",
        (project_id, kind, record_id),
    ):
        record = json.loads(row["record"])
        if (record["project_id"], record["kind"], record["id"], record["revision"]) != (
            project_id, kind, record_id, len(revisions) + 1
        ) or record_digest(record) != row["digest"]:
            raise IntegrityError("Record history failed its integrity check.")
        revisions.append(record)
    if not revisions or revisions[-1] != current:
        raise IntegrityError("The record and its revision history disagree.")
    return revisions


def search_records(db, project_id, query, *, session_id=None, kind=None, limit=20):
    text(query, "Search query", 512)
    integer(limit, "Result limit", 1, 200)
    terms = list(dict.fromkeys(re.findall(r"[^\W_]+", query.casefold())))[:32]
    if not terms:
        raise PMCMError("Enter at least one searchable word or number.")
    match = " OR ".join(f'"{term}"' for term in terms)

    def relevance(title, body):
        title, body = title.casefold(), body.casefold()
        return sum(8 * (term in title) + min(body.count(term), 5) for term in terms)

    db.create_function("pmcm_relevance", 2, relevance, deterministic=True)
    rows = db.execute(
        """SELECT r.*, snippet(search_index, 1, '[', ']', ' … ', 24) AS excerpt,
                  pmcm_relevance(r.title, r.body) AS relevance
           FROM search_index JOIN records r ON r.rowid = search_index.rowid
           WHERE search_index MATCH ? AND r.project_id = ?
             AND (? IS NULL OR r.session_id = ?) AND (? IS NULL OR r.kind = ?)
           ORDER BY relevance DESC, r.kind, r.id LIMIT ?""",
        (match, project_id, session_id, session_id, kind, kind, limit),
    )
    matches = []
    for row in rows:
        record = record_view(row)
        matches.append({key: record[key] for key in ("kind", "id", "title", "source", "session_id", "revision")}
                       | {"excerpt": row["excerpt"], "relevance": row["relevance"]})
    return matches


def markdown(record):
    return f"# {record['title']}\n\n{record['body']}\n\nReference: {record['kind']}/{record['id']} (revision {record['revision']})\n"


class Records:
    def __init__(self, store):
        self.store = store

    def put(self, selector, kind, title, body="", *, record_id=None, metadata=None,
            session_id=None, expected_revision=None):
        if kind not in MEMORY_KINDS:
            raise PMCMError("Unknown memory record type.")
        with self.store.transaction(write=True) as db:
            project = require_project(db, selector)
            if session_id is not None:
                get_record(db, project["id"], "session", session_id)
            return put_record(db, project["id"], kind, title, body, record_id=record_id, metadata=metadata,
                              session_id=session_id, expected_revision=expected_revision)

    def get(self, selector, kind, record_id):
        with self.store.transaction() as db:
            return get_record(db, require_project(db, selector)["id"], kind, record_id)

    def list(self, selector, kind, limit=100, offset=0):
        integer(limit, "Record limit", 1, 1000)
        integer(offset, "Record offset", 0, 10_000_000)
        with self.store.transaction() as db:
            return get_records(db, require_project(db, selector)["id"], kind, limit, offset=offset)

    def history(self, selector, kind, record_id):
        with self.store.transaction() as db:
            return record_history(db, require_project(db, selector)["id"], kind, record_id)

    def search(self, selector, query, **filters):
        with self.store.transaction() as db:
            return search_records(db, require_project(db, selector)["id"], query, **filters)

    def events(self, selector, *, after=0, limit=100):
        integer(after, "Event cursor", 0, 10_000_000_000)
        integer(limit, "Event limit", 1, 1000)
        with self.store.transaction() as db:
            project_id = require_project(db, selector)["id"]
            return [dict(row) | {"payload": json.loads(row["payload"])} for row in db.execute(
                """SELECT * FROM events WHERE project_id = ? AND sequence > ?
                   ORDER BY sequence LIMIT ?""", (project_id, after, limit)
            )]
