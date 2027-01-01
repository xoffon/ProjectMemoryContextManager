"""Streaming, versioned project-memory bundles with isolated transactional restore."""

from base64 import b64decode, b64encode
from binascii import Error as Base64Error
from hashlib import sha256
import hmac
import json

from .errors import IntegrityError, LimitExceeded, PMCMError
from .imports import CHUNK, create_original, open_input
from .integrity import check_relationships
from .projects import add_project, require_project
from .records import RECORD_FIELDS, record_digest, record_view
from .store import MIGRATIONS, append_event
from .util import atomic_output, integer, json_text, text

FORMAT = "pmcm-memory"
FORMAT_VERSION = 1
MAX_PACKAGE = 1024 * 1024 * 1024
MAX_LINE = 8 * 1024 * 1024
MAX_ORIGINAL = 128 * 1024 * 1024


class PackageWriter:
    def __init__(self, stream):
        self.stream = stream
        self.digest = sha256()
        self.lines = self.size = 0

    def write(self, value, *, hash_line=True):
        raw = (json_text(value) + "\n").encode("utf-8")
        self.size += len(raw)
        if len(raw) > MAX_LINE or self.size > MAX_PACKAGE:
            raise LimitExceeded("Memory package size limit exceeded.")
        if hash_line:
            self.lines += 1
            self.digest.update(raw)
        self.stream.write(raw)


class PackageReader:
    def __init__(self, stream):
        self.stream = stream
        self.digest = sha256()
        self.lines = self.size = 0

    def read(self):
        raw = self.stream.readline(MAX_LINE + 1)
        self.size += len(raw)
        if len(raw) > MAX_LINE or self.size > MAX_PACKAGE:
            raise LimitExceeded("Memory package size limit exceeded.")
        try:
            value = json.loads(raw)
            if not isinstance(value, dict):
                raise ValueError("Expected an object")
        except (ValueError, RecursionError) as exc:
            raise IntegrityError("Malformed or incomplete memory package.") from exc
        if value.get("type") == "manifest":
            if (value.get("lines") != self.lines or value.get("sha256") != self.digest.hexdigest()
                    or self.stream.read(1)):
                raise IntegrityError("Memory package integrity manifest does not match.")
        else:
            self.lines += 1
            self.digest.update(raw)
        return value


def export_project(db, project, writer):
    project_id = project["id"]
    writer.write({"type": "header", "format": FORMAT, "version": FORMAT_VERSION, "schema": len(MIGRATIONS),
                  "project": {key: project[key] for key in ("name", "description", "status", "settings",
                                                           "created_at", "updated_at")}})
    history_count = db.execute(
        """SELECT count(*) FROM record_history h JOIN records r
           ON r.project_id = h.project_id AND r.kind = h.kind AND r.id = h.id
           AND r.revision = h.revision AND r.digest = h.digest WHERE h.project_id = ?""", (project_id,)
    ).fetchone()[0]
    if history_count != db.execute("SELECT count(*) FROM records WHERE project_id = ?", (project_id,)).fetchone()[0]:
        raise IntegrityError("Current records and history disagree.")
    for row in db.execute("SELECT * FROM records WHERE project_id = ?", (project_id,)):
        record_view(row)
    for row in db.execute(
        """SELECT record, digest FROM record_history WHERE project_id = ? ORDER BY kind, id, revision""",
        (project_id,),
    ):
        record = json.loads(row["record"])
        if record_digest(record) != row["digest"]:
            raise IntegrityError("Record history failed its fingerprint check.")
        del record["project_id"]
        writer.write({"type": "revision", "record": record, "sha256": row["digest"]})
    for row in db.execute("SELECT * FROM events WHERE project_id = ? ORDER BY sequence", (project_id,)):
        event = dict(row)
        del event["project_id"]
        writer.write({"type": "event", "event": event})
    for row in db.execute(
        """SELECT rowid, kind, id, filename, digest, length(content) AS size, created_at
           FROM originals WHERE project_id = ? ORDER BY kind, id""", (project_id,)
    ):
        original = dict(row)
        del original["rowid"]
        writer.write({"type": "original", **original})
        digest = sha256()
        with db.blobopen("originals", "content", row["rowid"], readonly=True) as blob:
            while chunk := blob.read(CHUNK):
                digest.update(chunk)
                writer.write({"type": "chunk", "data": b64encode(chunk).decode("ascii")})
        if digest.hexdigest() != row["digest"]:
            raise IntegrityError("An original source failed its fingerprint check.")
    manifest = {"type": "manifest", "lines": writer.lines, "sha256": writer.digest.hexdigest()}
    writer.write(manifest, hash_line=False)
    return manifest


