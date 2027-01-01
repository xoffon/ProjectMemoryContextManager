# Test Results

## Development Infrastructure

Observed successful checks:
- Environment and SQLite FTS5 validation.
- Checkpoint creation and duplicate prevention.
- Recovery analysis and JSON output.
- Supervisor one-shot execution.
- Integrity validation without errors.
- Successful command evidence recording.
- Intentional failure evidence recording (exit code 7).
- Compact status generation.

The intentional failure was expected.

These are infrastructure checks, not product
acceptance tests.

## Product Tests

No product tests have been executed.

- P1-01: P1-01-dependency-compatibility PASSED. Evidence .project-memory/test-evidence/20261231T191236106785Z-d52eb76f/RESULT.json.
- P1-01: P1-01-install-lock PASSED. Evidence .project-memory/test-evidence/20261231T191447732465Z-53908b83/RESULT.json.
- P1-01: P1-01-foundation PASSED. Evidence .project-memory/test-evidence/20261231T191455264912Z-0fa00202/RESULT.json.
- P1-01: P1-01-package-build PASSED. Evidence .project-memory/test-evidence/20261231T191455574205Z-3d88fbf6/RESULT.json.

- P1-02: P1-02-records PASSED. Evidence .project-memory/test-evidence/20261231T191931293458Z-15c93496/RESULT.json.

- P1-03: P1-03-workflow PASSED. Evidence .project-memory/test-evidence/20261231T192210720899Z-dc2abdb5/RESULT.json.

- P1-04: P1-04-recovery PASSED. Evidence .project-memory/test-evidence/20261231T194203715311Z-f7f91753/RESULT.json.

- P1-05: P1-05-security PASSED. Evidence .project-memory/test-evidence/20261231T194419392026Z-ebc8b4ad/RESULT.json.

- P1-06: P1-06-cli-help PASSED. Evidence .project-memory/test-evidence/20261231T194830220102Z-be645705/RESULT.json.
- P1-06: P1-06-interfaces PASSED. Evidence .project-memory/test-evidence/20261231T194907198950Z-ccc44a98/RESULT.json.
- P1-06: P1-06-dashboard-browser PASSED. Evidence .project-memory/test-evidence/20261231T195120987445Z-d52bb27e/RESULT.json.

- P1-07: P1-07-wheel-build PASSED. Evidence .project-memory/test-evidence/20261231T195431927660Z-c5b6ffec/RESULT.json.
- P1-07: P1-07-offline-install-py312 PASSED. Evidence .project-memory/test-evidence/20261231T195437985988Z-ff32a6eb/RESULT.json.
- P1-07: P1-07-offline-install-py314 PASSED. Evidence .project-memory/test-evidence/20261231T195500534640Z-dcb6bea7/RESULT.json.
- P1-07: P1-07-tests-py312 PASSED. Evidence .project-memory/test-evidence/20261231T195556570728Z-88d1385d/RESULT.json.
- P1-07: P1-07-tests-py314 PASSED. Evidence .project-memory/test-evidence/20261231T195605448797Z-dc78bf8e/RESULT.json.
- P1-07: P1-07-installed-dashboard PASSED. Evidence .project-memory/test-evidence/20261231T195613498737Z-f6fa2fca/RESULT.json.
- P1-07: P1-07-compatibility PASSED. Evidence .project-memory/test-evidence/20261231T195620470860Z-fc966211/RESULT.json.
- P1-07: P1-07-traceability PASSED. Evidence .project-memory/test-evidence/20261231T195732609725Z-add87c47/RESULT.json.

Resolved test-harness failures. P1-02 duplicated inherited fixtures on its first run (20261231T191912996146Z-6f96433a). The first WebKit smoke test used an incompatible completion-handler signature (20261231T195006546154Z-f9da6d53). The corrected runs passed.

- P11-01. P11-01-baseline passed. Evidence .project-memory/test-evidence/20261231T203535092788Z-f9699ddd/RESULT.json.
- P11-01. P11-01-reproductions passed. Evidence .project-memory/test-evidence/20261231T203543575641Z-b8f32e47/RESULT.json.

