# Project Memory & Context Manager

PMCM is designed for developers running LLMs locally on machines with limited RAM, GPU memory or compute. It helps them work on long-running projects when the model's usable context is smaller than the project's accumulated chat history and documents.

PMCM keeps a project's working memory in a local SQLite database. It records what the project must deliver, why decisions were made, which tasks are ready, what has been verified and where to resume after an interruption. PMCM 0.2.0 provides a CLI, a local web dashboard and an optional OpenCode integration. The core workflow runs without a model, agent or cloud account.

## Why use PMCM?

A long-running project accumulates decisions in chat, requirements in documents, implementation in Git and test results in logs. When a session ends or a different person or coding agent takes over, reconstructing the current state takes time. Repeating the whole history also consumes context that could be used for the active task.

PMCM gives the project a durable place to answer four questions:

- **What did we agree to build?** Import a requirements baseline with stable IDs. Amendments retain the earlier revisions and the original source.
- **What can we work on now?** Link tasks to requirements and to other tasks. The queue considers a dependency satisfied once it is verified.
- **How do we know it works?** Link a passed check and an explicit acceptance decision to the task and the requirement revisions it covers.
- **What should the next session read?** Recover the last checkpoint and assemble a bounded set of requirements, decisions and other relevant records for the next task.

For example, suppose a project must preserve every row when exporting CSV. Record that as a requirement, create an export task with a row-count acceptance criterion, and record the decision to stream large exports. After implementation, run the row-count check and accept the task with its evidence. A later session can recover the acceptance result, the streaming decision and the next eligible task from the same project record.

### Working within a local model's context budget

A local model needs room for the current request, the project details that matter and the response it will generate. Replaying long transcripts can crowd out the requirement, decision or verification result that the current task depends on.

PMCM keeps project memory in SQLite across sessions. When you pick up a task, it uses the available input budget to prioritize mandatory project information and retrieve relevant supporting records. For the CSV export example, a continuation can carry the row-count requirement, the decision to stream rows and the last verification result. The next session can start from that smaller context packet and the saved checkpoint.

With OpenCode, select your local model and PMCM can use its reported context capacity when available. The bridge reserves room for output and reports when mandatory project context exceeds the insertion budget. The dashboard labels the inserted context estimate and shows provider-reported token usage when the provider supplies it. See the [local Qwen4 benchmark](docs/opencode-benchmark.md) for one measured continuation workload.

## How it works

| Part | Role |
| --- | --- |
| Project registry | Associates each project with its own root, records and settings. A single PMCM database can hold several projects. |
| Requirements and task queue | Preserves the baseline and its revisions, links acceptance criteria to requirements and resolves task dependencies. |
| Memory and search | Stores decisions, notes and other records. SQLite FTS5 supports local full-text search. |
| Verification | Captures evidence from an operator-supplied CLI command and ties acceptance to the requirement revisions covered by that evidence. |
| Sessions and recovery | Records checkpoints and prepares handoffs with current work, evidence and next actions. |
| Context assembly | Prioritizes mandatory project information, retrieves relevant supporting records and fits them to a configured input budget with room reserved for output. |

SQLite is the authoritative store for PMCM records. Markdown and JSONL can supply source material or serve as portable exports. Git holds the implementation history, and PMCM can inspect the repository state for project status and checkpoints. The CLI and dashboard use the same underlying project records.

## Install

