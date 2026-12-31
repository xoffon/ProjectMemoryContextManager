"""Bounded original-file ingestion for explicitly chosen regular files."""

from contextlib import contextmanager
from hashlib import sha256
import os
import stat

from .errors import IntegrityError, LimitExceeded, PMCMError
from .util import checked_path, timestamp

CHUNK = 65_536


def open_regular(path):
    flags = (os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
             | getattr(os, "O_BINARY", 0))
    if os.open not in os.supports_dir_fd or not hasattr(os, "O_DIRECTORY"):
        return os.open(checked_path(path), flags)
    directory_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    directory = os.open(path.anchor, directory_flags)
    try:
        for component in path.parts[1:-1]:
            following = os.open(component, directory_flags, dir_fd=directory)
            os.close(directory)
            directory = following
        return os.open(path.name, flags, dir_fd=directory)
    finally:
        os.close(directory)


@contextmanager
def open_input(value, byte_limit):
    path = checked_path(value)
    if not path.is_file():
        raise PMCMError("The selected input must be a regular file.")
    try:
        fd = open_regular(path)
    except OSError as exc:
        raise PMCMError("Cannot open the selected input.") from exc
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise PMCMError("The selected input must be a regular file.")
        if info.st_size > byte_limit:
            raise LimitExceeded(f"Input exceeds {byte_limit} bytes.")
        yield path, stream, info.st_size


def stream_hash(stream, expected_size):
    digest = sha256()
    remaining = expected_size
    while remaining:
        data = stream.read(min(remaining, CHUNK))
        if not data:
            raise IntegrityError("Input changed during reading.")
        digest.update(data)
        remaining -= len(data)
    if stream.read(1):
        raise IntegrityError("Input changed during reading.")
    return digest.hexdigest()


def original_by_digest(db, project_id, kind, digest):
    return db.execute(
        "SELECT id, filename, digest FROM originals WHERE project_id = ? AND kind = ? AND digest = ?",
        (project_id, kind, digest),
    ).fetchone()


def create_original(db, project_id, kind, source_id, filename, digest, size):
    return db.execute(
        """INSERT INTO originals(project_id, kind, id, filename, digest, content, created_at)
           VALUES (?, ?, ?, ?, ?, zeroblob(?), ?)""",
        (project_id, kind, source_id, filename, digest, size, timestamp()),
    ).lastrowid


def get_original(db, project_id, kind, source_id):
    row = db.execute(
        "SELECT filename, digest, content FROM originals WHERE project_id = ? AND kind = ? AND id = ?",
        (project_id, kind, source_id),
    ).fetchone()
    if row is None:
        from .errors import NotFound
        raise NotFound("Original source not found.")
    if sha256(row["content"]).hexdigest() != row["digest"]:
        raise IntegrityError("Original source SHA-256 fingerprint mismatch.")
    return dict(row)
