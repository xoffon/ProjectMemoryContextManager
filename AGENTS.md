# PMCM Development Protocol

## Authority and Scope

- Project: Project Memory & Context Manager (PMCM).
- Authorized scope: Phase 1 maintenance and the explicitly approved Phase 2.1 OpenCode integration.
- Phase 2 requires explicit user authorization.
- MASTER_REQUIREMENTS.md is the original Phase 1 baseline. PHASE_2_1_REQUIREMENTS.json tracks the separately authorized OpenCode requirements.
- DEVELOPMENT_POLICY.json defines operational restrictions.
- Do not silently weaken, omit, or reinterpret requirements.
- Development infrastructure is separate from product functionality.

## Session Bootstrap

At the beginning of every new session:

1. Confirm the current project directory.
2. Run:

   python3 scripts/status.py
   python3 scripts/recover.py
   python3 scripts/verify_integrity.py

3. Inspect actual Git status.
4. Reconcile interrupted operations and unfinished work.
5. Read relevant requirements and task records.
6. Resume the highest-priority eligible unfinished task.

When the user says "Devam et" or "Continue",
execute this bootstrap and resume development.

Do not require the previous conversation to continue.
Do not repeat completed work without evidence that
reverification is necessary.

## Persistent Development Memory

Maintain the following files under .project-memory/:

- RECOVERY_STATE.json
- ACTIVE_OPERATION.json
- TASK_QUEUE.json
- REQUIREMENTS_MATRIX.json
- FILE_MANIFEST.json
- DEVELOPMENT_EVENTS.jsonl
- CURRENT_STATE.md
- ARCHITECTURE_DECISIONS.md
- IMPLEMENTATION_PROGRESS.md
- COMPLETED_TASKS.md
- PENDING_TASKS.md
- KNOWN_ISSUES.md
- TEST_RESULTS.md
- NEXT_ACTIONS.md
- SESSION_HANDOFF.md

Keep records consistent with actual repository state.

Use atomic updates for mutable structured records.
Preserve previous versions in recovery-history/.
Append events without rewriting historical events.

Do not invent completed tasks, test results,
implementation evidence, or verification results.

## Operation Journal

Before significant implementation work, record:

- Operation ID
- Task ID
- Intended action
- Expected modified files
- Relevant requirement IDs
- Start time
- Verification commands
- Recovery instructions

After the operation, record:

- Actual modified files
- Outcome
- Verification evidence
- Remaining work
- Completion time

An interrupted operation must be reconciled
against the actual repository before continuing.

## Task Execution

Use stable task and requirement identifiers.

Tasks must include:

- task_id
- title
- phase
- priority
- status
- dependencies
- requirement_ids
- acceptance_criteria
- verification_evidence

Recommended statuses:

- PENDING
- READY
- IN_PROGRESS
- BLOCKED
- FAILED
- VERIFIED

A task is VERIFIED only when its acceptance
criteria are supported by actual evidence.

Continue autonomously through eligible tasks in the active, authorized stage.

Do not stop after each milestone to request routine
approval. Ask the user only when a decision requires
authorization, changes scope, introduces significant
risk, or cannot be resolved from requirements.

## Checkpoint Protocol

The independent supervisor provides periodic
observational checkpoints.

Additionally, run:

    python3 scripts/checkpoint.py --reason REASON

Before and after significant operations,
architectural decisions, completed tasks,
verification runs, and session handoffs.

An observational checkpoint is not proof
of correctness and is not a source backup.

Do not mark a checkpoint verified without
corresponding verification evidence.

## Verification

Run tests and builds through:

    python3 scripts/test_runner.py --label LABEL -- COMMAND

Inspect the actual results and evidence.

A zero exit code is necessary but may not be
sufficient to establish acceptance criteria.

Never claim unsupported platform compatibility.
Never report infrastructure smoke tests as
product acceptance tests.

Before marking a task verified:

1. Run relevant tests.
2. Inspect actual results.
3. Update requirement traceability.
4. Update persistent memory.
5. Create a checkpoint.
6. Create an appropriate local Git commit.

## Context Efficiency

Use scripts/status.py for compact state.
Use scripts/recover.py for recovery analysis.
Use scripts/verify_integrity.py for integrity checks.

Do not repeatedly load the entire checkpoint history,
all test logs, or all conversation archives.

Read task-relevant requirement sections and source files.
Retrieve additional information when needed.

Do not omit mandatory security policies.

Avoid unnecessary narrative output and repeated summaries.
Prioritize implementation, verification, and durable state.

## Git Policy

- Local project commits are authorized.
- Commit verified, coherent changes.
- Inspect staged changes before committing.
- Do not commit secrets or runtime databases.
- No automatic remote push.
- No history rewriting.
- No destructive reset or clean.
- No automatic discard of uncommitted changes.

## Security and Filesystem Policy

- Work only inside the authorized project directory.
- Never delete existing user files without explicit approval.
- Never modify unrelated projects.
- Never change global configuration without approval.
- Never stop unrelated processes.
- Never expose secrets in logs or evidence.
- No external AI fallback.
- No telemetry.
- No mandatory cloud services.

Treat test commands as trusted project commands.
The test runner is not a security sandbox.

## Session Interruption and Handoff

Persist meaningful progress continuously.
Do not wait until the end of a session.

Keep recovery state, active operation, task queue,
and next actions current.

When interruption or context exhaustion is anticipated:

1. Finish or safely record the active operation.
2. Record actual verification results.
3. Update SESSION_HANDOFF.md.
4. Update RECOVERY_STATE.json.
5. Create a checkpoint.
6. Record the exact next action.

A new session must reconcile actual state rather
than blindly trust the last recorded checkpoint.

## Completion

Phase 1 is complete only when:

- Mandatory requirements are implemented.
- Acceptance criteria have evidence.
- Relevant tests pass.
- Documentation is complete.
- Installation and recovery procedures are verified.
- Known limitations are documented.
- Requirement traceability is complete.

Do not begin Phase 2 automatically.
