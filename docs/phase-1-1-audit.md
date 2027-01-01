# PMCM Phase 1.1 independent audit

The frozen requirements and the original Phase 1 acceptance report remain available. This audit records a separate disposition for each of the original 200 IDs.

## Observed baseline findings

- The default database was opened read-only and queried for the PMCM registration only. It held one overview with the initial “implementation has not started” note, one current-state record claiming 200/200, 200 manually imported requirement rows and zero linked native tasks. The overview was an old development file. Coverage computed its own open count from absent evidence and task links. No synchronization service coordinated those sources.
- An isolated run reproduced stale coverage after an amendment, immediate false interruption of a fresh operation, and a verification command whose recognized credential argument was redacted in its command display but persisted in its echoed output.
- Development recovery treats every nonterminal operation as interrupted. Development checkpoint deduplication checked the latest snapshot without a shared lock; concurrent invocation and interrupted multi-file writes are covered by Phase 1.1 regression work.
- The former dashboard displayed real data; its technical record panels offered little distinction between current, historical or independently verified material.

Baseline rerun [test result](../.project-memory/test-evidence/20261231T203535092788Z-f9699ddd/RESULT.json). Synthetic [reproductions](../.project-memory/test-evidence/20261231T203543575641Z-b8f32e47/RESULT.json).

## Release outcome

The baseline assessment found 168 supported, 21 partial and 11 defective requirement entries. The 32 affected entries have targeted closure evidence. The [audit data](../.project-memory/PHASE_1_1_AUDIT.json) contains each disposition.

PMCM 0.1.1 installed offline on macOS 26.2 arm64 with Python 3.12.12 and 3.14.11. Each environment passed 34 tests. The installed WebKit dashboard passed. The upgrade rehearsal preserved all 202 existing records and the original requirements source in a disposable SQLite copy. Source-reported claims and native acceptance are displayed separately.

Wheel <code>dist/pmcm-0.1.1-py3-none-any.whl</code>. SHA-256 <code>f5dfc8dd702d6e47d0eb07025c676a82f0878c3a5b0d99c73e5e5cc79a4143ec</code>. [Update and synchronization instructions](upgrade-0.1.1.md).

- [P11-05-wheel](../.project-memory/test-evidence/20261231T214355725875Z-8e270f16/RESULT.json)
- [P11-05-install-py312](../.project-memory/test-evidence/20261231T214356724061Z-7aaec04f/RESULT.json)
- [P11-05-regression-py312](../.project-memory/test-evidence/20261231T214359715693Z-5fe155c4/RESULT.json)
- [P11-05-install-py314](../.project-memory/test-evidence/20261231T214408415138Z-1050a3d9/RESULT.json)
- [P11-05-regression-py314](../.project-memory/test-evidence/20261231T214411229408Z-ccba9d49/RESULT.json)
- [P11-05-browser](../.project-memory/test-evidence/20261231T214420639435Z-0f90dc83/RESULT.json)
- [P11-05-preservation](../.project-memory/test-evidence/20261231T214434291990Z-7e4142da/RESULT.json)
- [P11-05-audit](../.project-memory/test-evidence/20261231T214556838922Z-6a9f4381/RESULT.json)

## Requirement-by-requirement review

