"""Read-only Git inspection of an explicitly registered repository root."""

import os
from pathlib import Path
import shutil

from .errors import PMCMError
from .processes import capture
from .security import excluded, process_environment
from .util import checked_path


def inspect_git(root):
    root = checked_path(root)
    metadata = root / ".git"
    if metadata.is_symlink() or metadata.is_junction():
        return {"available": False, "reason": "External Git metadata is outside the project boundary."}
    if not metadata.is_dir():
        return {"available": False, "reason": "No repository metadata directory at the registered root."}
    for name in ("config", "HEAD", "index", "objects", "refs"):
        item = metadata / name
        if item.is_symlink() or item.is_junction():
            return {"available": False, "reason": "Linked Git metadata is excluded."}
    for path in ("commondir", "objects/info/alternates"):
        component = metadata / path
        if component.exists() or component.is_symlink():
            return {"available": False, "reason": "Git storage references outside the registered root are excluded."}
    if not shutil.which("git"):
        return {"available": False, "reason": "Git is not available."}
    environment = process_environment() | {"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
                                            "GIT_TERMINAL_PROMPT": "0", "GIT_OPTIONAL_LOCKS": "0"}

    def read(*args):
        try:
            result = capture(["git", "--no-optional-locks", "-c", "core.fsmonitor=false", "-c",
                              "core.untrackedCache=false", "-C", str(root), *args],
                             root, 5, environment, limit=262144)
        except OSError as exc:
            raise PMCMError("Git inspection could not start.") from exc
        return result["stdout"] if result["status"] == "PASSED" and not result["truncated"] else None

    configuration = read("config", "--local", "--no-includes", "--null", "--name-only", "--list")
    if configuration is None or any(
        key.lower().startswith((b"include.", b"includeif.", b"filter."))
        for key in configuration.split(b"\0")
    ):
        return {"available": False, "reason": "Git configuration includes external programs or files."}
    top = read("rev-parse", "--show-toplevel")
    if top is None or Path(os.fsdecode(top).strip()) != root:
        return {"available": False, "reason": "Git could not confirm the registered repository boundary."}
    branch = read("symbolic-ref", "--quiet", "--short", "HEAD")
    commit = read("rev-parse", "--verify", "HEAD")
    output = read("status", "--porcelain=v1", "-z", "--no-renames",
                  "--untracked-files=normal", "--ignore-submodules=all")
    changes = []
    if output is not None:
        for item in filter(None, output.split(b"\0")):
            path = os.fsdecode(item[3:]).rstrip("/")
            if not any(excluded(part) for part in Path(path).parts):
                changes.append({"status": item[:2].decode("ascii"), "path": path})
    return {"available": True, "branch": branch.decode(errors="replace").strip() if branch else None,
            "commit": commit.decode(errors="replace").strip() if commit else None, "changes": changes,
            "dirty": bool(output) if output is not None else None, "complete": output is not None}