- P11-02. P11-02-sync passed. Evidence .project-memory/test-evidence/20261231T210220291188Z-6aaaac1c/RESULT.json.
- P11-02. P11-02-repository-preview passed. Evidence .project-memory/test-evidence/20261231T210232559721Z-d533f683/RESULT.json.

- P11-03. P11-03-hardening passed. Evidence .project-memory/test-evidence/20261231T212852963355Z-1d260b1a/RESULT.json.

- P11-04. P11-04-interfaces passed. Evidence .project-memory/test-evidence/20261231T213700040186Z-8518f054/RESULT.json.
- P11-04. P11-04-browser passed. Evidence .project-memory/test-evidence/20261231T213701989438Z-25f8d31c/RESULT.json.

- P11-05. P11-05-wheel passed. Evidence .project-memory/test-evidence/20261231T214355725875Z-8e270f16/RESULT.json.
- P11-05. P11-05-install-py312 passed. Evidence .project-memory/test-evidence/20261231T214356724061Z-7aaec04f/RESULT.json.
- P11-05. P11-05-install-py314 passed. Evidence .project-memory/test-evidence/20261231T214408415138Z-1050a3d9/RESULT.json.
- P11-05. P11-05-regression-py312 passed. Evidence .project-memory/test-evidence/20261231T214359715693Z-5fe155c4/RESULT.json.
- P11-05. P11-05-regression-py314 passed. Evidence .project-memory/test-evidence/20261231T214411229408Z-ccba9d49/RESULT.json.
- P11-05. P11-05-browser passed. Evidence .project-memory/test-evidence/20261231T214420639435Z-0f90dc83/RESULT.json.
- P11-05. P11-05-preservation passed. Evidence .project-memory/test-evidence/20261231T214434291990Z-7e4142da/RESULT.json.
- P11-05. P11-05-audit passed. Evidence .project-memory/test-evidence/20261231T214556838922Z-6a9f4381/RESULT.json.

- P21-01. P21-01-contract passed. Evidence .project-memory/test-evidence/20270101T104240443283Z-a717d761/RESULT.json.

- P21-02. P21-02-bridge passed. Evidence .project-memory/test-evidence/20270101T104831189611Z-951e9873/RESULT.json.

- P21-03. P21-03-live-plugin passed. Evidence .project-memory/test-evidence/20270101T115256761661Z-a9f6143e/RESULT.json.

- P21-04. P21-04-opencode-browser passed. Evidence .project-memory/test-evidence/20270101T115454922379Z-339c4920/RESULT.json.

- P21-05. P21-05-continuity passed. Evidence .project-memory/test-evidence/20270101T121235237643Z-6774f41d/RESULT.json.
- P21-05. P21-05-regression passed. Evidence .project-memory/test-evidence/20270101T121240493940Z-549db620/RESULT.json.
- P21-05. P21-05-benchmark-evidence passed. Evidence .project-memory/test-evidence/20270101T121040027616Z-185a7a90/RESULT.json.

- P21-06. P21-06-wheel passed. Evidence .project-memory/test-evidence/20270101T121446393579Z-a5f4706f/RESULT.json.
- P21-06. P21-06-offline-py312 passed. Evidence .project-memory/test-evidence/20270101T121447406758Z-aafe216d/RESULT.json.
- P21-06. P21-06-offline-py314 passed. Evidence .project-memory/test-evidence/20270101T121459032021Z-88680a32/RESULT.json.
- P21-06. P21-06-regression-py312 passed. Evidence .project-memory/test-evidence/20270101T121450378095Z-2fed42fb/RESULT.json.
- P21-06. P21-06-regression-py314 passed. Evidence .project-memory/test-evidence/20270101T121501615583Z-7b5d364c/RESULT.json.
- P21-06. P21-06-installed-opencode passed. Evidence .project-memory/test-evidence/20270101T121510422940Z-90369f25/RESULT.json.
- P21-06. P21-06-installed-browser passed. Evidence .project-memory/test-evidence/20270101T121514018948Z-0e1ab891/RESULT.json.
