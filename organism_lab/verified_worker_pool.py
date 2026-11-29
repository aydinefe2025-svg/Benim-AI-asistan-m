"""Opt-in finite OS-process CANO task pool with crash-resumable SQLite receipts.

This is real bounded computation of pre-approved task primitives by separate
operating-system processes, not an autonomous reasoning model, persistent daemon,
synthetic birth simulation, or general agent replication. No user Python/shell is
executed. Source tasks are discarded after execution; only outputs and hashes
remain in the explicitly named local SQLite file.
"""
from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
from contextlib import closing
import hashlib
import json
import multiprocessing
import os
from pathlib import Path
import sqlite3

from .verified_task_runner import run_job

MAX_WORKERS = 2
MAX_BATCH = 32
MAX_BATCH_BYTES = 65_536
SCHEMA = "cano-bounded-os-worker-pool-v1"
_FIRST_TASK_BARRIER = None


def _pool_initializer(start_barrier):
    global _FIRST_TASK_BARRIER
    _FIRST_TASK_BARRIER = start_barrier


def _canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False)


def _digest(value):
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


def _engine_sha():
    """Tie cached receipts to the exact task/pool code, not just task arguments."""
    root = Path(__file__).parent
    relevant = ("bounded_task_execution.py", "verified_task_runner.py",
                "local_candidate_evaluation.py", "verified_worker_pool.py",
                "lineage_task_primitives.py")
    entries = [(name, hashlib.sha256((root / name).read_bytes()).hexdigest())
               for name in relevant if (root / name).is_file()]
    return _digest(entries)


def _compute(job):
    global _FIRST_TASK_BARRIER
    if _FIRST_TASK_BARRIER is not None:
        # Force each of the explicitly provisioned processes to execute a real
        # initial task; no ghost process is counted as an active worker.
        barrier = _FIRST_TASK_BARRIER
        _FIRST_TASK_BARRIER = None
        barrier.wait(timeout=15)
    try:
        outcome = run_job(job)  # one approved deterministic primitive
        if outcome.get("status") != "computed_unverified":
            raise ValueError("unexpected verified status without external oracle")
        return {"outcome": outcome, "worker_pid": os.getpid()}
    except (ValueError, TypeError, OverflowError) as exc:
        return {"rejected": type(exc).__name__, "worker_pid": os.getpid()}


def _read_record(conn, digest, source_sha):
    row = conn.execute(
        "SELECT task_type,result_json,worker_pid,receipt_digest FROM receipts"
        " WHERE task_sha256=? AND source_sha256=?",
        (digest, source_sha),
    ).fetchone()
    if row is None:
        return None
    task_type, result_json, pid, receipt_sha = row
    try:
        result = json.loads(result_json)
        wrapped = {"task_sha256": digest, "source_sha256": source_sha,
                   "task_type": task_type, "result": result,
                   "status": "computed_unverified", "worker_pid": pid}
        if _digest(wrapped) != receipt_sha:
            raise ValueError("receipt integrity check failed")
        return wrapped
    except (ValueError, TypeError) as exc:
        raise ValueError("receipt integrity check failed") from exc


def _save(conn, rec):
    # Primary-key uniqueness prevents duplicate persistent receipts on restart.
    saved_json = _canonical(rec["result"])
    stamp = _digest(rec)
    with conn:
        conn.execute(
            "INSERT OR IGNORE INTO receipts"
            " (task_sha256, source_sha256, task_type, result_json, worker_pid, receipt_digest)"
            " VALUES (?,?,?,?,?,?)",
            (rec["task_sha256"], rec["source_sha256"], rec["task_type"], saved_json,
             rec["worker_pid"], stamp),
        )
    current = _read_record(conn, rec["task_sha256"], rec["source_sha256"])
    if current is None:
        raise ValueError("receipt was not committed")
    return current


