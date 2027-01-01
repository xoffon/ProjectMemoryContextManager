# OpenCode 2.1 discovery and architecture

Installed OpenCode 2.5.1 loaded a project-local JavaScript plugin in an isolated loopback server. The plugin registered lifecycle, prompt, context, compaction, event and custom tool interfaces. The probe verified authentication, location, session creation, prompt admission, message retrieval and the context hook with a separate local fixture provider. Fixture counters are synthetic.

- V2 foreground server uses Basic authentication with username `opencode`. Session creation and prompt replies wrap data. The observed prompt request accepts `text` and `resume`.
- `ctx.location.project` provides root identity. Some events have a location and execution events can omit it. Only known project-local session IDs may supply that association. The event stream can miss observations during reconnect.
- The context hook exposes user messages, system parts, session ID, model reference and model options. The model catalogue reports its declared context and output limits. A completed generation step carries token counts and file information. Actual model selection and provider counts remain distinct from PMCM estimates.
- The configured llama.cpp loopback endpoint listed Qwen4-35B-A3B. Qwen3 was absent from that inventory. Record model tests separately from advertised availability.

[Installed contract evidence](../.project-memory/test-evidence/20270101T104240443283Z-a717d761/RESULT.json). [OpenCode server plugins](https://opencode.ai/docs/build/plugins/server/). [V2 API](https://opencode.ai/docs/build/api). [V2 provider configuration](https://opencode.ai/docs/providers/).

## Implementation decisions

- Bundle a standalone local V2 plugin in the PMCM wheel. Activation is explicit for an existing registered root. Per-project credentials permit only the OpenCode bridge. The existing dashboard and native PMCM API retain their separate authentication.
- Keep tasks, source observations and verification evidence in SQLite with immutable revision history and deterministic event IDs. Derive connection and interruption from observed events and lease freshness. Use existing checkpoint and Git inspection services.
- The Python bridge selects current task requirements and bounded local context. The plugin inserts a user-level data block with a provenance marker and keeps OpenCode in charge of compaction. Context uses the model envelope surfaced by OpenCode and a labeled UTF-8 estimate.
- Keep one compact continuation path for `Devam et` and `Continue`. The same external session can be reopened in OpenCode. A new session can recover the latest PMCM task and verified state through the bridge.
- Test with a synthetic project and the installed OpenCode. Keep model endpoints and capabilities in config. Measure matched model runs separately from the local fixture. Global config, live model service state, and other projects remain outside the release workflow.
