"""Local file collection and evidence redaction policies."""

import os
from pathlib import Path
import re

_EXCLUDED_DIRS = {
    ".git", ".pmcm", ".project-memory", ".venv", "venv", "__pycache__", "node_modules",
    ".ssh", ".aws", ".gnupg", ".config", "dist", "build", ".pytest_cache",
}
_SENSITIVE_FILES = {"id_rsa", "id_ed25519", "credentials", "credentials.json", "secrets.json", ".netrc", ".npmrc"}
_SENSITIVE_SUFFIXES = {".pem", ".key", ".pfx", ".p12", ".sqlite", ".sqlite3", ".db"}
_SECRET_ASSIGNMENT = re.compile(
    r"(?i)(\b(?:api[_ -]?key|access[_ -]?token|password|secret|authorization|token)"
    r"\b(?:\s*[:=]\s*|\s+)(?:bearer\s+)?)\S+"
)
_PRIVATE_KEY = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|$)", re.S)
_SECRET_FLAGS = {"--password", "--token", "--api-key", "--secret", "--authorization", "-p"}


def excluded(name):
    folded = name.casefold()
    return (folded in _EXCLUDED_DIRS or folded in _SENSITIVE_FILES or folded.startswith(".env")
            or folded.endswith(("-wal", "-shm", "-journal"))
            or Path(folded).suffix in _SENSITIVE_SUFFIXES)


def redact(value):
    return _SECRET_ASSIGNMENT.sub(r"\1[REDACTED]", _PRIVATE_KEY.sub("[REDACTED PRIVATE KEY]", value))


def credential_values(argv):
    values = set()
    for index, arg in enumerate(argv):
        flag, separator, inline = arg.partition("=")
        if flag.lower() in _SECRET_FLAGS:
            candidate = inline if separator else argv[index + 1] if index + 1 < len(argv) else ""
            if candidate:
                values.add(candidate)
    return tuple(sorted(values, key=len, reverse=True))


def redact_values(value, credentials):
    for secret in credentials:
        value = value.replace(secret, "[REDACTED]")
    return redact(value)


def safe_command(argv):
    credentials = credential_values(argv)
    result = []
    hide = False
    for arg in argv:
        result.append("[REDACTED]" if hide else redact_values(arg, credentials))
        hide = arg.lower() in _SECRET_FLAGS
    return result


def process_environment():
    allowed = {"PATH", "SYSTEMROOT", "WINDIR", "PATHEXT", "LANG", "LC_ALL", "TMPDIR", "TEMP", "TMP"}
    return {key: value for key, value in os.environ.items() if key.upper() in allowed}
