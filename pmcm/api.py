"""Loopback-only HTTP interface sharing the standalone application services."""

import hmac
import logging
from pathlib import Path
import re
from threading import Lock
import time
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.security import HTTPBearer
from pydantic import BaseModel, ConfigDict, Field
from starlette.datastructures import Headers
from starlette.exceptions import HTTPException

from .archives import Archives
from .context import Context
from .control import Control
from .git import inspect_git
from .errors import PMCMError
from .memory_sync import MemorySync
from .opencode import OpenCode
from .opencode_api import PREFIX as OPENCODE_PREFIX, create_router as opencode_router
from .projects import Projects
from .records import Records
from .recovery import Recovery
from .requirements import Requirements
from .resources import Resources
from .sessions import Sessions
from .tasks import Tasks
from .verification import Verification

WEB = Path(__file__).with_name("web")
BODY_LIMIT = 524288
LOCAL_HOST = re.compile(r"(?:127\.0\.0\.1|localhost)(?::[0-9]{1,5})?\Z", re.I)
SECURITY_HEADERS = [
    (b"cache-control", b"no-store"),
    (b"x-content-type-options", b"nosniff"),
    (b"referrer-policy", b"no-referrer"),
    (b"content-security-policy", b"default-src 'none'; script-src 'self'; style-src 'self'; "
                                 b"connect-src 'self'; img-src 'self'; frame-ancestors 'none'; "
                                 b"base-uri 'none'; form-action 'self'"),
]


def error(status, code, message, headers=None):
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status, headers=headers)


def loopback(host):
    if host != "127.0.0.1":
        raise PMCMError("The local server must bind to 127.0.0.1.")


class LocalBoundary:
    def __init__(self, app, token):
        self.app = app
        self.credential = ("Bearer " + token).encode("ascii")
        self.audit_lock = Lock()
        self.last_audit = {}

    def audit_denial(self, reason):
        with self.audit_lock:
            now = time.monotonic()
            if now - self.last_audit.get(reason, -60) >= 30:
                self.last_audit[reason] = now
                logging.getLogger("pmcm.security").warning("Rejected local API request: %s", reason)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def private_send(message):
            if message["type"] == "http.response.start":
                message["headers"] = list(message.get("headers", [])) + SECURITY_HEADERS
            await send(message)

        headers = Headers(scope=scope)
        host = headers.get("host", "")
        origin = headers.get("origin")
        if not LOCAL_HOST.fullmatch(host) or (origin and origin != f"http://{host}"):
            self.audit_denial("origin_or_host")
            await error(403, "local_only", "Use the local PMCM address.")(scope, receive, private_send)
            return
        if scope["path"].startswith("/api/") and not scope["path"].startswith(OPENCODE_PREFIX):
            credential = headers.get("authorization", "").encode("latin-1")
            if not hmac.compare_digest(credential, self.credential):
                self.audit_denial("authentication")
                await error(401, "unauthorized", "Enter a valid local access token.",
                            {"WWW-Authenticate": "Bearer"})(scope, receive, private_send)
                return
        if scope["method"] in {"POST", "PUT", "PATCH"}:
            body = bytearray()
            more = True
            while more:
                message = await receive()
                if message["type"] == "http.disconnect":
                    return
                fragment = message.get("body", b"")
                if len(body) + len(fragment) > BODY_LIMIT:
                    await error(413, "limit_exceeded", "The request exceeds 512 KiB.")(scope, receive, private_send)
                    return
                body.extend(fragment)
                more = message.get("more_body", False)
            downstream_receive = receive

            async def replay():
                nonlocal body
                if body is not None:
                    data, body = bytes(body), None
                    return {"type": "http.request", "body": data, "more_body": False}
                return await downstream_receive()

            receive = replay
        await self.app(scope, receive, private_send)


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class ProjectInput(Input):
    name: str
    root: str
    description: str = ""


class FileInput(Input):
    path: str


