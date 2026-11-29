"""V4 lineage assignment requires true OS task outcomes and bounded ancestry."""
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from organism_lab.lineage_task_primitives import DISPATCH, affine_binary_classifier
from organism_lab.lineage_worker_bridge import read_lineage, run_lineage_bridge, _digest, _canonical


def state_fixture():
    active = [
        {"identifier": 0, "parent": None, "generation": 0, "status": "active",
         "capabilities": list(DISPATCH)},
        {"identifier": 1, "parent": 0, "generation": 1, "status": "active",
         "capabilities": list(DISPATCH)},
        {"identifier": 2, "parent": 1, "generation": 2, "status": "active",
         "capabilities": list(DISPATCH)},
    ]
    dormant = [{"identifier": 3, "parent": 1, "generation": 2,
                "status": "dormant", "capabilities": list(DISPATCH)}]
    body = {"schema": "cano-v4-incremental-checkpoint-v1", "active": active,
            "dormant": dormant, "active_limit": 3, "births_admitted": 3,
            "completed_jobs": 42, "deaths": 0, "batches": [], "wake_events": [],
            "limits": {"per_batch": 2000, "max_active": 256, "total_births": 20000},
            "seed": 17, "origin_sha256": "origin"}
    return {**body, "sha256": _digest(body)}


def train(mask=13, bias=1):
    return [[x, ((mask & x).bit_count() & 1) ^ bias] for x in (0, 1, 2, 4, 8, 16)]


def assignments():
    return [
        {"virtual_id": 0, "job": {"type": "sha256_digest", "text": "CANO:alpha"},
         "expected": hashlib.sha256(b"CANO:alpha").hexdigest()},
        {"virtual_id": 1, "job": {"type": "sort_integer_batch", "values": [4, -9, 1, 1]},
         "expected": [-9, 1, 1, 4]},
        {"virtual_id": 2, "job": {"type": "affine_binary_classifier", "train": train(), "input": 3},
         "expected": ((13 & 3).bit_count() & 1) ^ 1},
        {"virtual_id": 0, "job": {"type": "sha256_digest", "text": "CANO:beta"},
         "expected": hashlib.sha256(b"CANO:beta").hexdigest()},
        {"virtual_id": 1, "job": {"type": "sort_integer_batch", "values": [3, -4, 8]},
         "expected": [-4, 3, 8]},
        {"virtual_id": 2, "job": {"type": "affine_binary_classifier", "train": train(7, 0), "input": 31},
         "expected": ((7 & 31).bit_count() & 1)},
    ]


class PrimitiveTests(unittest.TestCase):
    def test_three_capabilities_and_blind_affine(self):
        self.assertEqual(set(DISPATCH), {"affine_binary_classifier", "sort_integer_batch", "sha256_digest"})
        self.assertEqual(affine_binary_classifier({"train": train(), "input": 3}),
                         ((13 & 3).bit_count() & 1) ^ 1)
        self.assertEqual(DISPATCH["sort_integer_batch"]({"values": [-2, 3, 0]}), [-2, 0, 3])
        self.assertEqual(DISPATCH["sha256_digest"]({"text": "CANO"}), hashlib.sha256(b"CANO").hexdigest())

    def test_fail_closed_negative_controls(self):
        bad = [
            {"train": train()[:5], "input": 3},
            {"train": train()[:5] + [train()[0]], "input": 3},
            {"train": train(), "input": 1},  # not a heldout input
            {"train": [[x, 2] for x in (0, 1, 2, 4, 8, 16)], "input": 3},  # nonbinary label
            {"train": train(), "input": True},
        ]
        for item in bad:
            with self.subTest(job=item), self.assertRaises(ValueError):
                affine_binary_classifier(item)
        for fn, job in [(DISPATCH["sort_integer_batch"], {"values": [True]}),
                        (DISPATCH["sort_integer_batch"], {"values": list(range(65))}),
                        (DISPATCH["sha256_digest"], {"text": ""}),
                        (DISPATCH["sha256_digest"], {"text": "x" * 4097})]:
            with self.subTest(job=job), self.assertRaises(ValueError): fn(job)


class ReadonlyLineageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.lineage = self.root / "v4-checkpoint.json"
        self.ledger = self.root / "fresh-only.sqlite3"
        self.state = state_fixture()
        self.lineage.write_bytes(_canonical(self.state))

    def test_checkpoint_readback_is_strict(self):
        state, active = read_lineage(self.lineage)
        self.assertEqual((state["births_admitted"], len(active)), (3, 3))
        self.assertEqual(list(active), [0, 1, 2])

    def test_invalid_hash_and_ancestry_refused_before_ledger(self):
        data = json.loads(self.lineage.read_bytes())
        data["active"][2]["generation"] = 3
        self.lineage.write_bytes(_canonical(data))
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            read_lineage(self.lineage)
        body = {k: v for k, v in data.items() if k != "sha256"}
        data["sha256"] = _digest(body)
        self.lineage.write_bytes(_canonical(data))
        with self.assertRaisesRegex(ValueError, "ancestry"):
            read_lineage(self.lineage)
        self.assertFalse(self.ledger.exists())

    def test_dormant_or_unknown_ids_cannot_dispatch(self):
        for vid in (3, 9001, True):
            with self.subTest(virtual_id=vid), self.assertRaisesRegex(ValueError, "active"):
                run_lineage_bridge([{"virtual_id": vid,
                                     "job": {"type": "sha256_digest", "text": "abc"}}],
                                   lineage_path=self.lineage, ledger_path=self.ledger,
                                   expected_checkpoint_sha256=self.state["sha256"])
        self.assertFalse(self.ledger.exists())

    def test_unadvertised_capability_refused(self):
        with self.assertRaisesRegex(ValueError, "capability"):
            run_lineage_bridge([{"virtual_id": 0, "job": {"type": "run_shell", "command": "whoami"}}],
                               lineage_path=self.lineage, ledger_path=self.ledger,
                                   expected_checkpoint_sha256=self.state["sha256"])

    def test_distinct_real_pids_tasks_and_restart_idempotence(self):
        jobs = assignments()
        original_checkpoint = self.lineage.read_bytes()
        receipt_path = self.root / "bridge-evidence.json"
        a = run_lineage_bridge(jobs, lineage_path=self.lineage, ledger_path=self.ledger,
                               workers=2, receipt_path=receipt_path,
                               expected_checkpoint_sha256=self.state["sha256"])
        self.assertEqual((a["computed"], a["reused"], a["rejected"]), (6, 0, 0))
        self.assertEqual(len(a["actually_running_os_pids"]), 2)
        self.assertTrue(all(x["caller_expected_check"] == "matched" for x in a["records"]))
        self.assertTrue(all(x["status"] == "computed_unverified" for x in a["records"]))
        self.assertEqual(a["sha256"], _digest({k:v for k,v in a.items() if k != "sha256"}))
        self.assertEqual(self.lineage.read_bytes(), original_checkpoint)
        self.assertEqual(json.loads(receipt_path.read_bytes()), a)
        b = run_lineage_bridge(jobs, lineage_path=self.lineage, ledger_path=self.ledger, workers=2,
                               expected_checkpoint_sha256=self.state["sha256"])
        self.assertEqual((b["computed"], b["reused"]), (0, 6))
        self.assertEqual(b["actually_running_os_pids"], [])
        self.assertEqual(self.lineage.read_bytes(), original_checkpoint)
        with closing(sqlite3.connect(self.ledger)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM receipts").fetchone()[0], 6)
        with self.assertRaisesRegex(ValueError, "existing"):
            run_lineage_bridge(jobs, lineage_path=self.lineage, ledger_path=self.ledger,
                               receipt_path=receipt_path,
                               expected_checkpoint_sha256=self.state["sha256"])

    def test_false_expected_is_never_claimed_verified(self):
        job = assignments()[0]
        job["expected"] = "wrong"
        out = run_lineage_bridge([job], lineage_path=self.lineage,
                                 ledger_path=self.ledger, workers=1,
                                 expected_checkpoint_sha256=self.state["sha256"])
        self.assertEqual(out["records"][0]["caller_expected_check"], "mismatched")
        self.assertEqual(out["records"][0]["status"], "computed_unverified")

    def test_unbounded_assignment_and_ledger_collision_denied(self):
        with self.assertRaises(ValueError):
            run_lineage_bridge(assignments() * 6, lineage_path=self.lineage,
                               ledger_path=self.ledger,
                               expected_checkpoint_sha256=self.state["sha256"])
        with self.assertRaisesRegex(ValueError, "separate"):
            run_lineage_bridge(assignments()[:1], lineage_path=self.lineage,
                               ledger_path=self.lineage,
                               expected_checkpoint_sha256=self.state["sha256"])


if __name__ == "__main__":
    unittest.main()

class PinningAndReceiptSafetyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.state = state_fixture()
        self.source = self.root / "source-v4.json"
        self.source.write_bytes(_canonical(self.state))
        self.ledger = self.root / "fresh.sqlite3"

    def test_checkpoint_pin_is_mandatory_and_wrong_pin_refused_preflight(self):
        item = assignments()[:1]
        with self.assertRaisesRegex(ValueError, "pin"):
            run_lineage_bridge(item, lineage_path=self.source, ledger_path=self.ledger)
        with self.assertRaisesRegex(ValueError, "pinned"):
            run_lineage_bridge(item, lineage_path=self.source, ledger_path=self.ledger,
                               expected_checkpoint_sha256="0"*64)
        self.assertFalse(self.ledger.exists())

    def test_existing_output_refused_without_computing_or_modifying_evidence(self):
        output = self.root / "signed-report.json"
        output.write_text("pre-existing evidence", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "existing"):
            run_lineage_bridge(assignments()[:2], lineage_path=self.source,
                               ledger_path=self.ledger, receipt_path=output,
                               expected_checkpoint_sha256=self.state["sha256"])
        self.assertEqual(output.read_text(), "pre-existing evidence")
        self.assertFalse(self.ledger.exists())

class EngineBindingTests(unittest.TestCase):
    def test_real_engine_dispatches_each_v4_capability(self):
        from organism_lab.bounded_task_execution import execute
        self.assertEqual(execute({"type": "sort_integer_batch", "values": [5, -1, 2]}), [-1, 2, 5])
        self.assertEqual(execute({"type": "sha256_digest", "text": "abc"}), hashlib.sha256(b"abc").hexdigest())
        self.assertEqual(execute({"type": "affine_binary_classifier", "train": train(9, 1), "input": 7}),
                         ((9 & 7).bit_count() & 1) ^ 1)

    def test_primitive_source_edit_invalidates_existing_worker_cache(self):
        from organism_lab.verified_worker_pool import _engine_sha
        from unittest import mock
        original = Path.read_bytes
        baseline = _engine_sha()

        def altered(path):
            data = original(path)
            return data + b"# simulated version difference" if path.name == "lineage_task_primitives.py" else data

        with mock.patch.object(Path, "read_bytes", altered):
            different = _engine_sha()
        self.assertNotEqual(baseline, different)
