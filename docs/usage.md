# CLI and REST API

CLI commands return JSON by default. Application errors use a JSON error object on stderr. Exit code 0 indicates success. Invalid usage returns 2. Failed commands, unavailable data and integrity errors return a nonzero exit code. Run any command group with `--help`. Each scoped CLI command requires `--project` or `-p` with an ID or registered name.

```sh
pmcm project list
pmcm project status -p Demo
pmcm requirements import -p Demo /absolute/path/to/requirements.md
pmcm requirements list -p Demo
pmcm requirements coverage -p Demo
pmcm task create -p Demo "Preserve source" --requirement REQ-001 --criterion "Original bytes match"
pmcm task list -p Demo
pmcm task next -p Demo
pmcm session start -p Demo
pmcm memory put -p Demo decision "Use SQLite" --body "A local transaction covers memory and its index."
pmcm memory search -p Demo SQLite
pmcm context configure -p Demo --window 65536 --reserved-output 8192
pmcm context status -p Demo
pmcm context assemble -p Demo --query SQLite
pmcm context compact -p Demo --query SQLite
```

A Markdown or text baseline uses entries such as `REQ-001: Preserve original files.` on their own lines. JSON baselines use an object with a `requirements` array. Each item provides `id` and `text` and can provide a `parent` ID. Use `requirements decompose` for a child and `requirements amend` with a rationale and expected revision for a change. Originals and prior revisions remain available.

A task becomes eligible once all its dependencies are verified. Lower priority numbers run first. `task next` resumes an eligible in-progress task before offering pending work. Use `task update TASK-ID IN_PROGRESS -p Demo` to start and `task update TASK-ID COMPLETED -p Demo` after implementation. Run evidence explicitly with `pmcm verify -p Demo --task TASK-ID -- python -m unittest`. Review the output and record acceptance with `task update TASK-ID VERIFIED -p Demo --reason "Reviewed the acceptance criteria" --evidence RUN-ID --implementation path/to/code.py`. The passed evidence must be linked to that task and all its requirements. `pmcm verify -p Demo` reports evidence and coverage.

```sh
pmcm memory checkpoint -p Demo
pmcm session list -p Demo
pmcm session recover -p Demo
pmcm session continue -p Demo SESSION-ID
pmcm session rollover -p Demo SESSION-ID
pmcm handoff export -p Demo handoff.json
pmcm archive import -p Demo messages.jsonl
pmcm archive search -p Demo keyword
pmcm archive export -p Demo ARCHIVE-ID archive-metadata.json
pmcm git status -p Demo
pmcm resources status -p Demo
pmcm backup -p Demo memory.jsonl
pmcm restore memory.jsonl Recovered /absolute/path/to/new-root
```

Conversation archives use one UTF-8 JSON object per line. Each object must supply string `session_id`, `role` and `content` fields. Optional `id` and `timestamp` fields are strings. Unsupported records fail the import with a line number. Import is atomic and indexes messages during streaming, with a 128 MiB file limit and a 256 KiB line limit. Reimporting identical bytes returns the existing archive.

The API serves `/api/v1` at the loopback address. Authorize requests with `Authorization: Bearer <token>`. An authenticated request to `/api/v1/openapi.json` returns route schemas. The dashboard at `/` uses the same API. External origins and non-loopback hosts are rejected.

```sh
curl -fsS -H "Authorization: Bearer $PMCM_API_TOKEN" http://127.0.0.1:8765/api/v1/projects
curl -fsS -H "Authorization: Bearer $PMCM_API_TOKEN" http://127.0.0.1:8765/api/v1/openapi.json
```

Project-scoped routes use `/api/v1/projects/{project}`. The project identifier is required even when the registry contains one project. Error responses use an `error` object containing `code` and `message`. The API exposes evidence for inspection. Trusted command execution is available through the local CLI.

## Project Control Center

The All projects view shows current native requirement coverage and task status across registered projects. Select a project to inspect Git, requirements and evidence, task dependencies, searchable memory, context capacity, recovery and resource use. The Requirements and Task queue views can filter and sort their records. API task and coverage lists accept `limit` and `offset`; the coverage totals include every requirement.

Use the [upgrade and synchronization guide](upgrade-0.1.1.md) to register projects and import existing memory safely. Source status and dates travel with imported observations. Review the native coverage totals to assess evidence accepted in PMCM.
