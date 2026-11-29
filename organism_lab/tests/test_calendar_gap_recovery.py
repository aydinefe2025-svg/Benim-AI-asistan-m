"""Recovery regressions for an actual skipped synthetic calendar day."""
from datetime import datetime, timedelta, timezone
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from organism_lab.calendar_cycle import run_day
from organism_lab.calendar_gap_recovery import recover_days
from organism_lab.genome_checkpoint import read_checkpoint
from organism_lab.versioned_calendar import inspect_checkpoint, run_day_v2

FIXTURES = Path(__file__).parent / "fixtures"
ROOT = Path(__file__).resolve().parents[2]


class GapRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_skipped_v1_day_backfilled_without_rewriting_checkpoint_or_history(self):
        run_day(self.root, day="2026-11-07")
        run_day(self.root, day="2026-11-09")  # 08 was skipped by the scheduler
        state_path = self.root / "genome-state.json"
        prior_path = self.root / "daily" / "2026-11-07.json"
        current_path = self.root / "daily" / "2026-11-09.json"
        original = (state_path.read_bytes(), prior_path.read_bytes(), current_path.read_bytes())
        self.assertFalse((self.root / "daily" / "2026-11-08.json").exists())
        recovered = recover_days(self.root, day="2026-11-09", lookback_days=2)
        self.assertEqual(recovered["recovered_prior_days"], ["2026-11-08"])
        self.assertEqual(recovered["created_days"], ["2026-11-08"])
        self.assertEqual((state_path.read_bytes(), prior_path.read_bytes(), current_path.read_bytes()), original)
        self.assertEqual(json.loads((self.root / "daily" / "2026-11-08.json").read_bytes())["tick"], 16)
        self.assertEqual(recover_days(self.root, day="2026-11-09", lookback_days=2)["created_days"], [])
        self.assertEqual(read_checkpoint(state_path)["ticks"], 24)

    def test_no_prior_checkpoint_creates_missing_days_bounded_by_epoch(self):
        result = recover_days(self.root, day="2026-11-09", lookback_days=2)
        self.assertEqual(result["created_days"], ["2026-11-07", "2026-11-08", "2026-11-09"])
        self.assertEqual(read_checkpoint(self.root / "genome-state.json")["ticks"], 24)
        self.assertEqual(recover_days(self.root, day="2026-11-09", lookback_days=2)["created_days"], [])

    def test_tampered_old_report_blocks_recovery_and_preserves_checkpoint(self):
        run_day(self.root, day="2026-11-07")
        run_day(self.root, day="2026-11-09")
        old = self.root / "daily" / "2026-11-07.json"
        state = self.root / "genome-state.json"
        before = state.read_bytes()
        doc = json.loads(old.read_bytes())
        doc["observed"]["births"] = -42
        old.write_text(json.dumps(doc))
        with self.assertRaises(ValueError):
            recover_days(self.root, day="2026-11-09", lookback_days=2)
        self.assertFalse((self.root / "daily" / "2026-11-08.json").exists())
        self.assertEqual(state.read_bytes(), before)

    def test_v2_does_not_overwrite_historical_v1_anchor(self):
        self.root.joinpath("daily").mkdir()
        state = self.root / "genome-state.json"
        hist = self.root / "daily" / "2026-11-26.json"
        shutil.copy2(FIXTURES / "v1_checkpoint_2026-11-26.json", state)
        shutil.copy2(FIXTURES / "v1_calendar_2026-11-26.json", hist)
        anchor_sha = inspect_checkpoint(state)["sha256"]
        run_day_v2(self.root, day="2026-11-27", expected_anchor_sha=anchor_sha)
        run_day_v2(self.root, day="2026-11-29", expected_anchor_sha=anchor_sha)
        saved = state.read_bytes(), hist.read_bytes()
        self.assertFalse((self.root / "daily" / "2026-11-28.json").exists())
        result = recover_days(self.root, day="2026-11-29", lookback_days=3)
        self.assertEqual(result["v1_history_skipped"], ["2026-11-26"])
        self.assertEqual(result["recovered_prior_days"], ["2026-11-28"])
        self.assertEqual((state.read_bytes(), hist.read_bytes()), saved)
        self.assertEqual(inspect_checkpoint(state)["schema"], "genome-replay-checkpoint-v2")
        self.assertEqual(recover_days(self.root, day="2026-11-29", lookback_days=3)["created_days"], [])

    def test_invalid_future_and_unbounded_windows_fail_closed(self):
        with self.assertRaises(ValueError):
            recover_days(self.root, day=(datetime.now(timezone.utc).date()+timedelta(days=1)).isoformat())
        for lookback in (True, -1, 32):
            with self.subTest(lookback=lookback), self.assertRaises(ValueError):
                recover_days(self.root, day="2026-11-09", lookback_days=lookback)

    def test_real_scheduler_uses_recovery_runner(self):
        content = (ROOT / ".github" / "workflows" / "cano-digital-organism-calendar.yml").read_text(encoding="utf-8")
        self.assertIn("python -m organism_lab.calendar_gap_recovery --state-dir", content)
        self.assertIn("--lookback-days 14", content)
        self.assertNotIn('python -m organism_lab.calendar_cycle --state-dir "$STATE_DIR" --day "$UTC_DAY"', content)

if __name__ == "__main__":
    unittest.main()
