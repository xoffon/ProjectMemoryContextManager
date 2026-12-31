# Architecture and data model

Typer and FastAPI adapt the same service classes. The dashboard uses local HTML, CSS and JavaScript and calls FastAPI with an in-memory bearer credential. Application services decide project scope, verify relationships and use explicit SQLite transactions. Shell operations are limited to read-only Git inspection and verification commands provided by the operator.

## SQLite

The database is authoritative. Exports are derived application data. Import and amendment are explicit operations. SQLite foreign keys are enabled for each transaction.

| Storage | Purpose |
|---|---|
| `projects` | Independent stable IDs, canonical roots, metadata, lifecycle status and per-project settings |
| `records` | Current typed records with composite project, kind and record identity and a content digest |
| `record_history` | Immutable JSON revisions keyed by project, kind, ID and revision |
| `originals` | Source bytes and SHA-256 fingerprints for requirements and archive imports |
| `events` | Append-only event sequence scoped to one project |
| `search_index` | FTS5 index of titles and bodies, maintained by record triggers |

Migration 1 creates the project registry and audit events. Migration 2 creates current records, history, original sources and FTS5. A new database applies both migrations. Opening an older PMCM database runs pending migrations inside one write transaction. SQLite’s application ID prevents treating an unrelated database as a PMCM store, and `user_version` rejects unsupported schema versions. Keep a verified memory package before upgrading. Migration does not write to registered source roots.

Requirements link directly to original source IDs and line or JSON references. Decomposition and amendment retain the original. Task records link to requirement IDs and depend on verified tasks. Verification stores a run before command execution and records the final outcome afterward. A run that never completes is visible in recovery. Task acceptance requires inspection and an explicit decision. Product checkpoints record a bounded source manifest, Git state, open operations and incomplete tasks as observations.

## Context and extension contracts

The input ceiling equals the configured window minus reserved output. The supported window is 4096–1048576 tokens. The defaults are 65536 and 8192. At 50%, 65%, 75%, 85% and 90% of the input ceiling, status flags recommend monitoring, checkpointing, compaction, rollover and postponing expensive operations. These flags report current state. Background work starts only through an explicit runner.

The default count of UTF-8 bytes is a conservative estimate for ordinary subword tokenizers. A custom counter identifies its method and whether it measured tokens. Context assembly keeps the local security rules, project security policy and current requirements ahead of optional records. An oversized mandatory segment causes an unsatisfiable-budget error. Optional inputs use stable ordering, deduplication and explicit omission references. Compaction creates a derived package and keeps the original records.

`pmcm/adapters.py` defines `Tokenizer.count`, `Retrieval.search`, `Summarizer.compact` and `SessionOrchestrator.transition`. `Context` accepts compatible tokenizer, retrieval and summarization implementations. `Sessions` accepts a logical transition adapter and a context service. `ModelAdapter` and `AgentAdapter` define provider-independent extension contracts. Local deterministic mocks exercise the boundaries without network calls. Logical rollover persists a successor and a continuation package without controlling an external session.
