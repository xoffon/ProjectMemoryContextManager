"""Narrow OpenCode bridge routes with per-project credentials."""

from typing import Annotated

from fastapi import APIRouter, Header
from pydantic import BaseModel, ConfigDict, Field

from .opencode import BridgeDenied, OpenCode

PREFIX = "/api/v1/opencode/"


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Scope(Input):
    root: str = Field(min_length=1, max_length=2048)
    version: str = Field(min_length=1, max_length=32)


class Event(Input):
    id: str = Field(min_length=1, max_length=192)
    type: str = Field(min_length=1, max_length=64)
    session: str | None = None
    model: str | None = None
    text: str | None = Field(default=None, max_length=16_384)
    title: str | None = Field(default=None, max_length=512)
    note_kind: str | None = None
    path: str | None = Field(default=None, max_length=2048)
    exit_code: int | None = None
    tokens: dict[str, int] | None = Field(default=None, max_length=5)
    estimated_tokens: int | None = None
    capacity: dict[str, int | str] | None = Field(default=None, max_length=6)
    task_id: str | None = None


class Ingest(Scope):
    events: list[Event] = Field(min_length=1, max_length=32)


class ContextRequest(Scope):
    session: str = Field(min_length=1, max_length=192)
    query: str = Field(default="", max_length=512)
    existing_tokens: int = Field(default=0, ge=0, le=10_000_000)
    model_window: int | None = Field(default=None, ge=512, le=1048576)
    model_output: int | None = Field(default=None, ge=0, le=1048576)


class SearchRequest(Scope):
    query: str = Field(min_length=1, max_length=512)


def credential(authorization):
    if not authorization or not authorization.startswith("Bearer "):
        raise BridgeDenied("OpenCode bridge authorization failed.")
    return authorization[7:]


def create_router(store):
    router = APIRouter(prefix=PREFIX.rstrip("/"))
    service = OpenCode(store)
    auth = Annotated[str | None, Header()]

    @router.post("/{project_id}/events")
    def events(project_id: str, body: Ingest, authorization: auth = None):
        return service.ingest(project_id, body.root, body.version, credential(authorization),
                              [item.model_dump(exclude_none=True) for item in body.events])

    @router.post("/{project_id}/context")
    def context(project_id: str, body: ContextRequest, authorization: auth = None):
        return service.build_context(project_id, body.root, body.version, credential(authorization), body.model_dump())

    @router.post("/{project_id}/search")
    def search(project_id: str, body: SearchRequest, authorization: auth = None):
        return service.search(project_id, body.root, body.version, credential(authorization), body.query)

    return router
