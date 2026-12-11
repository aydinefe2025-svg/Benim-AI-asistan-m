"""Real PostgreSQL CANO colony snapshot validation with synthetic owners.

No production user records, externally triggered agents, or paid providers.
Never print a database URL or credentials.
"""
from __future__ import annotations

import os
import uuid
import tempfile
from pathlib import Path

from core.agent_colony import AgentColony
from core.colony_restore import restore_owner_backup

from core.colony_postgres import ColonySnapshotStore



def check_postgres_to_sqlite_recovery(url, suffix):
    """Prove an owner-specific PostgreSQL backup restores into fresh local SQLite."""
    with tempfile.TemporaryDirectory() as folder:
        original = AgentColony(Path(folder) / "original.sqlite3")
        founder = original.create_founder("research", "Research with sources")
        reviewer = original.spawn(founder, "evidence-reviewer", "Review", approved=True)
        original.feedback(founder, "synthetic task", "Keep receipts",
                          "ci-synthetic-evidence", accepted=True)
        with original._db() as db:
            snapshot = {
                "agents": [dict(row) for row in db.execute(
                    "SELECT * FROM colony_agents ORDER BY id")],
                "feedback": [dict(row) for row in db.execute(
                    "SELECT * FROM colony_feedback ORDER BY id")],
                "reviews": [],
                "missions": [],
            }
        owner = "ci-colony-recover-" + suffix
        store = ColonySnapshotStore(url)
        assert store.save_verified(owner, snapshot) is True
        recovered = AgentColony(Path(folder) / "recovered.sqlite3")
        try:
            restore_owner_backup(recovered, store, owner, approved=False)
        except PermissionError:
            pass
        else:
            raise AssertionError("Restore without approval was accepted")
        assert restore_owner_backup(
            recovered, ColonySnapshotStore(url), owner, approved=True) == 2
        assert recovered.get(reviewer)["parent_id"] == founder
        assert recovered.lessons(founder)[0]["lesson"] == "Keep receipts"
        with recovered._db() as db:
            restored_agents = [dict(row) for row in db.execute(
                "SELECT * FROM colony_agents ORDER BY id")]
            restored_feedback = [dict(row) for row in db.execute(
                "SELECT * FROM colony_feedback ORDER BY id")]
        assert restored_agents == snapshot["agents"]
        assert restored_feedback == snapshot["feedback"]
        try:
            restore_owner_backup(recovered, store, owner, approved=True)
        except RuntimeError:
            pass
        else:
            raise AssertionError("Restore overwrote an existing colony")
        unrelated = AgentColony(Path(folder) / "unrelated.sqlite3")
        try:
            restore_owner_backup(
                unrelated, store, "ci-other-" + suffix, approved=True)
        except LookupError:
            pass
        else:
            raise AssertionError("Unrelated owner received a backup")
        with unrelated._db() as db:
            assert db.execute("SELECT count(*) FROM colony_agents").fetchone()[0] == 0

def _require_disposable_crash_database(url):
    """Do not perform fault injection against an external or owner database."""
    from urllib.parse import urlsplit
    parts = urlsplit(url)
    if (parts.scheme not in ("postgres", "postgresql")
            or parts.hostname not in ("localhost", "127.0.0.1")
            or parts.username != "ci_user" or parts.path != "/ci_persistence"
            or parts.query or parts.fragment):
        raise RuntimeError("Crash test requires disposable local CI database")


def _crash_child(url, path, owner, revision, phase):
    """Exit the actual client process at a PostgreSQL transaction boundary."""
    from contextlib import contextmanager
    import psycopg
    _require_disposable_crash_database(url)
    if not owner.startswith("ci-crash-") or phase not in ("before", "after"):
        raise ValueError("Invalid synthetic crash case")

    class CrashStore(ColonySnapshotStore):
        def save_versioned_verified(self, *args, **kwargs):
            if phase == "before":
                @contextmanager
                def crash_before_commit(*connect_args, **connect_kwargs):
                    with psycopg.connect(*connect_args, **connect_kwargs) as db:
                        yield db
                        os._exit(71)
                self.connect = crash_before_commit
            super().save_versioned_verified(*args, **kwargs)
            os._exit(72)

    restore_owner_backup(AgentColony(path), CrashStore(url), owner,
                         approved=True, revision=revision)
    raise AssertionError("Expected process termination did not occur")


