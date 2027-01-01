"""Project-scoped OpenCode bridge and deterministic context selection."""

from datetime import datetime, timezone
import hmac
import json
import os
from pathlib import Path
import re
import secrets
from urllib.parse import urlsplit

from .context import SECURITY, policy_for
from .errors import Conflict, PMCMError
from .projects import require_project
from .records import get_record, put_record, record_view, search_records
from .recovery import Recovery, last_checkpoint
from .security import excluded, redact_values
from .store import append_event
from .tasks import accepted_requirement, next_task, ordered_tasks, task_graph
from .util import integer, json_text, publish_text, scoped_path, sha256, text, timestamp

CLIENT_VERSION = "2.5.1"
PROTOCOL_VERSION = 1
PLUGIN = Path(__file__).with_name("opencode_plugin") / "index.js"
CODE = re.compile(r"[A-Za-z0-9_.:/@+-]{1,192}\Z")
SESSION_EVENTS = {
    "session.created": "idle", "session.reopened": "idle", "session.execution.started": "running",
    "session.execution.succeeded": "idle", "session.execution.failed": "failed",
    "session.execution.interrupted": "interrupted", "session.model.selected": None,
    "session.compaction.started": "compacting", "session.compaction.ended": "running",
    "session.compaction.failed": "failed", "provider.issue": "waiting_for_provider", "session.archived": "archived",
}
CHECKPOINT_EVENTS = {"session.execution.succeeded", "session.execution.interrupted", "session.compaction.ended"}
TYPES = set(SESSION_EVENTS) | {
    "connected", "heartbeat", "usage", "file.changed", "test.observed", "message.user", "message.assistant",
    "note", "context.delivered", "context.observed",
}
CONTEXT_TYPES = {"overview", "current_state", "next_action", "decision", "progress", "issue",
                 "note", "opencode_message", "requirement", "task"}
TOKEN_FIELDS = ("input", "output", "reasoning", "cache_read", "cache_write")


class BridgeDenied(PMCMError):
    code = "opencode_unauthorized"
    status = 401


def loopback_url(value):
    text(value, "PMCM loopback URL", 256)
    try:
        endpoint = urlsplit(value)
        if (endpoint.scheme != "http" or endpoint.hostname not in {"127.0.0.1", "localhost"}
                or not endpoint.port or endpoint.username is not None or endpoint.password is not None
                or endpoint.path not in {"", "/"} or endpoint.query or endpoint.fragment):
            raise ValueError
    except ValueError as exc:
        raise PMCMError("Use an HTTP loopback PMCM address with an explicit port.") from exc
    return f"http://127.0.0.1:{endpoint.port}"


def label(value, field):
    if not isinstance(value, str) or not CODE.fullmatch(value):
        raise PMCMError(f"Invalid {field}.")
    return value


def digest_key(value):
    return sha256(value.encode())[:40]


def lookup(db, project_id, kind, record_id):
    row = db.execute("SELECT * FROM records WHERE project_id=? AND kind=? AND id=?",
                     (project_id, kind, record_id)).fetchone()
    return record_view(row) if row else None


def recent(db, project_id, kind, limit):
    return [record_view(row) for row in db.execute(
        """SELECT * FROM records WHERE project_id=? AND kind=?
           ORDER BY created_at DESC,id LIMIT ?""", (project_id, kind, limit)
    )]


def settings(db, project, value):
    payload = project["settings"] | {"opencode": value}
    db.execute("UPDATE projects SET settings=?,updated_at=? WHERE id=?",
               (json_text(payload), timestamp(), project["id"]))


def write_once(target, body):
    if target.exists():
        if target.read_text(encoding="utf-8") != body:
            raise Conflict(f"An existing {target.name} differs. Preserve it and choose an unused project plugin path.")
    else:
        publish_text(target, body)


def secure_parent(root, relative):
    folder = scoped_path(root, relative, allow_missing=True)
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    return scoped_path(root, relative)


def ensure_token(path):
    if not path.exists():
        try:
            publish_text(path, secrets.token_urlsafe(36) + "\n")
        except Conflict:
            pass
    if os.name == "posix" and path.stat().st_mode & 0o077:
        raise Conflict("The OpenCode bridge credential file must be private to the local user.")
    return label(path.read_text(encoding="utf-8").strip(), "bridge credential")