Use Python 3.12 or later with SQLite FTS5. From the checkout, create an isolated environment and install the pinned dependencies.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.lock
.venv/bin/python -m pip install --no-deps --no-build-isolation .
.venv/bin/pmcm doctor
```

For an offline install, prepare a wheelhouse with the PMCM wheel and the locked dependency wheels for your Python version and OS. Install with pip's `--no-index --find-links PATH` options. See the [offline install and upgrade commands](docs/opencode-setup.md).

PMCM defaults to `~/.pmcm/memory.sqlite3`. Set `PMCM_DB` or pass the root `--db` option before the subcommand to select a different database. Use the same database when running the CLI and dashboard for a project.

## Start with a project

Run the demo from the checkout to see the full workflow with a temporary project and database.

```sh
.venv/bin/python examples/demo.py --cli .venv/bin/pmcm
```

To use PMCM with your own work, register the project's root. Pass the registered name or ID with `-p` on project-scoped commands.

```sh
.venv/bin/pmcm project add Example /absolute/path/to/project
.venv/bin/pmcm project status -p Example
```

### Record the requirement and plan the work

For a new project, create a Markdown requirements file with a stable ID at the start of each requirement line. For example, `REQ-001: CSV export preserves every source row.` Import the file, create a task linked to that requirement and ask PMCM which task is eligible.

```sh
.venv/bin/pmcm requirements import -p Example /absolute/path/to/requirements.md
.venv/bin/pmcm task create -p Example "Implement CSV export" --requirement REQ-001 --criterion "The output row count matches the source"
.venv/bin/pmcm task next -p Example
```

For a project with an existing `.project-memory` directory, preview synchronization first. Review the proposed records and any conflicts, then apply the preview using the fingerprint returned by PMCM.

```sh
.venv/bin/pmcm memory sync -p Example
.venv/bin/pmcm memory sync -p Example --apply --expected PREVIEW_FINGERPRINT
```

Sync brings source-reported history into the dashboard and protects diverging local edits. Native requirement coverage comes from evidence accepted for the current requirement revision. See the [synchronization guide](docs/upgrade-0.1.1.md).

### Work, verify and leave a handoff

Start a session and mark the chosen task in progress. Record decisions with their rationale as the work evolves.

```sh
.venv/bin/pmcm session start -p Example
.venv/bin/pmcm task update TASK-ID IN_PROGRESS -p Example
.venv/bin/pmcm memory put -p Example decision "Stream CSV rows" --body "Large exports must avoid loading the entire result into memory."
```

After implementation, mark the task completed and run the check that exercises its acceptance criterion. The command below uses Python's unit-test discovery as an example. Use a trusted check for your own project and review the result before accepting the task. Replace `TASK-ID`, `RUN-ID` and the implementation path with the corresponding values for your project.

```sh
.venv/bin/pmcm task update TASK-ID COMPLETED -p Example
.venv/bin/pmcm verify -p Example --task TASK-ID -- python3 -m unittest discover -s tests
.venv/bin/pmcm task update TASK-ID VERIFIED -p Example --reason "Reviewed the row-count check" --evidence RUN-ID --implementation path/to/export.py
.venv/bin/pmcm requirements coverage -p Example
```

Save a checkpoint before stepping away. A later session can recover the project state, find the next eligible task and assemble context for the topic it needs.

```sh
.venv/bin/pmcm memory checkpoint -p Example
.venv/bin/pmcm session recover -p Example
.venv/bin/pmcm task next -p Example
.venv/bin/pmcm context assemble -p Example --query "CSV export"
```

Use `pmcm handoff export` to save a continuation package and `pmcm backup` to export project memory for recovery. Use Git for source history and checkout recovery. See the [backup and recovery guide](docs/recovery.md).

## Use the dashboard

```sh
.venv/bin/pmcm dashboard
```

Open [the local dashboard](http://127.0.0.1:8765) and enter the token printed at startup. To supply your own token, set `PMCM_API_TOKEN` to a locally generated 32–256 character ASCII URL-safe secret before starting the server.

The **All projects** view shows requirement coverage and task status across registered projects. Select a project to review its Git state, requirements and linked evidence, task queue, memory search, context budget and recovery information. The dashboard and REST API listen on loopback. Keep the database, API token and exported evidence private.

## Use PMCM from OpenCode

OpenCode 2.5.1 can connect to PMCM for a registered project. PMCM assembles project context and tracks the work. OpenCode runs the selected model and owns the native session and transcript. Enable the bridge for a project while the PMCM dashboard service is running, using the same database and the service's actual loopback URL.

```sh
.venv/bin/pmcm opencode enable -p Example http://127.0.0.1:8765
opencode --standalone /absolute/path/to/project
```

Activation installs a project-local plugin under `.opencode/plugins/pmcm`. In that OpenCode project, enter **Continue** or **Devam et** to resolve the next eligible native PMCM task and retrieve supporting context. Use `pmcm_recall` to search project memory and `pmcm_note` to record a decision or progress note. To continue the same OpenCode transcript, reopen its session ID. Transcript excerpt archiving is opt-in. Choose a model provider that is allowed to receive the project context.

The [OpenCode setup guide](docs/opencode-setup.md) covers activation, status, recovery and disabling the integration.

## Documentation

- [CLI and REST API](docs/usage.md)
- [Architecture, storage and extension interfaces](docs/architecture.md)
- [Security and trust model](docs/security.md)
- [Backup, recovery and troubleshooting](docs/recovery.md)
- [OpenCode compatibility](docs/opencode-compatibility.md)
- [OpenCode benchmark](docs/opencode-benchmark.md)
- [Phase 1 compatibility and acceptance](docs/phase-1-acceptance.md)
- [Phase 1.1 independent audit](docs/phase-1-1-audit.md)
