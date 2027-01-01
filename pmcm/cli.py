"""Typer commands for standalone PMCM use."""

import json
import os
from pathlib import Path
import platform
import secrets
import sys
import time
from typing import Annotated

import typer

from .archives import Archives
from .backup import Backup
from .context import Context
from .errors import PMCMError
from .git import inspect_git
from .memory_sync import MemorySync
from .opencode import OpenCode
from .projects import Projects
from .records import Records, markdown
from .recovery import Recovery
from .requirements import Requirements
from .resources import Resources
from .sessions import Sessions
from .store import Store
from .tasks import Tasks
from .verification import Verification

app = typer.Typer(help="Manage local project memory and continuation context.", no_args_is_help=True,
                  pretty_exceptions_enable=False, add_completion=False)
project_app = typer.Typer()
req_app = typer.Typer()
task_app = typer.Typer()
context_app = typer.Typer()
memory_app = typer.Typer()
session_app = typer.Typer()
handoff_app = typer.Typer()
archive_app = typer.Typer()
git_app = typer.Typer()
resource_app = typer.Typer()
opencode_app = typer.Typer()
for name, group in (
    ("project", project_app), ("requirements", req_app), ("task", task_app),
    ("context", context_app), ("memory", memory_app), ("session", session_app),
    ("handoff", handoff_app), ("archive", archive_app), ("git", git_app), ("resources", resource_app),
    ("opencode", opencode_app),
):
    app.add_typer(group, name=name, no_args_is_help=True)

Selection = Annotated[str, typer.Option("--project", "-p", help="Project ID or registered name.")]


def output(value):
    typer.echo(json.dumps(value, indent=2, ensure_ascii=True))


def store(ctx):
    return Store(ctx.find_root().obj)


@app.callback()
def root(ctx: typer.Context, db: Annotated[Path | None, typer.Option(help="Local memory database path.")] = None):
    ctx.obj = db


@app.command()
def doctor(ctx: typer.Context):
    """Check local storage, SQLite, FTS5 and Python."""
    output(store(ctx).doctor() | {"python": platform.python_version(), "platform": platform.system()})


@app.command()
def dashboard(ctx: typer.Context, host: str = "127.0.0.1", port: int = 8765):
    """Serve the authenticated API and dashboard on loopback."""
    from .api import create_app, loopback
    import uvicorn

    loopback(host)
    if not 1 <= port <= 65535:
        raise PMCMError("Port must be between 1 and 65535.")
    token = os.environ.get("PMCM_API_TOKEN") or secrets.token_urlsafe(32)
    server = create_app(store(ctx), token)
    if not os.environ.get("PMCM_API_TOKEN"):
        typer.echo(f"Dashboard access token: {token}", err=True)
    uvicorn.run(server, host=host, port=port, access_log=False)


@project_app.command("add")
def project_add(ctx: typer.Context, name: str, root_path: Path, description: str = "", sync_memory: bool = False):
    database = store(ctx)
    project = Projects(database).add(name, root_path, description)
    if sync_memory:
        try:
            report = MemorySync(database).run(project["id"], dry_run=False)
        except PMCMError as exc:
            output({"project": project, "synchronization_error": {"code": exc.code, "message": str(exc)}})
            raise typer.Exit(code=1) from exc
        output({"project": project, "synchronization": report})
        if not report["applied"]:
            raise typer.Exit(code=1)
    else:
        output(project)


@project_app.command("list")
def project_list(ctx: typer.Context):
    output(Projects(store(ctx)).list())


@project_app.command("status")
def project_status(ctx: typer.Context, project: Selection):
    output(Projects(store(ctx)).get(project))


@project_app.command("set-status")
def project_set_status(ctx: typer.Context, project: Selection, status: str):
    output(Projects(store(ctx)).set_status(project, status))


@req_app.command("import")
def requirements_import(ctx: typer.Context, project: Selection, filename: Path):
    output(Requirements(store(ctx)).import_source(project, filename))


@req_app.command("list")
def requirements_list(ctx: typer.Context, project: Selection, limit: int = 100, offset: int = 0):
    output(Records(store(ctx)).list(project, "requirement", limit, offset))


@req_app.command("coverage")
def requirements_coverage(ctx: typer.Context, project: Selection):
    output(Requirements(store(ctx)).coverage(project))


@req_app.command("amend")
def requirements_amend(ctx: typer.Context, project: Selection, requirement_id: str, body: str,
                       rationale: str, expected_revision: int):
    output(Requirements(store(ctx)).amend(project, requirement_id, body, rationale, expected_revision))


@req_app.command("decompose")
def requirements_decompose(ctx: typer.Context, project: Selection, parent: str, requirement_id: str,
                           body: str, rationale: str):
    output(Requirements(store(ctx)).decompose(project, parent, requirement_id, body, rationale))


