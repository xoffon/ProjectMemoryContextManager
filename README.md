# Project Memory & Context Manager

PMCM 0.2.0 keeps project requirements, decisions, evidence, tasks and continuation context in a local SQLite database. It works without a model, agent or cloud account.

## Install

Use Python 3.12 or later with SQLite FTS5. From the checkout, create an isolated environment and install the pinned dependencies.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.lock
.venv/bin/python -m pip install --no-deps --no-build-isolation .
.venv/bin/pmcm doctor
```

To install offline, use a wheelhouse containing the locked dependency wheels for your interpreter and OS, along with the PMCM wheel. Use pip’s `--no-index --find-links PATH` options. The product defaults to `~/.pmcm/memory.sqlite3`. Use `PMCM_DB` or the root `--db` option to choose another local database.

## Try it

The demo creates and removes its own synthetic temporary project and database.

```sh
.venv/bin/python examples/demo.py --cli .venv/bin/pmcm
```

Register a directory you are authorized to use and start the loopback dashboard.

```sh
.venv/bin/pmcm project add Demo /absolute/path/to/demo
.venv/bin/pmcm dashboard
```

Open [the local dashboard](http://127.0.0.1:8765) and enter the token printed at startup. To supply a token, set `PMCM_API_TOKEN` to a locally generated 32–256 character ASCII URL-safe secret before starting the server.

- [OpenCode setup, activation and recovery](docs/opencode-setup.md)
- [OpenCode compatibility](docs/opencode-compatibility.md)
- [OpenCode benchmark](docs/opencode-benchmark.md)
- [Update to 0.1.1 and synchronize existing memory](docs/upgrade-0.1.1.md)
- [Phase 1.1 independent audit](docs/phase-1-1-audit.md)
- [CLI and REST API](docs/usage.md)
- [Architecture, storage and extension interfaces](docs/architecture.md)
- [Security and trust model](docs/security.md)
- [Backup, recovery and troubleshooting](docs/recovery.md)
- [Compatibility and Phase 1 acceptance](docs/phase-1-acceptance.md)