def check_postgres_restore_crash_boundaries(url, suffix):
    """Real PG current/revision preservation and fresh SQLite recovery."""
    import subprocess
    import sys
    _require_disposable_crash_database(url)

    def snapshot(agent_id):
        return {"agents": [{"id": agent_id, "parent_id": None,
                            "generation": 0, "role": "research",
                            "instructions": "Synthetic", "state": "active",
                            "created_at": "2026-01-01"}],
                "feedback": [], "reviews": [], "missions": []}

    store = ColonySnapshotStore(url)
    other = "ci-crash-other-" + suffix
    other_snapshot = snapshot("unrelated")
    assert store.save_versioned_verified(other, other_snapshot)
    for phase, exit_code in (("before", 71), ("after", 72)):
        owner = "ci-crash-" + phase + "-" + suffix
        historical, current = snapshot("historic"), snapshot("current")
        assert store.save_versioned_verified(owner, historical)
        assert store.save_versioned_verified(owner, current, expected_prior=historical)
        revisions = store.list_archived(owner)
        assert len(revisions) == 1
        revision = revisions[0]["revision"]
        with tempfile.TemporaryDirectory(prefix="cano-pg-crash-") as folder:
            path = Path(folder) / "local.sqlite3"
            proc = subprocess.run(
                [sys.executable, "-m", "scripts.check_postgres_colony_snapshot",
                 "--crash-child", str(path), owner, str(revision), phase],
                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                timeout=30, check=False)
            if proc.returncode != exit_code:
                raise RuntimeError("Unexpected synthetic crash child exit: "
                                   + str(proc.returncode))
            local = AgentColony(path)
            with local._db() as db:
                assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
                assert db.execute("SELECT COUNT(*) FROM colony_agents").fetchone()[0] == 0
            reopened = ColonySnapshotStore(url)
            expected = current if phase == "before" else historical
            assert reopened.load(owner) == expected
            assert reopened.load(other) == other_snapshot
            archived = [reopened.load_archived(owner, item["revision"])
                        for item in reopened.list_archived(owner)]
            assert archived == ([historical] if phase == "before"
                                else [current, historical])
            assert restore_owner_backup(local, reopened, owner, approved=True) == 1
            assert AgentColony(path).get(expected["agents"][0]["id"]) == expected["agents"][0]
        print("PASS: real PostgreSQL restore crash", phase,
              "commit; local rollback, preserved versions, fresh recovery")


def main():
    url = os.environ["TEST_DATABASE_URL"]
    suffix = uuid.uuid4().hex
    owner, other = "ci-colony-" + suffix, "ci-other-" + suffix
    store = ColonySnapshotStore(url)
    store.initialize()
    original = {
        "agents": [{"id": "synthetic-founder", "role": "research"}],
        "feedback": [{"id": "synthetic-lesson", "accepted": 0}],
        "reviews": [],
        "missions": [{"id": "synthetic-mission", "status": "blocked"}],
    }
    assert store.save_verified(owner, original) is True
    reopened = ColonySnapshotStore(url)
    assert reopened.load(owner) == original, "Reopened connection lost backup"
    assert reopened.load(other) is None, "Another owner accessed a snapshot"
    updated = {**original, "missions": original["missions"] + [
        {"id": "synthetic-recovered", "status": "review_pending"}]}
    assert reopened.save_verified(owner, updated) is True
    assert ColonySnapshotStore(url).load(owner) == updated, "Update readback failed"
    assert ColonySnapshotStore(url).load(other) is None, "Owner isolation broken"
    try:
        store.save_verified("", original)
    except ValueError:
        pass
    else:
        raise AssertionError("Unauthenticated owner accepted")
    assert reopened.load(owner) == updated, "Failed write damaged existing data"
    check_postgres_to_sqlite_recovery(url, suffix)
    check_postgres_restore_crash_boundaries(url, suffix)
    print("CANO colony PostgreSQL: verified readback, fresh connection, "
          "owner isolation, update and invalid-owner protection OK")


if __name__ == "__main__":
    import sys
    if len(sys.argv) == 6 and sys.argv[1] == "--crash-child":
        _crash_child(os.environ["TEST_DATABASE_URL"], Path(sys.argv[2]),
                     sys.argv[3], int(sys.argv[4]), sys.argv[5])
    elif len(sys.argv) == 1:
        _require_disposable_crash_database(os.environ["TEST_DATABASE_URL"])
        main()
    else:
        raise SystemExit("Invalid test arguments")