def run_pool(jobs, *, ledger_path, workers=2):
    """Evaluate <=32 jobs with 1..2 independent OS processes, safely and once per receipt.

    A crash before the receipt commit may repeat a computation on restart; no
    exactly-once *execution* guarantee is claimed. Persistent receipt IDs are
    idempotent. A stored result is computed, NOT externally truth-verified.
    """
    if type(workers) is not int or not 1 <= workers <= MAX_WORKERS:
        raise ValueError("worker budget must be 1 or 2")
    if not isinstance(jobs, list) or not 1 <= len(jobs) <= MAX_BATCH:
        raise ValueError("task budget must be 1..32")
    try:
        encoded = _canonical(jobs).encode("utf-8")
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("task input not finite JSON") from exc
    if len(encoded) > MAX_BATCH_BYTES:
        raise ValueError("task payload exceeds 64 KiB")

    path = Path(ledger_path)
    if path.is_symlink() or not path.name or str(path) == ":memory:":
        raise ValueError("explicit nonsymlink SQLite ledger file required")
    path.parent.mkdir(parents=True, exist_ok=True)
    source_sha = _engine_sha()
    records = [None] * len(jobs)
    seen = set()
    first_by_digest = {}
    duplicate_checks = []
    pending = []
    computed = reused = invalid = duplicate = 0
    worker_pids = set()

    with closing(sqlite3.connect(path, timeout=10.0)) as con:
        con.execute("PRAGMA busy_timeout=10000")
        # Refuse to open an unrelated or incompatible application database.
        existing_tables = {row[0] for row in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        if existing_tables - {"receipts"}:
            raise ValueError("unrelated SQLite database refused")
        if "receipts" in existing_tables:
            names = [row[1] for row in con.execute("PRAGMA table_info(receipts)")]
            if names != ["task_sha256", "source_sha256", "task_type", "result_json",
                         "worker_pid", "receipt_digest"]:
                raise ValueError("incompatible receipt ledger refused")
        con.execute("""CREATE TABLE IF NOT EXISTS receipts (
            task_sha256 TEXT NOT NULL,
            source_sha256 TEXT NOT NULL,
            task_type TEXT NOT NULL,
            result_json TEXT NOT NULL,
            worker_pid INTEGER NOT NULL,
            receipt_digest TEXT NOT NULL,
            PRIMARY KEY (task_sha256, source_sha256)
        )""")
        for i, job in enumerate(jobs):
            if not isinstance(job, dict):
                records[i] = {"index": i, "status": "rejected", "reason": "invalid_task"}
                invalid += 1
                continue
            digest = _digest(job)
            if digest in seen:
                records[i] = {"index": i, "status": "duplicate", "task_sha256": digest}
                duplicate_checks.append((i, first_by_digest[digest]))
                duplicate += 1
                continue
            seen.add(digest)
            first_by_digest[digest] = i
            saved = _read_record(con, digest, source_sha)
            if saved is not None:
                if saved["task_type"] != job.get("type"):
                    raise ValueError("receipt integrity task type mismatch")
                records[i] = {"index": i, **saved, "from_ledger": True}
                reused += 1
            else:
                pending.append((i, digest, job))

        if pending:
            # Spawn even on POSIX, matching the Windows process-boundary semantics.
            effective_workers = min(workers, len(pending))
            context = multiprocessing.get_context("spawn")
            start_barrier = (context.Barrier(effective_workers)
                             if effective_workers > 1 else None)
            with ProcessPoolExecutor(max_workers=effective_workers,
                                     mp_context=context,
                                     initializer=_pool_initializer,
                                     initargs=(start_barrier,)) as executor:
                futures = [(i, digest, job, executor.submit(_compute, job))
                           for i, digest, job in pending]
                for i, digest, job, future in futures:
                    reply = future.result(timeout=20)
                    worker_pids.add(reply["worker_pid"])
                    if "rejected" in reply:
                        records[i] = {"index": i, "status": "rejected", "reason": reply["rejected"]}
                        invalid += 1
                        continue
                    outcome = reply["outcome"]
                    if outcome["task_sha256"] != digest or outcome["task_type"] != job.get("type"):
                        raise ValueError("worker result identity mismatch")
                    rec = {"task_sha256": digest, "source_sha256": source_sha,
                           "task_type": outcome["task_type"],
                           "result": outcome["result"], "status": "computed_unverified",
                           "worker_pid": reply["worker_pid"]}
                    saved = _save(con, rec)
                    records[i] = {"index": i, **saved, "from_ledger": False}
                    computed += 1

    # Do not mislabel repeat invalid tasks as successful duplicates.
    for later, first in duplicate_checks:
        if records[first]["status"] == "rejected":
            records[later] = {"index": later, "status": "rejected",
                              "reason": "duplicate_invalid_task"}
            duplicate -= 1
            invalid += 1
    if any(x is None for x in records):
        raise RuntimeError("worker pool did not resolve all tasks")
    return {"schema": SCHEMA, "submitted": len(jobs), "computed": computed,
            "reused": reused, "invalid": invalid, "duplicate_in_batch": duplicate,
            "worker_pids": sorted(worker_pids), "source_sha256": source_sha,
            "records": records,
            "claim_level": "computed_unverified", "bounded_worker_limit": workers}


def main(argv=None):
    import argparse
    import sys
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="bounded JSON file containing {'jobs': [...]}")
    parser.add_argument("--ledger", required=True, help="explicit local SQLite receipt file")
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args(argv)
    try:
        input_path = Path(args.input)
        if input_path.stat().st_size > MAX_BATCH_BYTES:
            raise ValueError("input too large")
        payload = json.loads(input_path.read_bytes())
        if not isinstance(payload, dict) or set(payload) != {"jobs"}:
            raise ValueError("expected {'jobs': [...]}")
        result = run_pool(payload["jobs"], ledger_path=args.ledger, workers=args.workers)
        print(_canonical(result))
        return int(result["invalid"] > 0)
    except (OSError, ValueError, TypeError) as exc:
        print(json.dumps({"status": "rejected", "reason": type(exc).__name__}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