def safe_text(value, limit, token):
    value = text(value, "Source text", limit, empty=True)
    return redact_values(value, (token,))


def operation_state(value, *, now):
    reported = value.get("state")
    if reported in {"running", "compacting", "waiting_for_provider"}:
        elapsed = now - datetime.fromisoformat(value["last_seen"])
        if elapsed.total_seconds() > 90:
            return "unconfirmed"
    return reported


def packet_size(packet):
    serialized = json_text(packet)
    for char in "<>&":
        serialized = serialized.replace(char, f"\\u{ord(char):04x}")
    return len(serialized.encode("utf-8"))


class OpenCode:
    def __init__(self, store):
        self.store = store

    def enable(self, selector, endpoint, *, archive=False, context_bytes=4096, checkpoint_seconds=30):
        endpoint = loopback_url(endpoint)
        integer(context_bytes, "Context insertion limit", 512, 16_384)
        integer(checkpoint_seconds, "Checkpoint interval", 10, 86_400)
        with self.store.transaction() as db:
            project = require_project(db, selector)
        project_id = project["id"]
        if self.store.path.parent.is_relative_to(Path(project["root"])):
            raise Conflict("Choose a PMCM database directory outside the registered source root before enabling OpenCode.")
        plugin_folder = secure_parent(project["root"], ".opencode/plugins/pmcm")
        plugin_path = scoped_path(project["root"], ".opencode/plugins/pmcm/index.js", allow_missing=True)
        profile_path = scoped_path(project["root"], ".opencode/plugins/pmcm/bridge.json", allow_missing=True)
        credential_dir = secure_parent(self.store.path.parent, "opencode-credentials")
        token_path = scoped_path(credential_dir, project_id + ".token", allow_missing=True)
        profile = json_text({"protocol": PROTOCOL_VERSION, "endpoint": endpoint, "project_id": project_id,
                             "root": project["root"], "credential_file": str(token_path)}) + "\n"
        # Preflight existing files before publishing any plugin settings.
        plugin = PLUGIN.read_text(encoding="utf-8")
        for file, content in ((plugin_path, plugin), (profile_path, profile)):
            if file.exists() and file.read_text(encoding="utf-8") != content:
                raise Conflict(f"An existing {file.name} differs from the bundled OpenCode plugin.")
        token = ensure_token(token_path)
        write_once(plugin_path, plugin)
        write_once(profile_path, profile)
        with self.store.transaction(write=True) as db:
            current = require_project(db, project_id)
            if current["root"] != project["root"]:
                raise Conflict("Project root changed during activation.")
            settings(db, current, {"enabled": True, "token_digest": sha256(token.encode()), "endpoint": endpoint,
                                   "archive_text": archive, "context_bytes": context_bytes,
                                   "checkpoint_seconds": checkpoint_seconds})
            append_event(db, project_id, "opencode.enabled", {"protocol": PROTOCOL_VERSION})
        return {"enabled": True, "project_id": project_id, "plugin": str(plugin_folder), "endpoint": endpoint,
                "archive_text": archive}

    def disable(self, selector):
        with self.store.transaction(write=True) as db:
            project = require_project(db, selector)
            previous = project["settings"].get("opencode", {})
            if previous.get("enabled"):
                settings(db, project, previous | {"enabled": False})
                append_event(db, project["id"], "opencode.disabled")
        return {"enabled": False, "project_id": project["id"]}

    @staticmethod
    def authorize(db, project_id, root, version, token):
        from .errors import NotFound

        if version != CLIENT_VERSION:
            raise BridgeDenied("This OpenCode version has no activated bridge contract.")
        try:
            project = require_project(db, project_id)
        except NotFound:
            raise BridgeDenied("OpenCode bridge authorization failed.") from None
        config = project["settings"].get("opencode", {})
        if (project["id"] != project_id or project["root"] != root or not config.get("enabled")
                or not isinstance(token, str) or len(token) > 256
                or not hmac.compare_digest(config.get("token_digest", ""), sha256(token.encode()))):
            raise BridgeDenied("OpenCode bridge authorization failed.")
        return project, config

    def ingest(self, project_id, root, version, token, events):
        if not isinstance(events, list) or not 1 <= len(events) <= 32:
            raise PMCMError("Send between 1 and 32 OpenCode observations.")
        accepted = duplicates = 0
        checkpoint = False
        with self.store.transaction(write=True) as db:
            project, config = self.authorize(db, project_id, root, version, token)
            for event in events:
                outcome = self.store_event(db, project, config, token, event)
                if outcome is None:
                    duplicates += 1
                else:
                    accepted += 1
                    checkpoint |= outcome in CHECKPOINT_EVENTS
            if accepted:
                old = lookup(db, project_id, "opencode_connection", "local")
                meta = {"last_seen": timestamp(), "client": version}
                put_record(db, project_id, "opencode_connection", "OpenCode bridge", record_id="local",
                           metadata=meta, expected_revision=old["revision"] if old else 0, audit=False)
            if checkpoint:
                previous = last_checkpoint(db, project_id)
                checkpoint = not previous or (
                    datetime.now(timezone.utc) - datetime.fromisoformat(previous["created_at"])
                ).total_seconds() >= config["checkpoint_seconds"]
        outcome = None
        if checkpoint:
            try:
                result = Recovery(self.store).checkpoint(project_id)
                outcome = {"status": result["status"], "id": result.get("id")}
            except PMCMError as exc:
                outcome = {"status": "unavailable", "code": exc.code}
        return {"accepted": accepted, "duplicates": duplicates, "checkpoint": outcome, "archive_text": config["archive_text"]}

    @staticmethod
    def observed_session(db, project_id, session, kind, model=None, mark_task=None):
        previous = lookup(db, project_id, "opencode_session", session)
        data = previous["metadata"].copy() if previous else {"state": "observed"}
        state = SESSION_EVENTS.get(kind)
        if state:
            data["state"] = state
        if model:
            data["model"] = model
        if mark_task is not None:
            data["task_id"] = mark_task
        data["last_seen"] = timestamp()
        data["last_event"] = kind
        return put_record(db, project_id, "opencode_session", "OpenCode session", record_id=session,
                          metadata=data, audit=False)

    def store_event(self, db, project, config, token, event):
        project_id = project["id"]
        event_id = label(event.get("id"), "event ID")
        record_id = digest_key(event_id)
        kind = event.get("type")
        if kind not in TYPES:
            raise PMCMError("Unsupported OpenCode observation type.")
        if lookup(db, project_id, "opencode_event", record_id):
            return None
        session = event.get("session")
        if session is not None:
            label(session, "session ID")
        elif kind in SESSION_EVENTS or kind in {"usage", "test.observed", "note", "context.delivered",
                                                 "message.user", "message.assistant", "context.observed"}:
            raise PMCMError("The OpenCode observation needs a session ID.")
        model = event.get("model")
        if model is not None:
            label(model, "model reference")
        if kind == "heartbeat":
            return kind
        details = {"type": kind, "session": session, "event_id": event_id, "model": model,
                   "observed_at": timestamp()}
        body = ""
        if kind == "usage":
            tokens = event.get("tokens") or {}
            details["tokens"] = {key: integer(tokens[key], key, 0, 100_000_000)
                                 for key in TOKEN_FIELDS if tokens.get(key) is not None}
            if not details["tokens"]:
                return kind
        if kind == "file.changed":
            name = event.get("path") or ""
            if not name or any(excluded(part) for part in Path(name).parts):
                return kind
            scoped_path(project["root"], name, allow_missing=True)
            details["file"] = name
        if kind == "test.observed":
            outcome = event.get("exit_code")
            details["exit_code"] = integer(outcome, "Test exit code", -255, 255) if outcome is not None else None
            details["verification"] = "observed_only"
        task_id = None
        if kind in {"context.delivered", "context.observed"}:
            details["estimated_tokens"] = integer(event.get("estimated_tokens", 0), "Estimated context", 0, 16_384)
            capacity = event.get("capacity") or {}
            details["capacity"] = {
                key: integer(capacity[key], key, 0, 10_000_000) for key in ("window", "reserved_output", "existing", "budget")
                if capacity.get(key) is not None
            }
            source = capacity.get("capacity_source")
            if source in {"opencode_model", "pmcm_policy"}:
                details["capacity"]["capacity_source"] = source
            details["capacity"]["method"] = "utf8_bytes"
            task_id = event.get("task_id")
            if task_id:
                get_record(db, project_id, "task", task_id)
        if kind in {"message.user", "message.assistant"}:
            if not config["archive_text"]:
                return kind
            body = safe_text(event.get("text", ""), 16_384, token)
            if body:
                put_record(db, project_id, "opencode_message", kind.rsplit(".",1)[-1].capitalize(), body,
                           metadata={"opencode_session": session}, record_id=record_id,
                           source=f"opencode/{session}/{event_id}", audit=False)
        if kind == "note":
            note_kind = event.get("note_kind")
            if note_kind not in {"decision", "progress", "note"}:
                raise PMCMError("Choose decision, progress or note.")
            title = safe_text(event.get("title"), 512, token)
            body = safe_text(event.get("text"), 16_384, token)
            put_record(db, project_id, note_kind, title, body, record_id=record_id,
                       source=f"opencode/{session}/{event_id}",
                       metadata={"origin": "opencode", "opencode_session": session, "observed_only": True}, audit=False)
        if session is not None and (kind in SESSION_EVENTS or kind in {"usage", "context.delivered", "context.observed"}):
            self.observed_session(db, project_id, session, kind, model, mark_task=task_id)
        put_record(db, project_id, "opencode_event", kind, record_id=record_id, metadata=details, audit=False)
        append_event(db, project_id, "opencode.observed", {"event_id": event_id, "type": kind, "opencode_session": session})
        return kind

    @staticmethod
    def continuation(db, project_id):
        graph = task_graph(db, project_id)
        task = next_task(graph)
        latest = next((item for item in sorted(graph.values(), key=lambda item: (item["created_at"], item["id"]), reverse=True)
                       if item["metadata"]["status"] == "VERIFIED" and item["metadata"].get("evidence")
                       and all(accepted_requirement(db, project_id, item, get_record(db, project_id, "requirement", rid))
                               for rid in item["metadata"]["requirements"])), None)
        blocked = [item for item in ordered_tasks(graph) if item["metadata"]["status"] in {"BLOCKED", "FAILED"}]
        return task, latest, blocked

    def build_context(self, project_id, root, version, token, request):
        session = label(request["session"], "session ID")
        prompt = safe_text(request.get("query") or "", 512, token)
        used = integer(request.get("existing_tokens", 0), "Existing context estimate", 0, 10_000_000)
        reported_window = request.get("model_window")
        reported_output = request.get("model_output")
        with self.store.transaction() as db:
            project, config = self.authorize(db, project_id, root, version, token)
            policy = policy_for(project)
            window = min(policy["window"], reported_window) if reported_window else policy["window"]
            reserve = min(window-1, reported_output if reported_output is not None else policy["reserved_output"])
            limit = max(0, min(config["context_bytes"], window - reserve - used - 512))
            task, verified, _ = self.continuation(db, project_id)
            capacity = {"window": window, "reserved_output": reserve, "existing": used, "budget": limit,
                        "method": "utf8_bytes", "capacity_source": "opencode_model" if reported_window else "pmcm_policy"}
            if limit == 0:
                return {"state": "insufficient_capacity", "capacity": capacity, "packet": [], "task_id": task["id"] if task else None}
            packet = [{"reference": "security/pmcm", "text": SECURITY}]
            refs = {"security/pmcm"}
            policies = recent(db, project_id, "security_policy", 101)
            if len(policies) > 100:
                return {"state": "mandatory_context_exceeds_budget", "capacity": capacity, "packet": [],
                        "task_id": task["id"] if task else None}
            for row in policies:
                packet.append({"reference": "security_policy/" + row["id"], "text": redact_values(row["body"], (token,))})
                refs.add(packet[-1]["reference"])
            if task:
                details = task["metadata"]
                task_text = "\n".join([task["title"], task["body"], "Status: " + details["status"], *details["criteria"]])
                packet.append({"reference": "task/" + task["id"], "text": redact_values(task_text, (token,))})
                refs.add(packet[-1]["reference"])
                for rid in details["requirements"]:
                    req = get_record(db, project_id, "requirement", rid)
                    packet.append({"reference": "requirement/" + rid, "text": redact_values(req["body"], (token,))})
                    refs.add(packet[-1]["reference"])
            if packet_size(packet) > limit:
                return {"state": "mandatory_context_exceeds_budget", "capacity": capacity, "packet": [],
                        "task_id": task["id"] if task else None, "omitted": sorted(refs)}
            optional = {}
            if verified:
                optional["task/" + verified["id"]] = "Last accepted task: " + verified["title"] + (
                    "\nEvidence: " + ", ".join(verified["metadata"]["evidence"]))
            for kind in ("current_state", "next_action", "decision"):
                for row in recent(db, project_id, kind, 2):
                    optional[kind + "/" + row["id"]] = row["body"]
            query = prompt if prompt.casefold().strip() not in {"continue", "devam et"} else ""
            query = query or (task["title"][:256] if task else "")
            if re.search(r"[^\W_]", query):
                for hit in search_records(db, project_id, query, limit=12):
                    if hit["kind"] in CONTEXT_TYPES:
                        optional.setdefault(hit["kind"] + "/" + hit["id"], hit["excerpt"])
            seen = {" ".join(item["text"].split()).casefold() for item in packet}
            omitted = []
            for ref, raw in optional.items():
                body = redact_values(raw, (token,)).strip()
                key = " ".join(body.split()).casefold()
                if ref in refs or not body or key in seen:
                    continue
                candidate = {"reference": ref, "text": body}
                if packet_size([*packet, candidate]) > limit:
                    omitted.append(ref)
                else:
                    packet.append(candidate)
                    seen.add(key)
        return {"state": "ready", "capacity": capacity, "packet": packet, "task_id": task["id"] if task else None,
                "verified_task_id": verified["id"] if verified else None, "omitted": omitted,
                "session": session, "estimated_tokens": packet_size(packet)}

    def search(self, project_id, root, version, token, query):
        query = safe_text(query, 512, token)
        with self.store.transaction() as db:
            self.authorize(db, project_id, root, version, token)
            return [{"id": row["id"], "kind": row["kind"], "source": row["source"],
                     "excerpt": redact_values(row["excerpt"], (token,))}
                    for row in search_records(db, project_id, query, limit=12) if row["kind"] in CONTEXT_TYPES]

    def status(self, selector):
        with self.store.transaction() as db:
            project = require_project(db, selector)
            pid = project["id"]
            config = project["settings"].get("opencode", {})
            connection = lookup(db, pid, "opencode_connection", "local")
            seen = connection["metadata"]["last_seen"] if connection else None
            now = datetime.now(timezone.utc)
            fresh = bool(seen and (now - datetime.fromisoformat(seen)).total_seconds() <= 90)
            state = "connected" if fresh else "last_seen" if seen else "awaiting_connection"
            sessions = [{"id": item["id"], **item["metadata"],
                         "activity": operation_state(item["metadata"], now=now)}
                        for item in recent(db, pid, "opencode_session", 100)]
            task, latest, blocked = self.continuation(db, pid)
            point = last_checkpoint(db, pid)
            events = recent(db, pid, "opencode_event", 30)
            count = db.execute(
                """SELECT count(*) FROM records WHERE project_id=? AND kind='opencode_event'
                   AND json_extract(metadata,'$.type')='usage'""", (pid,),
            ).fetchone()[0]
            usage = {field: db.execute(
                """SELECT sum(json_extract(metadata, ?)) FROM records WHERE project_id=? AND kind='opencode_event'
                   AND json_extract(metadata,'$.type')='usage'""", (f"$.tokens.{field}", pid),
            ).fetchone()[0] for field in TOKEN_FIELDS}
            return {"enabled": bool(config.get("enabled")), "connection": state if config.get("enabled") else "disabled",
                    "last_seen": seen, "client": connection["metadata"]["client"] if connection else None,
                    "sessions": sessions, "latest": sessions[0] if sessions else None,
                    "events": [item["metadata"] for item in events], "usage": usage,
                    "usage_source": "provider_reported" if count else "unavailable", "usage_samples": count,
                    "task": task, "verified_task": latest, "blocked": [item["id"] for item in blocked],
                    "checkpoint": point["id"] if point else None,
                    "next_actions": ["Resume " + task["title"]] if task else [],
                    "estimated_context": next((item["metadata"]["estimated_tokens"] for item in events
                                               if item["metadata"]["type"] == "context.delivered"), None),
                    "context": next((item["metadata"] for item in events
                                     if item["metadata"]["type"] in {"context.delivered", "context.observed"}), None),
                    "measured_savings": None}
