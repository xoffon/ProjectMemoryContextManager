# OpenCode 2.1 benchmark

One paired run used the configured local llama.cpp model **Qwen4-35B-A3B**, the same model configuration, a 65,536-token configured context window and a 256-token output limit. Each arm asked the same two synthetic continuation questions within one fresh session. The baseline supplied the whole synthetic dossier with each question. The PMCM arm used scoped retrieval and a bounded context packet.

| Metric | Disabled | Enabled |
| --- | ---: | ---: |
| Tasks with expected answer | 1 / 2 | 2 / 2 |
| Provider-reported input tokens | 3197 | 2719 |
| Provider-reported output tokens | 973 | 147 |
| Input tokens by turn | 2549 → 648 | 2372 → 347 |
| Intentionally repeated dossier lines sent | 80 | 0 |
| Persisted OpenCode messages | 10 | 6 |
| Elapsed seconds | 86.369 | 29.069 |
| OpenCode process CPU seconds | 7.02 | 3.42 |
| OpenCode process RSS at completion (MiB) | 255.6 | 202.0 |
| OpenCode runtime files at completion (MiB) | 17.48 | 17.22 |
| PMCM SQLite size at completion (KiB) | 76 | 108 |
| Latest PMCM insertion estimate | Unavailable | 672 |

The enabled arm recorded 478 fewer tokens in OpenCode's provider-reported input field in this pair and completed both tasks. The baseline missed one expected answer. Output and elapsed differences reflect the different outcomes and generation behavior. The variant order was baseline first. One pair gives an observation for this workload and device.

CPU and RSS refer to the isolated OpenCode process. Runtime files and PMCM SQLite were measured on disk. The shared llama.cpp server's resource use was outside those samples. The paired log contains OpenCode’s input and output fields. It provides no separate cache counters. The PMCM context statistic is a UTF-8 byte estimate. Dashboard savings remain unavailable without a configured matched comparison.

The first benchmark harness treated a baseline task failure as a run failure. It preserved the full measured comparison. Evidence reconciliation checked the saved counters without repeating the local inference.

[Raw paired-run evidence](../.project-memory/test-evidence/20270101T120739900907Z-70e81577/stdout.log).
