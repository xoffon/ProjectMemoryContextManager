from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import stat
from uuid import uuid4

from .errors import Conflict, LimitExceeded, PMCMError


def timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def identifier():
    return uuid4().hex


def json_text(value):
    try:
        return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False,
                          separators=(",", ":"))
    except (TypeError, ValueError, RecursionError) as exc:
        raise PMCMError("Expected finite JSON-compatible data.") from exc


def sha256(value):
    return hashlib.sha256(value).hexdigest()


def text(value, field, limit=256, *, empty=False):
    if not isinstance(value, str) or "\x00" in value:
        raise PMCMError(f"{field} must be text without NUL characters.")
    try:
        length = len(value.encode("utf-8"))
    except UnicodeError as exc:
        raise PMCMError(f"{field} must be valid UTF-8 text.") from exc
    if length > limit:
        raise LimitExceeded(f"{field} exceeds {limit} UTF-8 bytes.")
    if not empty and not value.strip():
        raise PMCMError(f"{field} must not be blank.")
    return value


def integer(value, field, minimum, maximum):
    if type(value) is not int or not minimum <= value <= maximum:
        raise PMCMError(f"{field} must be an integer between {minimum} and {maximum}.")
    return value


def checked_path(value, *, allow_missing=False):
    """Accept explicit user paths with real, non-link components."""
    try:
        path = Path(value).expanduser().absolute()
        if ".." in path.parts:
            raise PMCMError("Parent path components are not allowed.")
        current = Path(path.anchor)
        for component in path.parts[1:]:
            current /= component
            try:
                info = current.lstat()
            except FileNotFoundError:
                if allow_missing:
                    continue
                raise PMCMError("The selected path does not exist.") from None
            if stat.S_ISLNK(info.st_mode) or current.is_junction():
                raise PMCMError("Symbolic links and junctions are not allowed in this path.")
    except (OSError, RuntimeError, ValueError) as exc:
        raise PMCMError("Cannot inspect the selected path.") from exc
    return path


def scoped_path(root, relative, *, allow_missing=False):
    name = Path(relative)
    if name.anchor or not name.parts or ".." in name.parts:
        raise PMCMError("Expected a project-relative path without parent traversal.")
    return checked_path(Path(root) / name, allow_missing=allow_missing)


@contextmanager
def atomic_output(destination):
    path = checked_path(destination, allow_missing=True)
    temporary = path.with_name(f".pmcm-export-{identifier()}.tmp")
    created = False
    try:
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
        created = True
        with os.fdopen(fd, "wb") as stream:
            yield stream
            stream.flush()
            os.fsync(stream.fileno())
        os.link(temporary, path)
    except FileExistsError as exc:
        raise Conflict("The output file already exists.") from exc
    except OSError as exc:
        raise PMCMError("Cannot publish the selected output file.") from exc
    finally:
        if created:
            temporary.unlink()


def publish_text(destination, content):
    with atomic_output(destination) as stream:
        stream.write(content.encode("utf-8"))
    return str(checked_path(destination))
