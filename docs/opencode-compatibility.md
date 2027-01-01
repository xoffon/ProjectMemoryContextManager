# OpenCode compatibility

## Runtime contract

| Component | Exercised scope |
| --- | --- |
| OpenCode 2.5.1 | macOS arm64 foreground V2 server, local plugin setup, authenticated session and message API, context hook, scoped events and registered tools |
| PMCM bridge protocol 1 | Explicit project opt-in, registered root matching, project-specific credentials and revocation |
| PMCM project dashboard | WebKit with project-scoped connection state, session, model, context estimates and provider-reported samples |
| OpenCode V1 | Outside the versioned V2 bridge contract |
| Other operating systems and OpenCode versions | No compatibility run recorded |

[Installed V2 contract](../.project-memory/test-evidence/20270101T104240443283Z-a717d761/RESULT.json). [Plugin behavior](../.project-memory/test-evidence/20270101T115256761661Z-a9f6143e/RESULT.json). [WebKit acceptance](../.project-memory/test-evidence/20270101T115454922379Z-339c4920/RESULT.json).

## Local models

The configured llama.cpp server exposed Qwen4-35B-A3B through its OpenAI-compatible loopback inventory. The installed local inventory had no Qwen3 entry. See the benchmark for actual model execution and token counts. The fixture provider used by integration tests is synthetic.

## Continuity and provenance

OpenCode retains its conversation in its own local database. PMCM keeps project-scoped observations, linked task context, and checkpoints separately. A reconnect can recover previously accepted PMCM observations and reopen a native OpenCode session by ID. Events emitted during a disconnected stream can be missed. The bridge sends a bounded buffer while the plugin is active. Connection and activity fields carry observed freshness. Provider-reported generation steps, context estimates and comparably measured savings have separate meanings.

[OpenCode V2 event API](https://opencode.ai/docs/build/api). [OpenCode compaction](https://opencode.ai/docs/compaction/).

The isolated continuity run reopened the same session after an OpenCode process restart. It also exercised explicit interruption, native compaction, model switching, a new session, exhausted context capacity and provider unavailability. The persistence test covers a fresh OpenCode process reading the same on-disk stores. A full machine reboot and native Qwen4 compaction have no separate acceptance run.

[Continuity evidence](../.project-memory/test-evidence/20270101T121235237643Z-6774f41d/RESULT.json). [Matched Qwen4 benchmark](opencode-benchmark.md). [Counter reconciliation](../.project-memory/test-evidence/20270101T121040027616Z-185a7a90/RESULT.json).
