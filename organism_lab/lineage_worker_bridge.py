"""Bind bounded V4 virtual lineage *labels* to real CANO task worker processes.

Virtual worker identifiers are NOT OS processes or biological organisms.
Only a versioned, checksum-valid V4-active identity can be assigned one of its
three narrow, already-advertised capabilities. The actual finite computation
is performed by the existing two-process verified_worker_pool. No V4 checkpoint,
production state, real-world resource, or scheduled job is modified.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import tempfile

from .bounded_task_execution import gate_result
from .lineage_task_primitives import CAPABILITIES
from .verified_worker_pool import MAX_BATCH, run_pool

CHECKPOINT_SCHEMA = "cano-v4-incremental-checkpoint-v1"
RESULT_SCHEMA = "cano-v4-real-process-task-bridge-v1"
MAX_CHECKPOINT_BYTES = 5_000_000
MAX_LINEAGE_BIRTHS = 20_000
MAX_ASSIGNMENT_BYTES = 131_072


def _canonical(obj):
    return (json.dumps(obj, sort_keys=True, ensure_ascii=False,
                       separators=(",", ":"), allow_nan=False) + "\n").encode("utf-8")


def _digest(obj):
    return hashlib.sha256(_canonical(obj)).hexdigest()


def read_lineage(path):
    path = Path(path)
    if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_CHECKPOINT_BYTES:
        raise ValueError("missing, unsafe, or oversized V4 checkpoint")
    doc = json.loads(path.read_bytes())
    if not isinstance(doc, dict) or doc.get("schema") != CHECKPOINT_SCHEMA:
        raise ValueError("unexpected V4 checkpoint schema")
    body = {k: v for k, v in doc.items() if k != "sha256"}
    if _digest(body) != doc.get("sha256"):
        raise ValueError("V4 checkpoint SHA-256 mismatch")
    births, limit = doc.get("births_admitted"), doc.get("active_limit")
    active, dormant = doc.get("active"), doc.get("dormant")
    if (type(births) is not int or not 0 <= births <= MAX_LINEAGE_BIRTHS
            or type(limit) is not int or not 1 <= limit <= 256
            or not isinstance(active, list) or not isinstance(dormant, list)
            or not 1 <= len(active) <= limit
            or len(active) + len(dormant) != births + 1
            or doc.get("deaths") != 0):
        raise ValueError("inconsistent lineage counts or resource cap")
    all_records = active + dormant
    mapping = {}
    for rec in all_records:
        if not isinstance(rec, dict):
            raise ValueError("invalid lineage record")
        idx = rec.get("identifier")
        if type(idx) is not int or not 0 <= idx <= births or idx in mapping:
            raise ValueError("duplicate or invalid lineage identifier")
        expected_status = "active" if rec in active else "dormant"
        if rec.get("status") != expected_status:
            raise ValueError("lineage record status mismatch")
        capabilities = rec.get("capabilities")
        if (not isinstance(capabilities, list)
                or len(capabilities) != len(CAPABILITIES)
                or set(capabilities) != set(CAPABILITIES)):
            raise ValueError("invalid inherited capability schema")
        generation = rec.get("generation")
        if type(generation) is not int or generation < 0 or generation > births:
            raise ValueError("invalid generation count")
        mapping[idx] = rec
    if len(mapping) != births + 1:
        raise ValueError("noncontiguous lineage IDs")
    for idx, rec in mapping.items():
        parent = rec.get("parent")
        if idx == 0:
            if parent is not None or rec["generation"] != 0:
                raise ValueError("founder ancestry corrupted")
        elif (type(parent) is not int or not 0 <= parent < idx
              or mapping[parent]["generation"] + 1 != rec["generation"]):
            raise ValueError("descendant ancestry or generation corrupted")
    return doc, {item["identifier"]: item for item in active}


def _write_receipt_exclusive(path, report):
    """Atomic create-only report; never replaces a prior evidence receipt."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_symlink() or path.exists():
        raise ValueError("refusing to replace existing audit receipt")
    fd, temporary = tempfile.mkstemp(prefix=".cano-v4-bridge-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(_canonical(report))
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.link(temporary, path)  # atomic no-overwrite on Windows/Unix local FS
        except FileExistsError as exc:
            raise ValueError("concurrent receipt writer: no overwrite") from exc
        if path.read_bytes() != _canonical(report):
            raise ValueError("audit receipt readback differs")
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def run_lineage_bridge(assignments, *, lineage_path, ledger_path, workers=2,
                       receipt_path=None, expected_checkpoint_sha256=None):
    """Run finite V4-capability tasks under verified active lineage labels.

    'expected' is a CALLER-PROVIDED check, not an externally authenticated
    oracle. A match is never upgraded to a science-grade 'verified' claim.
    """
    if (not isinstance(expected_checkpoint_sha256, str)
            or len(expected_checkpoint_sha256) != 64
            or any(c not in "0123456789abcdef" for c in expected_checkpoint_sha256)):
        raise ValueError("caller must explicitly pin a 64-character V4 SHA-256")
    checkpoint, active = read_lineage(lineage_path)
    if expected_checkpoint_sha256 != checkpoint["sha256"]:
        raise ValueError("checkpoint does not match pinned expected SHA-256")
    if not isinstance(assignments, list) or not 1 <= len(assignments) <= MAX_BATCH:
        raise ValueError("assignments exceed finite job budget")
    try:
        if len(_canonical(assignments)) > MAX_ASSIGNMENT_BYTES:
            raise ValueError("assignment/expected-values byte budget exceeded")
    except (TypeError, OverflowError, UnicodeError, RecursionError) as exc:
        raise ValueError("assignments are not bounded JSON") from exc
    ledger = Path(ledger_path)
    lineage = Path(lineage_path)
    if (ledger.name in ("genome-state.json", "v4-batched-checkpoint.json")
            or ledger.resolve() == lineage.resolve()
            or ledger.suffix.lower() not in (".sqlite3", ".db")):
        raise ValueError("separate explicit SQLite ledger required")
    if receipt_path is not None:
        output = Path(receipt_path)
        if (output.resolve() in (lineage.resolve(), ledger.resolve())
                or output.is_symlink() or output.exists()):
            raise ValueError("refusing existing or unsafe audit receipt")
    jobs, normalized = [], []
    for item in assignments:
        if not isinstance(item, dict) or not {"virtual_id", "job"} <= set(item):
            raise ValueError("assignment must include virtual_id and job")
        if set(item) - {"virtual_id", "job", "expected"}:
            raise ValueError("unexpected assignment fields")
        ident = item["virtual_id"]
        if type(ident) is not int or ident not in active:
            raise ValueError("only existing active V4 virtual identities can dispatch")
        job = item["job"]
        if (not isinstance(job, dict) or job.get("type") not in CAPABILITIES
                or job["type"] not in active[ident]["capabilities"]):
            raise ValueError("unavailable V4 capability")
        jobs.append(job)
        normalized.append(item)
    ledger_result = run_pool(jobs, ledger_path=ledger, workers=workers)
    records = []
    assert len(ledger_result["records"]) == len(assignments)
    for item, rec in zip(normalized, ledger_result["records"]):
        identity = active[item["virtual_id"]]
        entry = {"virtual_id": item["virtual_id"],
                 "generation": identity["generation"],
                 "task_type": item["job"]["type"],
                 "status": rec["status"]}
        for key in ("worker_pid", "task_sha256", "result", "from_ledger", "reason"):
            if key in rec:
                entry[key] = rec[key]
        if "expected" in item and "result" in rec:
            verdict = gate_result(rec["result"], expected=item["expected"])["status"]
            entry["caller_expected_check"] = "matched" if verdict == "verified" else "mismatched"
        records.append(entry)
    report_body = {"schema": RESULT_SCHEMA,
                   "lineage_checkpoint_sha256": checkpoint["sha256"],
                   "virtual_birth_records": checkpoint["births_admitted"],
                   "virtual_active_slots": len(active),
                   "actually_running_os_pids": ledger_result["worker_pids"],
                   "pool_source_sha256": ledger_result["source_sha256"],
                   "computed": ledger_result["computed"],
                   "reused": ledger_result["reused"],
                   "rejected": ledger_result["invalid"],
                   "records": records,
                   "claim_level": "real_fixed_function_os_tasks; virtual IDs are audit labels, not processes"}
    report = {**report_body, "sha256": _digest(report_body)}
    if receipt_path is not None:
        _write_receipt_exclusive(Path(receipt_path), report)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lineage", required=True)
    parser.add_argument("--ledger", required=True)
    parser.add_argument("--assignments", required=True)
    parser.add_argument("--receipt-out", required=True)
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--expect-checkpoint-sha256", required=True)
    ns = parser.parse_args(argv)
    input_path = Path(ns.assignments)
    if input_path.is_symlink() or not input_path.is_file() or input_path.stat().st_size > MAX_ASSIGNMENT_BYTES:
        raise ValueError("missing or oversized assignment file")
    doc = json.loads(input_path.read_bytes(),
                     parse_constant=lambda value: (_ for _ in ()).throw(ValueError("invalid JSON constant")))
    if not isinstance(doc, dict) or set(doc) != {"assignments"}:
        raise ValueError("expected JSON {'assignments': [...]} structure")
    report = run_lineage_bridge(doc["assignments"], lineage_path=ns.lineage,
                                ledger_path=ns.ledger, workers=ns.workers,
                                receipt_path=ns.receipt_out,
                                expected_checkpoint_sha256=ns.expect_checkpoint_sha256)
    print(json.dumps({"status": "completed", "sha256": report["sha256"],
                      "computed": report["computed"], "reused": report["reused"]}, sort_keys=True))


if __name__ == "__main__":
    main()
