"""Versioned SQLite storage and transaction boundaries."""

from contextlib import contextmanager
import os
from pathlib import Path
import sqlite3

from .errors import IntegrityError, PMCMError
from .util import checked_path, identifier, json_text, timestamp

APPLICATION_ID = 0x504D434D
MIGRATIONS = (
    (
        """CREATE TABLE projects (
            id TEXT PRIMARY KEY, name TEXT NOT NULL, name_key TEXT NOT NULL UNIQUE,
            root TEXT NOT NULL UNIQUE, status TEXT NOT NULL
                CHECK (status IN ('active', 'archived')),
            description TEXT NOT NULL, settings TEXT NOT NULL CHECK (json_valid(settings)),
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        )""",
        """CREATE TABLE events (
            project_id TEXT NOT NULL REFERENCES projects(id),
            sequence INTEGER NOT NULL, timestamp TEXT NOT NULL, action TEXT NOT NULL,
            payload TEXT NOT NULL CHECK (json_valid(payload)),
            PRIMARY KEY (project_id, sequence)
        ) WITHOUT ROWID""",
        """CREATE TRIGGER events_no_update BEFORE UPDATE ON events BEGIN
            SELECT RAISE(ABORT, 'events are append-only');
        END""",
        """CREATE TRIGGER events_no_delete BEFORE DELETE ON events BEGIN
            SELECT RAISE(ABORT, 'events are append-only');
        END""",
    ),
    (
        """CREATE TABLE records (
            rowid INTEGER PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id),
            kind TEXT NOT NULL, id TEXT NOT NULL, revision INTEGER NOT NULL CHECK (revision > 0),
            title TEXT NOT NULL, body TEXT NOT NULL, metadata TEXT NOT NULL CHECK (json_valid(metadata)),
            session_id TEXT, source TEXT, created_at TEXT NOT NULL, digest TEXT NOT NULL,
            UNIQUE (project_id, kind, id)
        )""",
        """CREATE INDEX records_session ON records(project_id, session_id, kind, id)""",
        """CREATE TABLE record_history (
            project_id TEXT NOT NULL REFERENCES projects(id),
            kind TEXT NOT NULL, id TEXT NOT NULL, revision INTEGER NOT NULL CHECK (revision > 0),
            record TEXT NOT NULL CHECK (json_valid(record)),
            digest TEXT NOT NULL,
            PRIMARY KEY (project_id, kind, id, revision)
        ) WITHOUT ROWID""",
        """CREATE TRIGGER history_no_update BEFORE UPDATE ON record_history BEGIN
            SELECT RAISE(ABORT, 'record history is immutable');
        END""",
        """CREATE TRIGGER history_no_delete BEFORE DELETE ON record_history BEGIN
            SELECT RAISE(ABORT, 'record history is immutable');
        END""",
        """CREATE VIRTUAL TABLE search_index USING fts5 (
            title, body, content='records', content_rowid='rowid',
            tokenize='unicode61'
        )""",
        """CREATE TRIGGER records_insert AFTER INSERT ON records BEGIN
            INSERT INTO search_index(rowid, title, body) VALUES (new.rowid, new.title, new.body);
        END""",
        """CREATE TRIGGER records_update AFTER UPDATE OF title, body ON records BEGIN
            INSERT INTO search_index(search_index, rowid, title, body)
                VALUES ('delete', old.rowid, old.title, old.body);
            INSERT INTO search_index(rowid, title, body) VALUES (new.rowid, new.title, new.body);
        END""",
        """CREATE TRIGGER records_delete AFTER DELETE ON records BEGIN
            INSERT INTO search_index(search_index, rowid, title, body)
                VALUES ('delete', old.rowid, old.title, old.body);
        END""",
        """CREATE TABLE originals (
            rowid INTEGER PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id),
            kind TEXT NOT NULL, id TEXT NOT NULL, filename TEXT NOT NULL,
            digest TEXT NOT NULL, content BLOB NOT NULL, created_at TEXT NOT NULL,
            UNIQUE (project_id, kind, id), UNIQUE (project_id, kind, digest)
        )""",
    ),
)


def default_path():
    configured = os.environ.get("PMCM_DB")
    return Path(configured) if configured else Path.home() / ".pmcm" / "memory.sqlite3"


class Store:
    def __init__(self, path=None):
        self.path = checked_path(default_path() if path is None else path, allow_missing=True)
        try:
            self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            if not self.path.is_file() or self.path.is_symlink():
                raise PMCMError("The database path must be a regular file.") from None
        except OSError as exc:
            raise PMCMError("Cannot create the local memory database.") from exc
        else:
            os.close(fd)
        self._migrate()

    @contextmanager
    def transaction(self, *, write=False):
        try:
            db = sqlite3.connect(self.path, timeout=5, isolation_level=None)
            try:
                db.row_factory = sqlite3.Row
                db.execute("PRAGMA foreign_keys = ON")
                db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
                yield db
                db.commit()
            finally:
                db.close()
        except sqlite3.DatabaseError as exc:
            error_code = getattr(exc, "sqlite_errorcode", 0) & 0xFF
            if error_code in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
                raise PMCMError("The local database is busy. Retry the operation.") from exc
            raise IntegrityError("The local database rejected an operation. Run pmcm doctor.") from exc

    def _migrate(self):
        with self.transaction() as db:
            if self._version(db) == len(MIGRATIONS):
                return
        with self.transaction(write=True) as db:
            version = self._version(db)
            for number, statements in enumerate(MIGRATIONS[version:], version + 1):
                for statement in statements:
                    db.execute(statement)
                db.execute(f"PRAGMA user_version = {number}")
            db.execute(f"PRAGMA application_id = {APPLICATION_ID}")

    @staticmethod
    def _version(db):
        product = db.execute("PRAGMA application_id").fetchone()[0]
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if product == 0 and version == 0:
            if db.execute("SELECT 1 FROM sqlite_schema LIMIT 1").fetchone():
                raise IntegrityError("The selected database belongs to another application.")
        elif product != APPLICATION_ID or not 1 <= version <= len(MIGRATIONS):
            raise IntegrityError("The database product or schema version is unsupported.")
        return version

    def doctor(self):
        with self.transaction() as db:
            integrity = db.execute("PRAGMA quick_check").fetchone()[0]
            if integrity != "ok" or db.execute("PRAGMA foreign_key_check").fetchone():
                raise IntegrityError("SQLite integrity checks failed.")
            return {"sqlite": sqlite3.sqlite_version, "schema": self._version(db),
                    "fts5": db.execute("SELECT count(*) FROM search_index").fetchone()[0] >= 0,
                    "integrity": integrity}


def append_event(db, project_id, action, payload=None):
    sequence = db.execute(
        "SELECT coalesce(max(sequence), 0) + 1 FROM events WHERE project_id = ?", (project_id,)
    ).fetchone()[0]
    db.execute("INSERT INTO events VALUES (?, ?, ?, ?, ?)",
               (project_id, sequence, timestamp(), action, json_text(payload or {})))
    return sequence
