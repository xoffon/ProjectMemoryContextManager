"""Project registration and explicitly scoped selection."""

import json
from pathlib import Path
import os

from .errors import Conflict, NotFound, PMCMError
from .store import append_event
from .util import checked_path, identifier, json_text, text, timestamp


def project_view(row):
    value = dict(row)
    value.pop("name_key")
    value["settings"] = json.loads(value["settings"])
    return value


def require_project(db, selector):
    text(selector, "Project ID or name")
    row = db.execute(
        "SELECT * FROM projects WHERE id = ? OR name_key = ? ORDER BY id = ? DESC LIMIT 1",
        (selector, selector.casefold(), selector),
    ).fetchone()
    if row is None:
        raise NotFound("Project not found. Use project list to find its ID or name.")
    return project_view(row)


def add_project(db, name, root, description="", *, settings=None, audit=True):
    name = text(name, "Project name", 128)
    description = text(description, "Project description", 8192, empty=True)
    path = checked_path(root)
    if not path.is_dir():
        raise PMCMError("The project root must be an existing directory.")
    if db.execute("SELECT 1 FROM projects WHERE name_key = ?", (name.casefold(),)).fetchone():
        raise Conflict("A project with that name already exists.")
    for row in db.execute("SELECT root FROM projects"):
        existing = Path(row["root"])
        current = Path(os.path.normcase(path))
        registered = Path(os.path.normcase(existing))
        if current.is_relative_to(registered) or registered.is_relative_to(current):
            raise Conflict("Project roots must not overlap.")
        try:
            if any(ancestor.samefile(existing) for ancestor in (path, *path.parents)) or any(
                ancestor.samefile(path) for ancestor in existing.parents
            ):
                raise Conflict("That project directory is already registered.")
        except FileNotFoundError:
            continue
    project_id = identifier()
    created = timestamp()
    db.execute("INSERT INTO projects VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
               (project_id, name, name.casefold(), str(path), "active", description,
                json_text(settings or {}), created, created))
    if audit:
        append_event(db, project_id, "project.registered", {"id": project_id})
    return require_project(db, project_id)


class Projects:
    def __init__(self, store):
        self.store = store

    def add(self, name, root, description=""):
        with self.store.transaction(write=True) as db:
            return add_project(db, name, root, description)

    def list(self):
        with self.store.transaction() as db:
            return [project_view(row) for row in db.execute("SELECT * FROM projects ORDER BY name_key, id")]

    def get(self, selector):
        with self.store.transaction() as db:
            return require_project(db, selector)

    def configure(self, selector, section, value):
        text(section, "Configuration section", 64)
        with self.store.transaction(write=True) as db:
            project = require_project(db, selector)
            project["settings"][section] = value
            db.execute("UPDATE projects SET settings = ?, updated_at = ? WHERE id = ?",
                       (json_text(project["settings"]), timestamp(), project["id"]))
            append_event(db, project["id"], "project.configured", {"section": section})
            return require_project(db, project["id"])

    def set_status(self, selector, status):
        if status not in ("active", "archived"):
            raise PMCMError("Project status must be active or archived.")
        with self.store.transaction(write=True) as db:
            project = require_project(db, selector)
            db.execute("UPDATE projects SET status = ?, updated_at = ? WHERE id = ?",
                       (status, timestamp(), project["id"]))
            append_event(db, project["id"], "project.status", {"status": status})
            return require_project(db, project["id"])
