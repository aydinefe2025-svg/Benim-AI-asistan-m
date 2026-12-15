"""Restore owner-scoped colony snapshots only into an empty local colony.

Validate all relationships before starting a transaction; never overwrite data.
"""
from __future__ import annotations

import json
import re
import sqlite3
from core.agent_colony import AgentColony, validate_repeat_metrics
from core.agent_review_loop import AgentReviewLoop
from core.collaborative_mission import CollaborativeMission


def restore_empty_colony(colony, snapshot):
    return _restore_empty_colony(colony, snapshot)


def _restore_empty_colony(colony, snapshot, *, before_commit=None):
    if not isinstance(snapshot, dict):
        raise ValueError("Invalid snapshot")
    agents, feedback, reviews = (snapshot.get(k) for k in ("agents", "feedback", "reviews"))
    # Older snapshots predate collaborative missions and remain restorable.
    missions = snapshot.get("missions", [])
    benchmarks = snapshot.get("benchmarks", [])
    if not all(isinstance(v, list) for v in
               (agents, feedback, reviews, missions, benchmarks)):
        raise ValueError("Invalid snapshot collections")
    if (len(agents) > colony.max_agents or len(feedback) > 10000
            or len(reviews) > 1000 or len(missions) > 1000
            or len(benchmarks) > 100):
        raise ValueError("Snapshot quota exceeded")
    ids = [a.get("id") for a in agents if isinstance(a, dict)]
    if len(ids) != len(agents) or any(not isinstance(i, str) or not i for i in ids) or len(set(ids)) != len(ids):
        raise ValueError("Invalid agent IDs")
    by_id = {a["id"]: a for a in agents}
    for a in agents:
        if a.get("parent_id") is not None and a["parent_id"] not in by_id:
            raise ValueError("Missing parent")
        if a.get("state") not in ("active", "inactive"):
            raise ValueError("Invalid agent state")
        if type(a.get("generation")) is not int or not 0 <= a["generation"] <= 3:
            raise ValueError("Invalid generation")
        if not all(isinstance(a.get(k), str) and a[k] for k in ("role", "instructions", "created_at")):
            raise ValueError("Invalid agent")
        if a["parent_id"] is None and a["generation"] != 0:
            raise ValueError("Invalid founder")
        if a["parent_id"] is not None and a["generation"] != by_id[a["parent_id"]]["generation"] + 1:
            raise ValueError("Invalid lineage")
    for row in feedback:
        if not isinstance(row, dict) or row.get("agent_id") not in by_id:
            raise ValueError("Invalid feedback agent")
        if type(row.get("id")) is not int or type(row.get("accepted")) is not int or row["accepted"] not in (0,1):
            raise ValueError("Invalid feedback")
        if not all(isinstance(row.get(k), str) for k in ("task", "lesson", "evidence", "created_at")):
            raise ValueError("Invalid feedback fields")
    for row in reviews:
        if not isinstance(row, dict) or row.get("author_id") not in by_id or row.get("reviewer_id") not in by_id:
            raise ValueError("Invalid review agents")
        if row["author_id"] == row["reviewer_id"]:
            raise ValueError("Self-review not allowed")
        if not all(isinstance(row.get(k), str) for k in
                   ("id", "task", "draft", "critique", "revision", "status", "created_at")):
            raise ValueError("Invalid review fields")
    benchmark_columns = (
        "id", "agent_id", "dataset_ref", "benchmark_sha256",
        "baseline_passed", "candidate_passed", "total_cases",
        "baseline_reproducible", "candidate_reproducible",
        "improved_cases", "regressed_cases", "created_at",
    )
    seen_benchmark_ids = set()
    for row in benchmarks:
        if (not isinstance(row, dict)
                or set(row) not in (set(benchmark_columns),
                                    set(benchmark_columns) | {"repeat_metrics_json"})):
            raise ValueError("Invalid benchmark receipt fields")
        if (not isinstance(row["id"], str) or not 1 <= len(row["id"]) <= 80
                or row["id"] in seen_benchmark_ids
                or row["agent_id"] not in by_id
                or not isinstance(row["dataset_ref"], str)
                or not re.fullmatch(r"[A-Za-z0-9._:-]{1,120}", row["dataset_ref"])
                or not isinstance(row["benchmark_sha256"], str)
                or not re.fullmatch(r"[a-f0-9]{64}", row["benchmark_sha256"])
                or not isinstance(row["created_at"], str)
                or not row["created_at"] or len(row["created_at"]) > 80):
            raise ValueError("Invalid benchmark receipt")
        seen_benchmark_ids.add(row["id"])
        numeric = ("baseline_passed", "candidate_passed", "total_cases",
                   "baseline_reproducible", "candidate_reproducible",
                   "improved_cases", "regressed_cases")
        if any(type(row[k]) is not int for k in numeric):
            raise ValueError("Invalid benchmark numeric fields")
        total = row["total_cases"]
        if (not 1 <= total <= 10
                or not 0 <= row["baseline_passed"] <= total
                or not 0 <= row["candidate_passed"] <= total
                or row["baseline_reproducible"] not in (0, 1)
                or row["candidate_reproducible"] not in (0, 1)
                or not 0 <= row["improved_cases"] <= min(total - row["baseline_passed"], row["candidate_passed"])
                or not 0 <= row["regressed_cases"] <= min(row["baseline_passed"], total - row["candidate_passed"])
                or not 0 <= row["improved_cases"] + row["regressed_cases"] <= total
                or (row["candidate_passed"] - row["baseline_passed"]
                    != row["improved_cases"] - row["regressed_cases"])):
            raise ValueError("Inconsistent benchmark receipt")
        if "repeat_metrics_json" in row:
            encoded = row["repeat_metrics_json"]
            if (not isinstance(encoded, str) or len(encoded) > 1024
                    or validate_repeat_metrics(json.loads(encoded), row) != encoded):
                raise ValueError("Invalid repeat receipt")

    seen_mission_ids = set()
    for row in missions:
        if not isinstance(row, dict) or not all(
                isinstance(row.get(k), str) and row[k]
                for k in ("id", "task", "stages", "status", "created_at")):
            raise ValueError("Invalid mission")
        if row["id"] in seen_mission_ids or len(row["task"]) > 1200:
            raise ValueError("Duplicate or oversized mission")
        seen_mission_ids.add(row["id"])
        if row["status"] not in ("review_pending", "blocked", "running") or len(row["stages"]) > 60000:
            raise ValueError("Invalid mission status or stages")
        try:
            stages = json.loads(row["stages"])
        except (ValueError, TypeError):
            raise ValueError("Invalid mission JSON") from None
        roles = [s.get("role") if isinstance(s, dict) else None for s in stages] if isinstance(stages, list) else []
        if (not isinstance(stages, list) or len(stages) > 4 or
                roles != ["planner", "researcher", "reviewer", "synthesis"][:len(stages)] or
                (row["status"] == "review_pending" and len(stages) != 4)):
            raise ValueError("Invalid mission stage sequence")
        for stage in stages:
            if (not isinstance(stage.get("agent_id"), str)
                    or stage["agent_id"] not in by_id
                    or not isinstance(stage.get("output"), str)
                    or not stage["output"].strip()
                    or len(stage["output"]) > 12000):
                raise ValueError("Invalid mission stage")
    CollaborativeMission(colony)
    AgentReviewLoop(colony)
    with colony._db() as db:
        db.execute("BEGIN IMMEDIATE")
        for table in ("colony_agents", "colony_feedback", "colony_reviews",
                      "colony_missions", "colony_benchmarks", "colony_benchmark_repeats"):
            if db.execute("SELECT COUNT(*) FROM " + table).fetchone()[0]:
                raise RuntimeError("Restore requires empty colony")
        for a in sorted(agents, key=lambda item: item['generation']):
            db.execute("INSERT INTO colony_agents VALUES (?,?,?,?,?,?,?)",
                       tuple(a[k] for k in ("id","parent_id","generation","role","instructions","state","created_at")))
        for row in feedback:
            db.execute("INSERT INTO colony_feedback VALUES (?,?,?,?,?,?,?)",
                       tuple(row[k] for k in ("id","agent_id","task","lesson","evidence","accepted","created_at")))
        for row in reviews:
            db.execute("INSERT INTO colony_reviews VALUES (?,?,?,?,?,?,?,?,?)",
                       tuple(row[k] for k in ("id","task","author_id","reviewer_id","draft","critique","revision","status","created_at")))
        for row in benchmarks:
            db.execute("INSERT INTO colony_benchmarks VALUES (" +
                       ",".join("?" for _ in benchmark_columns) + ")",
                       tuple(row[k] for k in benchmark_columns))
            if "repeat_metrics_json" in row:
                db.execute("INSERT INTO colony_benchmark_repeats VALUES (?,?)",
                           (row["id"], row["repeat_metrics_json"]))
        for row in missions:
            # An imported in-flight process is no longer running in this process;
            # require explicit operator resume rather than making duplicate calls.
            db.execute("INSERT INTO colony_missions VALUES (?,?,?,?,?)",
                       (row["id"], row["task"], row["stages"],
                        "blocked" if row["status"] == "running" else row["status"],
                        row["created_at"]))
        # Verify inside the same transaction, so any SQL trigger or database
        # mutation that changes a restored row causes a rollback, not a false
        # success or a partially committed restore. Do not silently drop fields.
        collections = (
            ("colony_agents", agents), ("colony_feedback", feedback),
            ("colony_reviews", reviews),
            ("colony_benchmarks", benchmarks),
            ("colony_missions", [
                {**item, "status": "blocked"} if item["status"] == "running" else item
                for item in missions
            ]),
        )
        for table, expected in collections:
            saved = (colony._benchmark_rows(db) if table == "colony_benchmarks"
                     else [dict(row) for row in db.execute("SELECT * FROM " + table)])
            canonical = lambda rows: sorted(rows, key=lambda row: str(row["id"]))
            if canonical(saved) != canonical(expected):
                raise RuntimeError("Colony snapshot readback mismatch")
        # Keep the SQLite write lock through remote promotion. If that call
        # fails, the local transaction rolls back. A remote commit followed by
        # a local commit failure is still not distributed atomicity.
        if before_commit is not None:
            before_commit()
    return len(agents)