| Requirement | Baseline | Observation |
| --- | --- | --- |
| REQ-001 | SUPPORTED | 3.12.12 and 3.14.11 offline wheel and lifecycle runs establish the exercised Python range. |
| REQ-002 | SUPPORTED | Store migrates V1 rows in place and rejects future schemas in the migration fixture. |
| REQ-003 | SUPPORTED | SQLite FTS matches the archived unique term and updates a changed decision. |
| REQ-004 | SUPPORTED | Markdown source/readable record, JSON requirements, and JSONL archives have exercised paths. |
| REQ-005 | SUPPORTED | Typer launches and exposes the installed entry point. |
| REQ-006 | SUPPORTED | FastAPI TestClient exercises authenticated routes with input validation. |
| REQ-007 | SUPPORTED | Real WebKit loads local assets and renders project data. |
| REQ-008 | SUPPORTED | Documented interfaces share the same project services in CLI and API. |
| REQ-009 | SUPPORTED | Installed lifecycle uses local fixtures and no model or cloud service. |
| REQ-010 | SUPPORTED | macOS arm64 evidence exists; Windows portability is a design target. |
| REQ-011 | SUPPORTED | The registry fixture creates independent project roots. |
| REQ-012 | SUPPORTED | Registry reopen preserves project IDs. |
| REQ-013 | SUPPORTED | Description, status, root and settings round-trip. |
| REQ-014 | PARTIAL | Context and resource settings are project-scoped; passive memory policy is mostly fixed. |
| REQ-015 | SUPPORTED | A project cannot read a different project's record by supplying its ID. |
| REQ-016 | SUPPORTED | CLI and dashboard enumerate and select registered projects. |
| REQ-017 | SUPPORTED | Registration fixture confirms original source files remain unchanged. |
| REQ-018 | SUPPORTED | Markdown and JSON import create scoped requirements. |
| REQ-019 | SUPPORTED | Original source bytes survive an explicit amendment. |
| REQ-020 | SUPPORTED | The requirements test detects mutated original bytes by SHA-256. |
| REQ-021 | SUPPORTED | Decomposition retains a stable child ID and validated parent. |
| REQ-022 | SUPPORTED | Requirement records retain source ID and original line. |
| REQ-023 | DEFECT | Native evidence links exist; amending a requirement leaves old evidence accepted for its new revision. |
| REQ-024 | DEFECT | The live registry has 200 requirement rows and no task links. Coverage also retains stale amendment acceptance. |
| REQ-025 | SUPPORTED | An explicit rationale and revision guard preserve both versions. |
| REQ-026 | SUPPORTED | Duplicate requirement IDs cause conflict rather than replacement. |
| REQ-027 | DEFECT | The live overview and current state contradict each other; dashboard displays both without provenance. |
| REQ-028 | SUPPORTED | Decision records store rationale in their searchable body. |
| REQ-029 | PARTIAL | Progress records work when entered through the product; development history is absent. |
| REQ-030 | PARTIAL | Native tasks track pending and blocked states; the live development queue was never imported. |
| REQ-031 | SUPPORTED | Issue and debt kinds round-trip through Records. |
| REQ-032 | PARTIAL | Native evidence persists; development evidence was absent from the live project. |
| REQ-033 | PARTIAL | Next-action and handoff kinds exist; source handoff has no sync path. |
| REQ-034 | SUPPORTED | The SQLite append-only trigger rejects event mutation. |
| REQ-035 | SUPPORTED | The revision test inspects old and new values. |
| REQ-036 | SUPPORTED | A synthetic failed write rolls back and preserves the prior value. |
| REQ-037 | SUPPORTED | Records support JSON and a Markdown representation. |
| REQ-038 | PARTIAL | Fingerprint mismatch raises an error; contradictory overview and state have no joint consistency view. |
| REQ-039 | SUPPORTED | FTS retrieves decision and conversation content. |
| REQ-040 | SUPPORTED | Requirement, task and decision kinds are indexed by the same triggers. |
| REQ-041 | SUPPORTED | Scope and session filters select the expected matches. |
| REQ-042 | SUPPORTED | Archive search returns a source locator with the original line. |
| REQ-043 | SUPPORTED | Repeat search has stable ties and scope-specific score. |
| REQ-044 | SUPPORTED | Updating a decision removes the old term without a rebuild. |
| REQ-045 | SUPPORTED | Retrieval protocol and adapter injection provide a standalone boundary. |
| REQ-046 | SUPPORTED | Search works with only local SQLite FTS5. |
| REQ-047 | SUPPORTED | Configurable window and output reservation produce the expected ceiling. |
| REQ-048 | SUPPORTED | Lower and upper window values are exercised. |
| REQ-049 | SUPPORTED | UTF-8 estimate and an explicitly measured test adapter have separate labels. |
| REQ-050 | SUPPORTED | Byte count is deterministic with UTF-8 encoding. |
| REQ-051 | SUPPORTED | Thresholds and percentages derive from the input ceiling. |
| REQ-052 | SUPPORTED | Mandatory blocks precede optional records; optional records have fixed priority. |
| REQ-053 | SUPPORTED | A small budget produces an explicit mandatory-context failure. |
| REQ-054 | SUPPORTED | A task title and query select relevant indexed material. |
| REQ-055 | SUPPORTED | Compaction fixture verifies duplicate suppression. |
| REQ-056 | SUPPORTED | Two compactions over the same data return identical output. |
| REQ-057 | SUPPORTED | The fixture retrieves the unchanged original decision after compaction. |
| REQ-058 | SUPPORTED | Session continuation creates a compact context package. |
| REQ-059 | SUPPORTED | Budget, duplicate and compacted omissions include record references. |
| REQ-060 | SUPPORTED | Project-specific policy contains no provider identity. |
| REQ-061 | SUPPORTED | Task ID persists across state transitions. |
| REQ-062 | SUPPORTED | Task creation rejects unknown requirement IDs in scope. |
| REQ-063 | SUPPORTED | Priorities and dependencies affect the eligible task. |
| REQ-064 | SUPPORTED | Task creation requires acceptance criteria. |
| REQ-065 | SUPPORTED | Progress and statuses are persisted and observed. |
| REQ-066 | SUPPORTED | The scheduler checks active eligible work before pending work. |
| REQ-067 | SUPPORTED | A cycle attempt leaves dependency links unchanged. |
| REQ-068 | SUPPORTED | Failure and blocked reasons are persisted and can be reopened. |
| REQ-069 | DEFECT | A previous passed verification can be used after the linked requirement changes. |
| REQ-070 | SUPPORTED | Next returns the existing unfinished stable task. |
| REQ-071 | SUPPORTED | Active logical session persists in SQLite. |
| REQ-072 | SUPPORTED | Rollover assigns a successor with a distinct stable ID. |
| REQ-073 | SUPPORTED | Session list returns active and rolled-over status. |
| REQ-074 | PARTIAL | Tasks and context link sessions; only selected events include session identity. |
| REQ-075 | SUPPORTED | Continue returns the same logical session and a compact package. |
| REQ-076 | SUPPORTED | Rollover atomically closes the prior session and creates a successor. |
| REQ-077 | SUPPORTED | Lifecycle verifies persisted rollover context and exported handoff. |
| REQ-078 | SUPPORTED | The original session remains visible after rollover. |
| REQ-079 | SUPPORTED | Local adapter returns a deterministic simulated transition. |
| REQ-080 | SUPPORTED | Product checkpoint includes manifests and persisted task state. |
| REQ-081 | SUPPORTED | Configured due ticks and a foreground runner are available. |
| REQ-082 | SUPPORTED | Native checkpoint creation serializes writes and deduplicates a repeated observation. |
| REQ-083 | SUPPORTED | Checkpoints store previous references and are listed by date. |
| REQ-084 | SUPPORTED | File manifest test checks digest, size and excluded paths. |
| REQ-085 | SUPPORTED | Git observation captures branch, commit and working changes. |
| REQ-086 | SUPPORTED | An open operation and unfinished tasks are included in observations. |
| REQ-087 | DEFECT | Both recovery paths conflate open work with interruption. |
| REQ-088 | SUPPORTED | A changed synthetic file is reported against the observed snapshot. |
| REQ-089 | DEFECT | Recovery suggests reconciliation for an operation created moments earlier. |
| REQ-090 | SUPPORTED | Checkpoint explicitly records OBSERVED_ONLY. |
| REQ-091 | SUPPORTED | A mutated checkpoint digest raises an integrity error. |
| REQ-092 | SUPPORTED | Recover is read-only and leaves synthetic source changes intact. |
| REQ-093 | SUPPORTED | Handoff JSON includes version, project, recovery and context. |
| REQ-094 | SUPPORTED | Known JSONL message records import and unknown structures fail. |
| REQ-095 | SUPPORTED | Original archive BLOB matches fixture bytes. |
| REQ-096 | PARTIAL | Metadata includes digest and size; the duplicate return omits its original timestamp. |
| REQ-097 | SUPPORTED | Archive messages and archive-session summaries are indexed. |
| REQ-098 | SUPPORTED | Filtered search returns a matching message excerpt. |
| REQ-099 | SUPPORTED | An identical archive is reused by project and fingerprint. |
| REQ-100 | SUPPORTED | The 5000-message archive is ingested line by line with rollback. |
| REQ-101 | SUPPORTED | Metadata exports to an exclusive JSON destination. |
| REQ-102 | SUPPORTED | Git detects a registered root without discovering its parent repository. |
| REQ-103 | SUPPORTED | Git fixture checks branch, commit, dirty tree and detached HEAD. |
| REQ-104 | SUPPORTED | Tasks and checkpoints persist commit references when present. |
| REQ-105 | SUPPORTED | Git fixture distinguishes edited and untracked files. |
| REQ-106 | SUPPORTED | Git commands disable optional locks and decline unsafe external configuration. |
| REQ-107 | SUPPORTED | Trusted command and completion metadata persist. |
| REQ-108 | SUPPORTED | Passed, failed and timed-out runs expose timestamps and exit status. |
| REQ-109 | SUPPORTED | The synthetic test observes preserved command output. |
| REQ-110 | SUPPORTED | Baseline fixture covers passed, failed, timeout and interruption paths. |
| REQ-111 | DEFECT | Linked run IDs do not identify which requirement revision the test exercised. |
| REQ-112 | PARTIAL | RUNNING records are reported; incomplete enumeration is limited to the latest 100. |
| REQ-113 | DEFECT | Coverage report presents stale evidence after requirement amendment. |
| REQ-114 | SUPPORTED | CPU, filesystem capacity and project payload metrics are returned. |
| REQ-115 | SUPPORTED | Process peak RSS and available disk are reported. |
| REQ-116 | SUPPORTED | Resource status includes estimated project bytes, DB size and context. |
| REQ-117 | SUPPORTED | Setting a one-byte database warning triggers a live warning. |
| REQ-118 | SUPPORTED | Routine service calls have no implicit polling worker. |
| REQ-119 | SUPPORTED | JSONL imports use bounded reads and one transaction. |
| REQ-120 | SUPPORTED | Resource-limit messages and unavailable process metrics are explicit. |
| REQ-121 | SUPPORTED | Product uses a local SQLite store and local checkout. |
| REQ-122 | SUPPORTED | CLI refuses non-loopback bind and WebKit uses the loopback process. |
| REQ-123 | SUPPORTED | Missing or bad token returns 401; valid token allows the scoped route. |
| REQ-124 | SUPPORTED | Operator token scope is documented; nested records and dependencies are scoped by project. |
| REQ-125 | SUPPORTED | Parent traversal and absolute nested file references are rejected. |
| REQ-126 | PARTIAL | Static symlinks are rejected; input validation and subsequent open are separate operations. |
| REQ-127 | SUPPORTED | Archives validate file type and JSONL and exports create new files only. |
| REQ-128 | PARTIAL | HTTP payloads and archive lines are bounded; native list endpoints have uneven output bounds. |
| REQ-129 | DEFECT | Reproduced raw recognized token argument echoed in verification output. |
| REQ-130 | SUPPORTED | Lock-based offline installs and local runtime observations show no mandatory external service. |
| REQ-131 | SUPPORTED | Source and imports expose no provider fallback. |
| REQ-132 | SUPPORTED | Inspection, checkpointing and isolated restore preserve source fixtures. |
| REQ-133 | PARTIAL | Native operations emit audit events; authenticated request failures only return an error response. |
| REQ-134 | SUPPORTED | Threat model documents the authenticated local operator and untrusted inputs. |
| REQ-135 | SUPPORTED | A package round-trips current records, revisions, events, source bytes and FTS. |
| REQ-136 | SUPPORTED | Manifest hashes and storage format versions are in the package. |
| REQ-137 | PARTIAL | Digest validation rejects altered packages; relationship validation is incomplete after decoding. |
| REQ-138 | SUPPORTED | Restore requires a fresh registry identity and checks the selected root. |
| REQ-139 | SUPPORTED | Incompatible package version fails before publishing a project. |
| REQ-140 | SUPPORTED | Existing wrap and restore destinations and original package bytes are preserved. |
| REQ-141 | SUPPORTED | Migration and restore documentation describes observed procedures. |
| REQ-142 | SUPPORTED | Installed demo exercises the required command families. |
| REQ-143 | SUPPORTED | CLI fixture checks help and parseable failure messages. |
| REQ-144 | SUPPORTED | CLI output parses as JSON on successful commands. |
| REQ-145 | SUPPORTED | Invalid usage and service failures return nonzero exits. |
| REQ-146 | SUPPORTED | Scoped CLI command explicitly requires a project selector. |
| REQ-147 | SUPPORTED | API routes use the v1 prefix. |
| REQ-148 | SUPPORTED | API creates, lists and gets registered projects. |
| REQ-149 | SUPPORTED | Scoped API exposes requirements and task commands. |
| REQ-150 | SUPPORTED | API writes and finds the same memory record as the service. |
| REQ-151 | SUPPORTED | API exposes policy, status and assembly using shared Context. |
| REQ-152 | SUPPORTED | API lists, starts and rolls over sessions and calls Recovery. |
| REQ-153 | SUPPORTED | Checkpoint and handoff routes use product services. |
| REQ-154 | SUPPORTED | Verification and resource endpoints return live service data. |
| REQ-155 | SUPPORTED | Input validation and missing-state errors use consistent error objects. |
| REQ-156 | SUPPORTED | Authenticated OpenAPI contains the actual route paths. |
| REQ-157 | PARTIAL | WebKit exercises live sections; the interface mostly exposes raw records. |
| REQ-158 | PARTIAL | Project switching works; the dashboard has no central multi-project status. |
| REQ-159 | PARTIAL | Requirement details exist but provenance and current evidence are misleading. |
| REQ-160 | PARTIAL | Task list shows structured state as raw JSON with no sort or filter controls. |
| REQ-161 | SUPPORTED | WebKit renders a real context meter and method information. |
| REQ-162 | SUPPORTED | WebKit searches and opens the actual matching record. |
| REQ-163 | PARTIAL | Session and checkpoint history is real but displays raw metadata. |
| REQ-164 | DEFECT | Dashboard inherits the false open-operation interruption classification. |
| REQ-165 | PARTIAL | Verification runs display raw metadata; evidence has the confirmed redaction gap. |
| REQ-166 | SUPPORTED | WebKit persists a resource warning and observes the live warning. |
| REQ-167 | SUPPORTED | WebKit covers wrong credentials and an empty project. |
| REQ-168 | SUPPORTED | Model extension contract exists without provider dependency. |
| REQ-169 | SUPPORTED | Agent extension preparation contract is local and documented. |
| REQ-170 | SUPPORTED | Tokenizer substitution is exercised with count provenance. |
| REQ-171 | SUPPORTED | Retrieval contract supports a scoped local implementation. |
| REQ-172 | SUPPORTED | The deterministic summarizer truncates derived text. |
| REQ-173 | SUPPORTED | LogicalTransitions has no external session dependency. |
| REQ-174 | SUPPORTED | Local mock model and agent are used in workflow tests. |
| REQ-175 | SUPPORTED | Foundation, archive, task and recovery services have focused scenarios. |
| REQ-176 | SUPPORTED | The registry reopens SQLite and tests an older and newer schema. |
| REQ-177 | SUPPORTED | Both CLI process and authenticated REST request tests ran. |
| REQ-178 | SUPPORTED | macOS WebKit evidence verifies database-backed user interaction. |
| REQ-179 | SUPPORTED | Two projects cannot cross record lookup, search or task dependencies. |
| REQ-180 | SUPPORTED | Context tests include threshold inputs, mandatory overflow and stable compaction. |
| REQ-181 | SUPPORTED | Dependency tests check cycle rejection and unaffected eligibility. |
| REQ-182 | DEFECT | Existing interruption test treated every fresh open operation as interrupted. |
| REQ-183 | SUPPORTED | Original-file and current-record digest mutation are detected by targeted reads. |
| REQ-184 | PARTIAL | Existing tests cover static path and auth boundaries; changed paths during reads were not tested. |
| REQ-185 | SUPPORTED | Backup tests restore evidence and reject tampering, collision and incompatible version. |
| REQ-186 | SUPPORTED | A 5000-message synthetic import and failure rollback were observed. |
| REQ-187 | SUPPORTED | Installed synthetic lifecycle exercises registration through isolated restore. |
| REQ-188 | SUPPORTED | Offline install and loopback startup evidence exist for the previous wheel. |
| REQ-189 | SUPPORTED | Built wheel contains the CLI and dashboard assets and was installed. |
| REQ-190 | SUPPORTED | Runtime, build and test dependencies are pinned. |
| REQ-191 | SUPPORTED | Install instructions and doctor match verified wheel startup. |
| REQ-192 | SUPPORTED | Architecture document describes layers and local extension boundaries. |
| REQ-193 | SUPPORTED | Schema, tables and migration versions are documented. |
| REQ-194 | SUPPORTED | CLI and bearer API examples correspond to exposed commands. |
| REQ-195 | SUPPORTED | Threat model identifies local operators and untrusted imported data. |
| REQ-196 | SUPPORTED | Backup and recovery docs describe isolated restore and package limits. |
| REQ-197 | SUPPORTED | Troubleshooting covers FTS5, context, auth, integrity and interruption. |
| REQ-198 | SUPPORTED | The synthetic inventory demonstration is reproducible. |
| REQ-199 | SUPPORTED | macOS versions and known platform gaps are documented. |
| REQ-200 | PARTIAL | Original report links all IDs to files, but reused shared suite results as individual assurance. |

