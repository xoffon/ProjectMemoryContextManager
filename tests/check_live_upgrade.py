"""Rehearse sync on a disposable snapshot of the PMCM product's own registry."""

import os
from pathlib import Path
import sqlite3
import tempfile

from pmcm.control import Control
from pmcm.memory_sync import MemorySync
from pmcm.projects import Projects
from pmcm.requirements import Requirements
from pmcm.store import Store


def main():
    project_root = Path(__file__).resolve().parents[1]
    source = (Path.home() / ".pmcm" / "memory.sqlite3").as_uri() + "?mode=ro"
    with tempfile.TemporaryDirectory(dir=os.environ["PMCM_TEST_ROOT"]) as tmp:
        copy = Path(tmp) / "rehearsal.sqlite3"
        with sqlite3.connect(source, uri=True) as upstream, sqlite3.connect(copy) as target:
            upstream.execute("PRAGMA query_only=ON")
            roots = [row[0] for row in upstream.execute("SELECT root FROM projects")]
            if roots != [str(project_root)]:
                raise RuntimeError("The rehearsal accepts only a database containing the PMCM registration alone.")
            upstream.backup(target)
        store = Store(copy)
        project = Projects(store).list()[0]
        pid = project["id"]
        with store.transaction() as db:
            before = dict(db.execute("SELECT id,digest FROM records WHERE project_id=?", (pid,)).fetchall())
            originals = dict(db.execute("SELECT id,digest FROM originals WHERE project_id=?", (pid,)).fetchall())
        assert len(before) >= 202 and originals
        sync = MemorySync(store)
        preview = sync.run(pid)
        assert not preview["conflicts"] and preview["dry_run"]
        result = sync.run(pid, dry_run=False, expected=preview["fingerprint"])
        assert result["applied"]
        with store.transaction() as db:
            after = dict(db.execute("SELECT id,digest FROM records WHERE project_id=?", (pid,)).fetchall())
            sources = dict(db.execute("SELECT id,digest FROM originals WHERE project_id=?", (pid,)).fetchall())
        assert all(after[key] == value for key, value in before.items())
        assert all(sources[key] == value for key, value in originals.items())
        cover = Requirements(store).coverage(pid)
        assert len(cover["requirements"]) == 200
        assert cover["counts"] == {"verified": 0, "blocked": 0, "open": 200}
        assert cover["source_counts"].get("VERIFIED") == 200
        dashboard = Control(store).project(pid)
        assert dashboard["overview"]["current"]["provenance"]["source"].endswith("PROJECT_OVERVIEW.md")
        assert "has not started" not in dashboard["overview"]["current"]["body"]
        assert dashboard["current_state"]["current"]["provenance"]["source"].endswith("CURRENT_STATE.md")
        repeat = sync.run(pid, dry_run=False)
        assert not any(repeat["counts"].get(action, 0) for action in ("create", "update", "adopt"))
        print(f"Rehearsal preserved {len(before)} original manual records and {len(originals)} source baseline, "
              f"loaded {result['files']} source files, and kept 200 source claims distinct from native acceptance.")


if __name__ == "__main__":
    main()