def restore_revision(db, project_id, item, previous):
    record = item["record"]
    if set(record) != set(RECORD_FIELDS) - {"project_id"} or not isinstance(record["metadata"], dict):
        raise IntegrityError("Invalid record in memory package.")
    kind = text(record["kind"], "Record type", 64)
    record_id = text(record["id"], "Record ID", 128)
    revision = integer(record["revision"], "Record revision", 1, 10_000_000)
    key = (kind, record_id, revision)
    if (previous is not None and key <= previous) or revision != (
        previous[2] + 1 if previous is not None and key[:2] == previous[:2] else 1
    ):
        raise IntegrityError("Record revisions in the memory package are not consecutive.")
    for field, limit in (("title", 512), ("body", 4 * 1048576), ("created_at", 64)):
        text(record[field], field, limit, empty=field == "body")
    for field, limit in (("session_id", 128), ("source", 2048)):
        if record[field] is not None:
            text(record[field], field, limit)
    encoded = text(json_text(record["metadata"]), "Metadata", 524288)
    digest = record_digest(record)
    if digest != item["sha256"]:
        raise IntegrityError("A record revision failed its fingerprint check.")
    db.execute(
        """INSERT INTO records(project_id, kind, id, revision, title, body, metadata,
                               session_id, source, created_at, digest) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(project_id, kind, id) DO UPDATE SET revision = excluded.revision,
               title = excluded.title, body = excluded.body, metadata = excluded.metadata,
               session_id = excluded.session_id, source = excluded.source,
               created_at = excluded.created_at, digest = excluded.digest""",
        (project_id, kind, record_id, revision, record["title"], record["body"], encoded,
         record["session_id"], record["source"], record["created_at"], digest),
    )
    db.execute("INSERT INTO record_history VALUES (?, ?, ?, ?, ?, ?)",
               (project_id, kind, record_id, revision, json_text(record | {"project_id": project_id}), digest))
    return key


def restore_original(db, project_id, item, reader):
    size = integer(item["size"], "Original size", 0, MAX_ORIGINAL)
    kind = item["kind"]
    if kind not in {"requirements", "archive"}:
        raise IntegrityError("Unknown original source type.")
    original_id = text(item["id"], "Original ID", 128)
    filename = text(item["filename"], "Original filename", 512)
    expected = text(item["digest"], "Original digest", 64)
    rowid = create_original(db, project_id, kind, original_id, filename, expected, size)
    db.execute("UPDATE originals SET created_at = ? WHERE rowid = ?",
               (text(item["created_at"], "Original date", 64), rowid))
    digest = sha256()
    with db.blobopen("originals", "content", rowid) as blob:
        remaining = size
        while remaining:
            item = reader.read()
            if item.get("type") != "chunk":
                raise IntegrityError("Missing original source data.")
            chunk = b64decode(item["data"], validate=True)
            if len(chunk) != min(CHUNK, remaining):
                raise IntegrityError("Invalid original source block size.")
            blob.write(chunk)
            digest.update(chunk)
            remaining -= len(chunk)
    if not hmac.compare_digest(digest.hexdigest(), expected):
        raise IntegrityError("Original source fingerprint mismatch in memory package.")


def import_payload(db, project_id, reader):
    sequence = 0
    previous = None
    while True:
        item = reader.read()
        kind = item.get("type")
        if kind == "manifest":
            return item
        if kind == "revision":
            previous = restore_revision(db, project_id, item, previous)
        elif kind == "event":
            event = item["event"]
            sequence += 1
            if event["sequence"] != sequence or not isinstance(json.loads(event["payload"]), dict):
                raise IntegrityError("Invalid event history in memory package.")
            db.execute("INSERT INTO events VALUES (?, ?, ?, ?, ?)",
                       (project_id, sequence, text(event["timestamp"], "Event date", 64),
                        text(event["action"], "Event action", 128), text(event["payload"], "Event payload", 524288)))
        elif kind == "original":
            restore_original(db, project_id, item, reader)
        else:
            raise IntegrityError("Unknown entry in memory package.")


class Backup:
    def __init__(self, store):
        self.store = store

    def export(self, selector, destination):
        with self.store.transaction() as db:
            project = require_project(db, selector)
            with atomic_output(destination) as stream:
                manifest = export_project(db, project, PackageWriter(stream))
        with self.store.transaction(write=True) as db:
            append_event(db, project["id"], "backup.exported", {"sha256": manifest["sha256"]})
        return manifest

    def restore(self, filename, name, root):
        with open_input(filename, MAX_PACKAGE) as (_, stream, _):
            reader = PackageReader(stream)
            header = reader.read()
            if (header.get("type"), header.get("format"), header.get("version"), header.get("schema")) != (
                "header", FORMAT, FORMAT_VERSION, len(MIGRATIONS)
            ):
                raise IntegrityError("Unsupported memory package format or schema version.")
            try:
                metadata = header["project"]
                if metadata["status"] not in {"active", "archived"} or not isinstance(metadata["settings"], dict):
                    raise IntegrityError("Invalid project properties in memory package.")
                settings = metadata["settings"].copy()
                if "opencode" in settings:
                    settings["opencode"] = {key: value for key, value in settings["opencode"].items()
                                            if key != "token_digest"} | {"enabled": False}
                with self.store.transaction(write=True) as db:
                    project = add_project(db, name, root, metadata["description"], settings=settings,
                                          audit=False)
                    db.execute("UPDATE projects SET status = ?, created_at = ?, updated_at = ? WHERE id = ?",
                               (metadata["status"], text(metadata["created_at"], "Creation date", 64),
                                text(metadata["updated_at"], "Update date", 64), project["id"]))
                    result = import_payload(db, project["id"], reader)
                    check_relationships(db, project["id"])
                    append_event(db, project["id"], "backup.restored", {"sha256": result["sha256"]})
                    return require_project(db, project["id"])
            except (KeyError, TypeError, ValueError, AttributeError, RecursionError, Base64Error) as exc:
                raise IntegrityError("Invalid field in memory package.") from exc
