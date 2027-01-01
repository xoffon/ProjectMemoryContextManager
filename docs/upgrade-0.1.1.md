# Update to PMCM 0.1.1

PMCM 0.1.1 keeps the version 2 SQLite schema. Existing registry, requirements, manual records and history use the same database. Take a memory package before an update if you want a portable recovery point.

```sh
pmcm backup -p PROJECT project-before-0.1.1.jsonl
.venv/bin/python -m pip install --no-deps --upgrade dist/pmcm-0.1.1-py3-none-any.whl
.venv/bin/pmcm doctor
```

Run the upgrade in the environment that owns your PMCM installation. A fresh environment can install offline with a local copy of the pinned dependency wheels.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install --no-index --find-links /path/to/wheelhouse \
  -r requirements.lock dist/pmcm-0.1.1-py3-none-any.whl
```

## Link existing project memory

The sync reads the registered root’s `.project-memory` directory. By default, `memory sync` previews the plan. Check the counts and conflicts, then apply the returned fingerprint when you want to apply that exact preview.

```sh
pmcm memory sync -p PROJECT
pmcm memory sync -p PROJECT --apply --expected PREVIEW_FINGERPRINT
```

In the dashboard, select the project and open **Memory sync**. Preview changes and then choose **Apply sync**. Use `pmcm project add NAME /absolute/path --sync-memory` to import immediately for a new registration. For automation, `pmcm memory sync -p PROJECT --apply` computes and applies the current conflict-free plan in one invocation.

Existing manual entries stay available. Sync references matching records and preserves diverging local edits. Editing a synchronized record creates a conflict when the source changes or the managed copy diverges. The report identifies the source and preserves both versions for review. Missing sources are tracked as historical observations. Root Markdown and structured memory, the requirements baseline and matrix, task queue, development events, checkpoint metadata, sessions, handoffs, recognized archive/history folders and verification run metadata are supported. Raw test stdout/stderr and runtime artifacts stay in their source directories. The importer records source locations and SHA-256 fingerprints.

The dashboard shows source-reported statuses alongside native evidence coverage. Native acceptance requires a scoped passed run for the current requirement revision and an explicit task acceptance decision. After an amendment, run fresh evidence and record acceptance for the affected task.

Use `pmcm memory sync-policy -p PROJECT --max-files 1200 --max-total-mib 96` to set limits for a project’s memory scan. The default individual file limit is 8 MiB. Sync is explicit, so routine listing and dashboard reads stay local and read-only.