@task_app.command("create")
def task_create(ctx: typer.Context, project: Selection, title: str,
                criterion: Annotated[list[str], typer.Option("--criterion")],
                requirement: Annotated[list[str] | None, typer.Option("--requirement")] = None,
                depends_on: Annotated[list[str] | None, typer.Option("--depends-on")] = None,
                priority: int = 100, description: str = ""):
    output(Tasks(store(ctx)).create(project, title, criterion, requirements=requirement,
                                    dependencies=depends_on, priority=priority, body=description))


@task_app.command("list")
def task_list(ctx: typer.Context, project: Selection):
    output(Tasks(store(ctx)).list(project))


@task_app.command("next")
def task_next(ctx: typer.Context, project: Selection):
    output(Tasks(store(ctx)).next(project))


@task_app.command("dependencies")
def task_dependencies(ctx: typer.Context, project: Selection, task_id: str,
                      dependency: Annotated[list[str] | None, typer.Option("--dependency")] = None):
    output(Tasks(store(ctx)).dependencies(project, task_id, dependency))


@task_app.command("update")
def task_update(ctx: typer.Context, project: Selection, task_id: str, status: str, reason: str | None = None,
                progress: int | None = None, session: str | None = None,
                evidence: Annotated[list[str] | None, typer.Option("--evidence")] = None,
                implementation: Annotated[list[str] | None, typer.Option("--implementation")] = None):
    output(Tasks(store(ctx)).update(project, task_id, status.upper(), reason=reason, progress=progress,
                                    session_id=session, evidence=evidence, implementation=implementation))


@context_app.command("configure")
def context_configure(ctx: typer.Context, project: Selection, window: int = 65536, reserved_output: int = 8192,
                      monitor: int = 50, checkpoint: int = 65, compact: int = 75, rollover: int = 85,
                      avoid_expensive: int = 90):
    output(Context(store(ctx)).configure(project, window, reserved_output, {
        "monitor": monitor, "checkpoint": checkpoint, "compact": compact, "rollover": rollover,
        "avoid_expensive": avoid_expensive,
    }))


@context_app.command("status")
def context_status(ctx: typer.Context, project: Selection):
    output(Context(store(ctx)).status(project))


@context_app.command("assemble")
def context_assemble(ctx: typer.Context, project: Selection, query: str | None = None,
                     task: str | None = None, session: str | None = None):
    output(Context(store(ctx)).assemble(project, query=query, task_id=task, session_id=session))


@context_app.command("compact")
def context_compact(ctx: typer.Context, project: Selection, query: str | None = None,
                    task: str | None = None, session: str | None = None):
    output(Context(store(ctx)).assemble(project, query=query, task_id=task, session_id=session, compact=True))


@memory_app.command("sync")
def memory_sync(ctx: typer.Context, project: Selection, apply: bool = False, expected: str | None = None):
    """Preview source memory changes. Use --apply to publish the conflict-free plan."""
    report = MemorySync(store(ctx)).run(project, dry_run=not apply, expected=expected)
    output(report)
    if apply and not report["applied"]:
        raise typer.Exit(code=1)


@memory_app.command("sync-policy")
def memory_sync_policy(ctx: typer.Context, project: Selection, max_files: int = 1200, max_total_mib: int = 96):
    """Set the selected project's limits for scanning registered memory sources."""
    output(MemorySync(store(ctx)).configure(project, max_files=max_files, max_total_mib=max_total_mib))


@memory_app.command("put")
def memory_put(ctx: typer.Context, project: Selection, kind: str, title: str, body: str = "",
               record_id: str | None = None, revision: int | None = None, session: str | None = None):
    output(Records(store(ctx)).put(project, kind, title, body, record_id=record_id,
                                   expected_revision=revision, session_id=session))


@memory_app.command("show")
def memory_show(ctx: typer.Context, project: Selection, kind: str, record_id: str, as_markdown: bool = False):
    record = Records(store(ctx)).get(project, kind, record_id)
    if as_markdown:
        typer.echo(markdown(record), nl=False)
    else:
        output(record)


@memory_app.command("search")
def memory_search(ctx: typer.Context, project: Selection, query: str, kind: str | None = None,
                  session: str | None = None, limit: int = 20):
    output(Records(store(ctx)).search(project, query, kind=kind, session_id=session, limit=limit))


@memory_app.command("events")
def memory_events(ctx: typer.Context, project: Selection, after: int = 0, limit: int = 100):
    output(Records(store(ctx)).events(project, after=after, limit=limit))


@memory_app.command("checkpoint")
def memory_checkpoint(ctx: typer.Context, project: Selection, periodic: bool = False, watch: bool = False):
    database = store(ctx)
    recovery = Recovery(database)
    if not watch:
        output(recovery.checkpoint(project, periodic=periodic))
        return
    while True:
        interval = Projects(database).get(project)["settings"].get("checkpoint", {}).get("interval_seconds", 0)
        if not interval:
            raise PMCMError("Configure a positive checkpoint interval before starting watch mode.")
        typer.echo(json.dumps(recovery.checkpoint(project, periodic=True), ensure_ascii=True))
        time.sleep(min(interval, 60))


@memory_app.command("checkpoint-policy")
def checkpoint_policy(ctx: typer.Context, project: Selection, interval: int):
    output(Recovery(store(ctx)).configure(project, interval))