class TaskInput(Input):
    title: str
    criteria: list[str]
    body: str = ""
    dependencies: list[str] = Field(default_factory=list)
    requirements: list[str] = Field(default_factory=list)
    priority: int = 100


class StatusInput(Input):
    status: str
    reason: str | None = None
    progress: int | None = None
    evidence: list[str] | None = None
    implementation: list[str] | None = None
    session_id: str | None = None


class MemoryInput(Input):
    kind: str
    title: str
    body: str = ""
    record_id: str | None = None
    session_id: str | None = None
    expected_revision: int | None = None


class SyncInput(Input):
    dry_run: bool = True
    expected: str | None = None


class ContextPolicyInput(Input):
    window: int = 65536
    reserved_output: int = 8192
    thresholds: dict[str, int] | None = None


class AssembleInput(Input):
    query: str | None = None
    task_id: str | None = None
    session_id: str | None = None
    compact: bool = False


class SessionInput(Input):
    title: str = "Project session"


class ResourcesInput(Input):
    disk_free_min: int = 0
    database_max: int = 0
    rss_max: int = 0


def create_app(store, token):
    if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9_-]{32,256}", token):
        raise PMCMError("The API token must contain 32–256 ASCII URL-safe characters.")
    app = FastAPI(title="Project Memory & Context Manager", version="1.0.0",
                  openapi_url=None, docs_url=None, redoc_url=None)
    app.add_middleware(LocalBoundary, token=token)

    @app.exception_handler(PMCMError)
    async def application_error(_request: Request, exc: PMCMError):
        return error(exc.status, exc.code, str(exc))

    @app.exception_handler(RequestValidationError)
    async def validation_error(_request: Request, exc: RequestValidationError):
        locations = ["/".join(str(part) for part in issue["loc"]) for issue in exc.errors()[:6]]
        return error(422, "validation_error", "Invalid request fields: " + ", ".join(locations))

    @app.exception_handler(HTTPException)
    async def http_error(_request: Request, exc: HTTPException):
        return error(exc.status_code, "http_error", str(exc.detail), exc.headers)

    @app.get("/", include_in_schema=False)
    def dashboard():
        return FileResponse(WEB / "index.html", media_type="text/html")

    @app.get("/app.js", include_in_schema=False)
    def script():
        return FileResponse(WEB / "app.js", media_type="text/javascript")

    @app.get("/style.css", include_in_schema=False)
    def stylesheet():
        return FileResponse(WEB / "style.css", media_type="text/css")

    api = APIRouter(prefix="/api/v1", dependencies=[Depends(HTTPBearer(auto_error=False))])
    projects = Projects(store)
    requirements = Requirements(store)
    tasks = Tasks(store)
    records = Records(store)
    context = Context(store)
    sessions = Sessions(store, context=context)
    recovery = Recovery(store)
    verification = Verification(store)
    resources = Resources(store)
    base = "/projects/{project}"

    @api.get("/openapi.json", include_in_schema=False)
    def openapi():
        return app.openapi()

    @api.get("/projects")
    def project_list():
        return projects.list()

    @api.post("/projects", status_code=201)
    def project_add(data: ProjectInput):
        return projects.add(data.name, data.root, data.description)

    @api.get("/projects/summary")
    def project_summary():
        return Control(store).portfolio()

    @api.get(base + "/overview")
    def control_overview(project: str):
        return Control(store).project(project)

    @api.get(base + "/git")
    def git_status(project: str):
        return inspect_git(projects.get(project)["root"])

    @api.get(base + "/source/{pane}")
    def control_source(project: str, pane: Literal["tasks", "sessions", "recovery", "verification"]):
        return Control(store).source(project, pane)

    @api.get(base)
    def project_status(project: str):
        value = projects.get(project)
        return value | {"overview": records.list(project, "overview", 20),
                        "current_state": records.list(project, "current_state", 20)}

    @api.get(base + "/requirements")
    def requirement_list(project: str, limit: Annotated[int, Query(ge=1, le=1000)] = 100,
                         offset: Annotated[int, Query(ge=0, le=10000000)] = 0):
        return records.list(project, "requirement", limit, offset)

    @api.post(base + "/requirements/import", status_code=201)
    def requirements_import(project: str, data: FileInput):
        return requirements.import_source(project, data.path)

    @api.get(base + "/requirements/coverage")
    def requirement_coverage(project: str, limit: Annotated[int, Query(ge=1, le=1000)] = 1000,
                             offset: Annotated[int, Query(ge=0, le=10000000)] = 0):
        return requirements.coverage(project, limit=limit, offset=offset)

    @api.get(base + "/tasks")
    def task_list(project: str, limit: Annotated[int, Query(ge=1, le=1000)] = 1000,
                  offset: Annotated[int, Query(ge=0, le=10000000)] = 0):
        return tasks.list(project, limit=limit, offset=offset)

    @api.post(base + "/tasks", status_code=201)
    def task_create(project: str, data: TaskInput):
        return tasks.create(project, **data.model_dump())

    @api.get(base + "/tasks/next")
    def task_next(project: str):
        return tasks.next(project)

    @api.patch(base + "/tasks/{task_id}")
    def task_update(project: str, task_id: str, data: StatusInput):
        return tasks.update(project, task_id, **data.model_dump())

    @api.post(base + "/memory/sync")
    def memory_sync(project: str, data: SyncInput):
        return MemorySync(store).run(project, dry_run=data.dry_run, expected=data.expected)

    @api.post(base + "/memory", status_code=201)
    def memory_put(project: str, data: MemoryInput):
        return records.put(project, **data.model_dump())

    @api.get(base + "/memory/{kind}/{record_id}")
    def memory_get(project: str, kind: str, record_id: str):
        return records.get(project, kind, record_id)

    @api.get(base + "/search")
    def search(project: str, q: Annotated[str, Query(min_length=1, max_length=512)], kind: str | None = None,
               session_id: str | None = None, limit: Annotated[int, Query(ge=1, le=200)] = 20):
        return records.search(project, q, kind=kind, session_id=session_id, limit=limit)

    @api.get(base + "/context")
    def context_status(project: str):
        return context.status(project)

    @api.put(base + "/context")
    def context_configure(project: str, data: ContextPolicyInput):
        return context.configure(project, **data.model_dump())

    @api.post(base + "/context/assemble")
    def context_assemble(project: str, data: AssembleInput):
        return context.assemble(project, **data.model_dump())

    @api.get(base + "/sessions")
    def session_list(project: str):
        return sessions.list(project)

    @api.post(base + "/sessions", status_code=201)
    def session_start(project: str, data: SessionInput):
        return sessions.start(project, data.title)

    @api.post(base + "/sessions/{session_id}/rollover")
    def session_rollover(project: str, session_id: str, data: SessionInput):
        return sessions.rollover(project, session_id, data.title)

    @api.get(base + "/recovery")
    def recovery_status(project: str):
        return recovery.analyze(project)

    @api.get(base + "/checkpoints")
    def checkpoint_list(project: str):
        return recovery.history(project)

    @api.post(base + "/checkpoints", status_code=201)
    def checkpoint_create(project: str):
        return recovery.checkpoint(project)

    @api.get(base + "/handoff")
    def handoff_export(project: str, session_id: str | None = None):
        return recovery.handoff(project, session_id=session_id)

    @api.get(base + "/verification")
    def verification_status(project: str):
        return verification.report(project)

    @api.get(base + "/resources")
    def resource_status(project: str):
        return resources.status(project)

    @api.put(base + "/resources")
    def resource_configure(project: str, data: ResourcesInput):
        return resources.configure(project, **data.model_dump())

    @api.get(base + "/integrations/opencode")
    def opencode_status(project: str):
        return OpenCode(store).status(project)

    app.include_router(api)
    app.include_router(opencode_router(store))
    return app