def restore_owner_backup(colony, snapshot_store, owner_key, *, approved=False, revision=None,
                         archive_incomplete_missions=False):
    """Restore one authenticated owner's PostgreSQL backup with explicit consent.

    The caller must authenticate the owner before passing owner_key. Never
    retrieve data for another owner or overwrite an existing colony. The
    shared transactional restore verifies every row before committing.
    """
    if approved is not True:
        raise PermissionError("Explicit restore confirmation required")
    if (not isinstance(owner_key, str) or not owner_key.strip()
            or len(owner_key) > 128):
        raise ValueError("Authenticated owner key required")
    # Reject an already occupied local target before any remote promotion or
    # legacy archive write. The transactional restore also checks emptiness.
    CollaborativeMission(colony)
    AgentReviewLoop(colony)
    with colony._db() as db:
        for table in ("colony_agents", "colony_feedback", "colony_reviews",
                      "colony_missions", "colony_benchmarks", "colony_benchmark_repeats"):
            if db.execute("SELECT COUNT(*) FROM " + table).fetchone()[0]:
                raise RuntimeError("Restore requires empty colony")
    latest = snapshot_store.load(owner_key)
    if revision is None:
        snapshot = latest
    else:
        if type(revision) is not int or revision < 1:
            raise ValueError("Invalid snapshot revision")
        snapshot = snapshot_store.load_archived(owner_key, revision)
    if snapshot is None:
        raise LookupError("No backup for authenticated owner")
    if type(archive_incomplete_missions) is not bool:
        raise ValueError("archive_incomplete_missions must be a boolean")
    if revision is not None and latest is None:
        raise RuntimeError("Current owner snapshot is missing")
    if not archive_incomplete_missions:
        # An archived revision is a deliberate rollback. Promote the selected
        # snapshot to the owner's current version while archiving the previous
        # current version, so later checkpoints compare against the restored
        # state instead of rejecting it as stale. Verify the actual target
        # under its write lock before moving the durable pointer.
        if revision is not None:
            def promote_revision():
                snapshot_store.save_versioned_verified(
                    owner_key, snapshot, expected_prior=latest, archive_prior=True)
            return _restore_empty_colony(colony, snapshot, before_commit=promote_revision)
        return restore_empty_colony(colony, snapshot)

    # Older releases wrote mission rows containing only id/status. They cannot
    # be reconstructed because task text, stages and timestamp are absent.
    # Keep those original rows in a versioned revision before excluding them
    # from the active snapshot; never silently discard the only copy.
    if not isinstance(snapshot, dict) or not isinstance(snapshot.get("missions", []), list):
        raise ValueError("Invalid snapshot missions")
    required = ("id", "task", "stages", "status", "created_at")
    missions = snapshot.get("missions", [])
    restorable = [row for row in missions
                  if isinstance(row, dict) and all(key in row for key in required)]
    incomplete = len(missions) - len(restorable)
    active_snapshot = {**snapshot, "missions": restorable}
    def archive_legacy():
        snapshot_store.save_versioned_verified(
            owner_key, active_snapshot, expected_prior=latest, archive_prior=True)
    count = _restore_empty_colony(colony, active_snapshot,
                                  before_commit=archive_legacy if incomplete or revision is not None else None)
    return {"agent_count": count, "archived_incomplete_missions": incomplete}


def restore_colony_json_bytes(colony, raw):
    """Import a bounded, explicitly supplied UTF-8 JSON backup into an empty colony.

    The data is never executed; relational validation is delegated to the same
    fail-closed, transactional restore used by authenticated PostgreSQL backups.
    """
    if not isinstance(raw, (bytes, bytearray)) or len(raw) > 2_000_000:
        raise ValueError("Invalid or oversized backup")
    try:
        snapshot = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("Invalid JSON backup") from exc
    return restore_empty_colony(colony, snapshot)
