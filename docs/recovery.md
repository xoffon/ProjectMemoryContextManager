# Recovery, backups and troubleshooting

Create a checkpoint with `pmcm memory checkpoint -p PROJECT`. Use `pmcm memory checkpoint-policy -p PROJECT 300` to configure a period. `pmcm memory checkpoint -p PROJECT --periodic` performs a single due check for a scheduler. `--watch` runs an explicit foreground periodic runner. An unchanged observation retains its existing checkpoint ID. Metadata includes a fingerprint, previous checkpoint link and source limitations.

After interruption, run `pmcm session recover -p PROJECT`. The analysis compares file fingerprints, Git state and unfinished work against recorded observations. Review open operations, inspect partial evidence and close reconciled operations explicitly. Continue the active logical session with `pmcm session continue`. Generate a handoff with `pmcm handoff export` for persistent, portable JSON context and recovery details. A checkpoint describes source state. Source files need their own backup.

## Memory backup and restore

Run `pmcm backup -p PROJECT /path/to/new-memory.jsonl`. The packages are versioned JSONL streams with original-source data, immutable revision history, event sequences and an integrity manifest. Store the resulting file where your project’s data access policy permits. The export preserves any existing destination.

Run `pmcm restore /path/to/memory.jsonl Recovered /path/to/empty-root` with a fresh registered name and an explicitly selected existing root that doesn't overlap another project. The import checks package format, schema, revision and original-source fingerprints, then publishes a new project transaction only after the final manifest matches. Existing records, source files and package bytes remain intact. An unsupported version must be opened with the corresponding PMCM release before migration through a supported version. Full verification and Git evidence remain historical after restore. Review relocated source references and current working-tree state before accepting new work.

## Troubleshooting

| Symptom | Action |
|---|---|
| FTS5 unavailable or database unknown | Use a supported Python with SQLite FTS5 and select the correct database path. Run `pmcm doctor`. |
| Context budget unsatisfiable | Increase the window or reduce the output reservation so that mandatory records fit. |
| API returns 401 | Enter the current dashboard token or send it in an authorization header. A new generated token is issued after restart. |
| Loopback API cannot start | Use a free port with `pmcm dashboard --port PORT`. |
| Original, record, checkpoint or bundle is corrupt | Keep the affected file for diagnosis. Validate and restore a trusted earlier memory package into a fresh project. |
| Verification remains incomplete | Inspect recovery and the original command. Record a new run after reconciling its actual side effects. |
| Git metadata cannot be inspected | Register the actual Git root. Inspect linked worktrees and externally stored metadata separately. |
| File limit or resource warning shown | Review the reported exclusions, disk capacity and resource settings. Supply a smaller archive if an import exceeds the size limit. |

## Development repository recovery

In the PMCM development repository, run the AGENTS.md bootstrap before resuming. Development checkpoints and mutations share one lock. An incomplete development batch retains previous and intended checksums in recovery history. Run `python3 -B scripts/dev_state.py reconcile` to complete a prepared batch. A file with an outside change requires reconciliation before the helper proceeds. Claim an eligible recorded operation after reviewing its Git and evidence state, then renew its lease with `scripts/dev_state.py heartbeat`. The product’s SQLite recovery and the development journal represent separate operational scopes.