@memory_app.command("operation-start")
def operation_start(ctx: typer.Context, project: Selection, title: str,
                    task: str | None = None, session: str | None = None,
                    owner: str = "local-operator", lease_seconds: int = 900):
    output(Recovery(store(ctx)).operation(project, title, task_id=task, session_id=session,
                                          owner=owner, lease_seconds=lease_seconds))


@memory_app.command("operation-heartbeat")
def operation_heartbeat(ctx: typer.Context, project: Selection, operation_id: str,
                        owner: str = "local-operator", lease_seconds: int = 900):
    output(Recovery(store(ctx)).heartbeat(project, operation_id, owner=owner, lease_seconds=lease_seconds))


@memory_app.command("operation-finish")
def operation_finish(ctx: typer.Context, project: Selection, operation_id: str, outcome: str,
                     owner: str = "local-operator"):
    output(Recovery(store(ctx)).finish_operation(project, operation_id, outcome, owner=owner))


@session_app.command("start")
def session_start(ctx: typer.Context, project: Selection, title: str = "Project session"):
    output(Sessions(store(ctx)).start(project, title))


@session_app.command("list")
def session_list(ctx: typer.Context, project: Selection):
    output(Sessions(store(ctx)).list(project))


@session_app.command("recover")
def session_recover(ctx: typer.Context, project: Selection):
    output(Recovery(store(ctx)).analyze(project))


@session_app.command("continue")
def session_continue(ctx: typer.Context, project: Selection, session_id: str):
    output(Sessions(store(ctx)).continue_session(project, session_id))


@session_app.command("rollover")
def session_rollover(ctx: typer.Context, project: Selection, session_id: str, title: str = "Continuation session"):
    output(Sessions(store(ctx)).rollover(project, session_id, title))


@handoff_app.command("export")
def handoff_export(ctx: typer.Context, project: Selection, destination: Path, session: str | None = None):
    output(Recovery(store(ctx)).handoff(project, destination, session_id=session))


@archive_app.command("import")
def archive_import(ctx: typer.Context, project: Selection, filename: Path):
    output(Archives(store(ctx)).import_source(project, filename))


@archive_app.command("search")
def archive_search(ctx: typer.Context, project: Selection, query: str, session: str | None = None):
    output(Archives(store(ctx)).search(project, query, session_id=session))


@archive_app.command("export")
def archive_metadata(ctx: typer.Context, project: Selection, archive_id: str, destination: Path):
    output(Archives(store(ctx)).metadata(project, archive_id, destination))


@app.command()
def verify(ctx: typer.Context, project: Selection, command: Annotated[list[str] | None, typer.Argument()] = None,
           task: str | None = None, label: str = "verification", timeout: int = 120):
    """Report verification or explicitly run a trusted local command after --."""
    service = Verification(store(ctx))
    if not command:
        output(service.report(project))
        return
    run = service.run(project, command, task_id=task, timeout=timeout, label=label)
    output(run)
    if run["metadata"]["status"] != "PASSED":
        raise typer.Exit(code=1)


@git_app.command("status")
def git_status(ctx: typer.Context, project: Selection):
    output(inspect_git(Projects(store(ctx)).get(project)["root"]))


@resource_app.command("status")
def resource_status(ctx: typer.Context, project: Selection):
    output(Resources(store(ctx)).status(project))


@resource_app.command("configure")
def resource_configure(ctx: typer.Context, project: Selection, disk_free_min: int = 0,
                       database_max: int = 0, rss_max: int = 0):
    output(Resources(store(ctx)).configure(project, disk_free_min=disk_free_min,
                                           database_max=database_max, rss_max=rss_max))


@opencode_app.command("enable")
def opencode_enable(ctx: typer.Context, project: Selection, endpoint: str, archive_text: bool = False,
                    context_bytes: int = 4096, checkpoint_seconds: int = 30):
    """Install and enable the bundled project-local OpenCode plugin."""
    output(OpenCode(store(ctx)).enable(project, endpoint, archive=archive_text,
                                      context_bytes=context_bytes, checkpoint_seconds=checkpoint_seconds))


@opencode_app.command("disable")
def opencode_disable(ctx: typer.Context, project: Selection):
    """Revoke this project's OpenCode bridge access."""
    output(OpenCode(store(ctx)).disable(project))


@opencode_app.command("status")
def opencode_status(ctx: typer.Context, project: Selection):
    """Show OpenCode observations and continuation status."""
    output(OpenCode(store(ctx)).status(project))


@app.command()
def backup(ctx: typer.Context, project: Selection, destination: Path):
    output(Backup(store(ctx)).export(project, destination))


@app.command()
def restore(ctx: typer.Context, filename: Path, name: str, root_path: Path):
    output(Backup(store(ctx)).restore(filename, name, root_path))


def main():
    try:
        app()
    except PMCMError as exc:
        typer.echo(json.dumps({"error": {"code": exc.code, "message": str(exc)}}), err=True)
        sys.exit(2 if exc.status == 400 else 1)


if __name__ == "__main__":
    main()
