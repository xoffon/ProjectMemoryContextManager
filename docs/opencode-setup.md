# PMCM 0.2.0 with OpenCode

Use PMCM’s local dashboard service and OpenCode 2.5.1. Install PMCM into an isolated environment using the release wheel and locked dependencies. The local wheelhouse should contain distributions for your Python and OS.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install --no-index --find-links /path/to/wheelhouse \
  -r requirements.lock dist/pmcm-0.2.0-py3-none-any.whl
.venv/bin/pmcm doctor
```

For an existing PMCM environment with its locked dependencies installed, upgrade with `python -m pip install --no-index --no-deps --upgrade PATH_TO_WHEEL`. The existing SQLite schema remains V2.

## Register and activate

Run the dashboard in a terminal using the same PMCM database you will use for project registration. Its default loopback URL is `http://127.0.0.1:8765`. Use your chosen port in the enable command.

```sh
pmcm dashboard
```

Use a second terminal for the target project. Register it only when it has no PMCM entry.

```sh
pmcm project add PROJECT /absolute/path/to/project
pmcm memory sync -p PROJECT
pmcm memory sync -p PROJECT --apply --expected PREVIEW_FINGERPRINT
pmcm opencode enable -p PROJECT http://127.0.0.1:8765
opencode --standalone /absolute/path/to/project
```

The memory sync commands apply to projects that already have a `.project-memory` directory. A new project can begin with a requirements import and a scoped task. Activation installs the bundled plugin and bridge profile under the project's `.opencode/plugins/pmcm`. Keep the PMCM database and its credentials outside registered source roots. The private credential grants API access to the registered project bridge. The dashboard and administrative API use a separate authorization token.

For a local model, select the configured loopback provider in OpenCode. Context capacity and output reservation use the selected OpenCode model metadata when available. User-level context carries untrusted project references. The selected provider receives the project context used for the request, so choose providers that match the project's data policy.

Pass `--archive-text` to retain searchable, bounded excerpts of visible prompts and assistant replies. Use `pmcm_recall` for local search and `pmcm_note` when you explicitly want to preserve a decision, progress entry or note. Tool payloads, reasoning and recognized credential values are excluded from the transcript stream. Explicit note text and optional transcript text pass through best-effort redaction. Keep secret text in your credential manager.

## Resume and disable

On a running opted-in OpenCode project, use **Devam et** or **Continue**. The latest eligible native PMCM task and supporting project context are resolved at request time. To keep the same OpenCode transcript, open its prior session ID. The PMCM status command and OpenCode's session list help identify it.

```sh
pmcm opencode status -p PROJECT
opencode --standalone --session SESSION_ID /absolute/path/to/project
pmcm session recover -p PROJECT
pmcm opencode disable -p PROJECT
```

The integration lets OpenCode own compaction and model execution. Users choose when to create or switch sessions. Disabling revokes the project bridge credential and leaves the local installation files available for a future opt-in. Shutdown after a connectivity loss can leave missed observations. Reopen the native session and inspect the last PMCM checkpoint and observed state before continuing.

## Reuse for a new project

Use [the synthetic onboarding example](../examples/opencode/README.md) with a newly selected root. The same registration, native requirement/task setup, and activation steps apply to another project when it is authorized.

[Compatibility and evidence](opencode-compatibility.md). [Local benchmark](opencode-benchmark.md). [OpenCode's project-local plugin loading](https://opencode.ai/docs/build/plugins/).
