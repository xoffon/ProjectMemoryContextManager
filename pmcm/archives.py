"""Transactional, streamed JSONL conversation import."""

from hashlib import sha256
import json

from .errors import IntegrityError, LimitExceeded, PMCMError
from .imports import create_original, open_input, original_by_digest, stream_hash
from .projects import require_project
from .records import get_record, put_record, search_records
from .store import append_event
from .util import identifier, json_text, publish_text, text

MAX_ARCHIVE = 128 * 1024 * 1024
MAX_LINE = 256 * 1024
MAX_MESSAGES = 250_000


def parse_message(raw, number):
    try:
        value = json.loads(raw.decode("utf-8"))
        if not isinstance(value, dict) or not {"session_id", "role", "content"} <= value.keys():
            raise ValueError("Missing required keys")
        session = text(value["session_id"], "Archive session ID", 128)
        role = text(value["role"], "Message role", 64)
        body = text(value["content"], "Message content", MAX_LINE, empty=True)
        if "timestamp" in value:
            text(value["timestamp"], "Message timestamp", 128)
        if "id" in value:
            text(value["id"], "Original message ID", 128)
    except (UnicodeError, ValueError, TypeError, RecursionError, PMCMError) as exc:
        raise PMCMError(f"Invalid conversation JSONL on line {number}. Expected session_id, role and content strings.") from exc
    return session, role, body, value


class Archives:
    def __init__(self, store):
        self.store = store

    def import_source(self, selector, filename):
        with open_input(filename, MAX_ARCHIVE) as (path, stream, size):
            if size == 0:
                raise PMCMError("The archive is empty.")
            digest = stream_hash(stream, size)
            stream.seek(0)
            with self.store.transaction(write=True) as db:
                project_id = require_project(db, selector)["id"]
                existing = original_by_digest(db, project_id, "archive", digest)
                if existing:
                    record = get_record(db, project_id, "archive", existing["id"])
                    return record["metadata"] | {"created_at": record["created_at"], "duplicate": True}
                archive_id = identifier()
                rowid = create_original(db, project_id, "archive", archive_id, path.name, digest, size)
                count = 0
                sessions = {}
                replay = sha256()
                with db.blobopen("originals", "content", rowid) as original:
                    for raw in iter(lambda: stream.readline(MAX_LINE + 1), b""):
                        count += 1
                        if len(raw) > MAX_LINE or count > MAX_MESSAGES:
                            raise LimitExceeded("Conversation archive message or line limit exceeded.")
                        if original.tell() + len(raw) > size:
                            raise IntegrityError("The archive changed during import.")
                        original.write(raw)
                        replay.update(raw)
                        session, role, body, value = parse_message(raw, count)
                        sessions[session] = sessions.get(session, 0) + 1
                        put_record(db, project_id, "archive_message", role, body,
                                   record_id=f"{archive_id}.{count:06}", session_id=session,
                                   source=f"archive/{archive_id}#L{count}",
                                   metadata={"line": count, "archive_id": archive_id,
                                             "message_id": value.get("id"), "timestamp": value.get("timestamp")},
                                   audit=False)
                if replay.hexdigest() != digest:
                    raise IntegrityError("The archive changed during import.")
                for index, (session, messages) in enumerate(sorted(sessions.items()), 1):
                    put_record(db, project_id, "archive_session", session, f"{messages} messages",
                               record_id=f"{archive_id}.{index:06}", session_id=session,
                               source=f"archive/{archive_id}",
                               metadata={"archive_id": archive_id, "messages": messages}, audit=False)
                metadata = {"id": archive_id, "filename": path.name, "sha256": digest, "bytes": size,
                            "messages": count, "sessions": len(sessions)}
                record = put_record(db, project_id, "archive", path.name, "Conversation JSONL",
                                    record_id=archive_id, metadata=metadata, source=f"archive/{archive_id}")
                append_event(db, project_id, "archive.imported", {"id": archive_id, "messages": count})
                return metadata | {"created_at": record["created_at"], "duplicate": False}

    def search(self, selector, query, *, session_id=None, limit=20):
        with self.store.transaction() as db:
            return search_records(db, require_project(db, selector)["id"], query,
                                  session_id=session_id, kind="archive_message", limit=limit)

    def metadata(self, selector, archive_id, destination=None):
        with self.store.transaction() as db:
            record = get_record(db, require_project(db, selector)["id"], "archive", archive_id)
            result = record["metadata"] | {"schema_version": 1, "created_at": record["created_at"]}
        if destination is not None:
            publish_text(destination, json_text(result) + "\n")
        return result