## Targeted closures

| Requirement | Change | Evidence |
| --- | --- | --- |
| REQ-014 | Project memory scan limits are independently configured, bounded and exercised in a second project. | [test_project_limits_and_source_names_with_hash_characters](../.project-memory/test-evidence/20261231T214411229408Z-ccba9d49/RESULT.json) |
| REQ-023 | Evidence identifies the exact requirement revision and acceptance becomes stale on amendment. | [test_new_requirement_revision_needs_current_evidence_and_masks_echo](../.project-memory/test-evidence/20261231T214411229408Z-ccba9d49/RESULT.json) |
| REQ-024 | Native coverage reopens after amendment. The real snapshot rehearsal separately verifies 200 source claims and 200 open native requirements. | [test_new_requirement_revision_needs_current_evidence_and_masks_echo](../.project-memory/test-evidence/20261231T214411229408Z-ccba9d49/RESULT.json), [preservation](../.project-memory/test-evidence/20261231T214434291990Z-7e4142da/RESULT.json) |
| REQ-027 | Current confirmed source documents take precedence. Existing manual notes remain available as saved documents. | [test_control_center_and_sync_share_scoped_services](../.project-memory/test-evidence/20261231T214411229408Z-ccba9d49/RESULT.json), [preservation](../.project-memory/test-evidence/20261231T214434291990Z-7e4142da/RESULT.json), [browser](../.project-memory/test-evidence/20261231T214420639435Z-0f90dc83/RESULT.json) |
| REQ-029 | Implementation progress and development history are included by the real source catalogue. | [test_catalogue_history_links_and_development_evidence](../.project-memory/test-evidence/20261231T214411229408Z-ccba9d49/RESULT.json), [preservation](../.project-memory/test-evidence/20261231T214434291990Z-7e4142da/RESULT.json) |
| REQ-030 | Imported task state and dependency data are displayed as sourced observations alongside native task state. | [test_dry_run_adopts_manual_data_and_keeps_source_claims_separate](../.project-memory/test-evidence/20261231T214411229408Z-ccba9d49/RESULT.json), [browser](../.project-memory/test-evidence/20261231T214420639435Z-0f90dc83/RESULT.json) |
| REQ-032 | Imported run metadata is observed and leaves native acceptance unchanged. | [test_catalogue_history_links_and_development_evidence](../.project-memory/test-evidence/20261231T214411229408Z-ccba9d49/RESULT.json) |
| REQ-033 | Root next actions and handoff documents and recovery records are covered by the real memory-tree rehearsal. | [test_catalogue_history_links_and_development_evidence](../.project-memory/test-evidence/20261231T214411229408Z-ccba9d49/RESULT.json), [preservation](../.project-memory/test-evidence/20261231T214434291990Z-7e4142da/RESULT.json) |
| REQ-038 | Version conflicts and stale previews are surfaced. The overview and current-state views identify their source. | [test_stale_preview_local_edits_and_injected_failure](../.project-memory/test-evidence/20261231T214411229408Z-ccba9d49/RESULT.json), [browser](../.project-memory/test-evidence/20261231T214420639435Z-0f90dc83/RESULT.json) |
| REQ-069 | Old evidence cannot accept an amended requirement. A fresh run can reaffirm the task. | [test_new_requirement_revision_needs_current_evidence_and_masks_echo](../.project-memory/test-evidence/20261231T214411229408Z-ccba9d49/RESULT.json) |
| REQ-074 | Attached records produce events with the logical session ID. Verification records inherit the task session. | [test_measured_adapter_and_logical_session_history](../.project-memory/test-evidence/20261231T214411229408Z-ccba9d49/RESULT.json) |
| REQ-087 | Product recovery distinguishes active, expired and legacy unconfirmed work. | [test_native_lease_identifies_running_expired_and_legacy_operations](../.project-memory/test-evidence/20261231T214411229408Z-ccba9d49/RESULT.json) |
| REQ-089 | Reconciliation actions use expired or unconfirmed operation states. A current lease drives active state. | [test_native_lease_identifies_running_expired_and_legacy_operations](../.project-memory/test-evidence/20261231T214411229408Z-ccba9d49/RESULT.json) |
| REQ-096 | A duplicate import returns the original archive timestamp and fingerprint. | [test_archive_streams_large_input_and_preserves_bytes](../.project-memory/test-evidence/20261231T214411229408Z-ccba9d49/RESULT.json) |
| REQ-111 | Evidence persists the sampled requirement revisions and rejects stale acceptance. | [test_new_requirement_revision_needs_current_evidence_and_masks_echo](../.project-memory/test-evidence/20261231T214411229408Z-ccba9d49/RESULT.json) |
| REQ-112 | An incomplete run remains visible after more than 100 later completed runs. | [test_trusted_commands_record_pass_failure_timeout_and_acceptance](../.project-memory/test-evidence/20261231T214411229408Z-ccba9d49/RESULT.json) |
| REQ-113 | Verification coverage reports actual native acceptance and reopened amended requirements. | [test_new_requirement_revision_needs_current_evidence_and_masks_echo](../.project-memory/test-evidence/20261231T214411229408Z-ccba9d49/RESULT.json) |
| REQ-126 | POSIX descriptor-relative input rejects a directory that changes to a symlink before open. | [test_input_rejects_path_component_replaced_between_check_and_open](../.project-memory/test-evidence/20261231T214411229408Z-ccba9d49/RESULT.json) |
| REQ-128 | Request bodies, source scan limits and primary requirement and task response pages have explicit bounds. | [test_api_shares_state_and_retains_local_boundaries](../.project-memory/test-evidence/20261231T214411229408Z-ccba9d49/RESULT.json), [test_control_center_and_sync_share_scoped_services](../.project-memory/test-evidence/20261231T214411229408Z-ccba9d49/RESULT.json), [test_project_limits_and_source_names_with_hash_characters](../.project-memory/test-evidence/20261231T214411229408Z-ccba9d49/RESULT.json) |
| REQ-129 | A recognized credential value is absent from both the saved command and its echoed output. | [test_new_requirement_revision_needs_current_evidence_and_masks_echo](../.project-memory/test-evidence/20261231T214411229408Z-ccba9d49/RESULT.json) |
| REQ-133 | Rejected requests emit rate-limited audit warnings without including the supplied credential. | [test_api_shares_state_and_retains_local_boundaries](../.project-memory/test-evidence/20261231T214411229408Z-ccba9d49/RESULT.json) |
| REQ-137 | A package with valid digests and a missing task dependency fails before the restored project appears. | [test_semantically_inconsistent_backup_rolls_back_before_publication](../.project-memory/test-evidence/20261231T214411229408Z-ccba9d49/RESULT.json) |
| REQ-157 | The installed control center renders live API data and verifies safe memory inspection in WebKit. | [test_control_center_and_sync_share_scoped_services](../.project-memory/test-evidence/20261231T214411229408Z-ccba9d49/RESULT.json), [browser](../.project-memory/test-evidence/20261231T214420639435Z-0f90dc83/RESULT.json) |
| REQ-158 | WebKit exercises the portfolio, switching projects and registration. | [test_control_center_and_sync_share_scoped_services](../.project-memory/test-evidence/20261231T214411229408Z-ccba9d49/RESULT.json), [browser](../.project-memory/test-evidence/20261231T214420639435Z-0f90dc83/RESULT.json) |
| REQ-159 | Coverage, source claims, task links and evidence references have separate table columns and detail views. | [test_control_center_and_sync_share_scoped_services](../.project-memory/test-evidence/20261231T214411229408Z-ccba9d49/RESULT.json), [browser](../.project-memory/test-evidence/20261231T214420639435Z-0f90dc83/RESULT.json), [preservation](../.project-memory/test-evidence/20261231T214434291990Z-7e4142da/RESULT.json) |
| REQ-160 | Task queue displays source status, dependency IDs and native eligibility in a filterable table. | [test_control_center_and_sync_share_scoped_services](../.project-memory/test-evidence/20261231T214411229408Z-ccba9d49/RESULT.json), [browser](../.project-memory/test-evidence/20261231T214420639435Z-0f90dc83/RESULT.json) |
| REQ-163 | The installed browser tests session and checkpoint panels populated with real records. | [test_catalogue_history_links_and_development_evidence](../.project-memory/test-evidence/20261231T214411229408Z-ccba9d49/RESULT.json), [browser](../.project-memory/test-evidence/20261231T214420639435Z-0f90dc83/RESULT.json) |
| REQ-164 | Dashboard recovery consumes separate active, expired and unconfirmed operation lists. | [test_native_lease_identifies_running_expired_and_legacy_operations](../.project-memory/test-evidence/20261231T214411229408Z-ccba9d49/RESULT.json), [browser](../.project-memory/test-evidence/20261231T214420639435Z-0f90dc83/RESULT.json) |
| REQ-165 | Native verification details and imported evidence are distinct. Captured credential values are redacted. | [test_new_requirement_revision_needs_current_evidence_and_masks_echo](../.project-memory/test-evidence/20261231T214411229408Z-ccba9d49/RESULT.json), [browser](../.project-memory/test-evidence/20261231T214420639435Z-0f90dc83/RESULT.json) |
| REQ-182 | Clock-controlled expiry, injected batch interruption and concurrent checkpoints have distinct regressions. | [test_native_lease_identifies_running_expired_and_legacy_operations](../.project-memory/test-evidence/20261231T214411229408Z-ccba9d49/RESULT.json), [test_development_batch_reconciliation_and_concurrent_checkpoint](../.project-memory/test-evidence/20261231T214411229408Z-ccba9d49/RESULT.json) |
| REQ-184 | Negative path replacement and local authentication tests exercise the discovered boundaries. | [test_input_rejects_path_component_replaced_between_check_and_open](../.project-memory/test-evidence/20261231T214411229408Z-ccba9d49/RESULT.json), [test_api_shares_state_and_retains_local_boundaries](../.project-memory/test-evidence/20261231T214411229408Z-ccba9d49/RESULT.json) |
| REQ-200 | The original report is preserved. This independent report records each baseline observation and its specific closure evidence. | [audit_reconciliation](../.project-memory/test-evidence/20261231T214556838922Z-6a9f4381/RESULT.json) |
