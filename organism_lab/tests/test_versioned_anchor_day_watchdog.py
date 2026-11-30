"""The V2 watchdog must preserve the historical V1 anchor-day report."""
import copy
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from organism_lab.calendar_cycle import _report_for_day
from organism_lab.versioned_calendar import (
    _hash, inspect_checkpoint, inspect_day_v2, migrate_checkpoint, run_day_v2,
)

FIX = Path(__file__).resolve().parent / "fixtures"
EXPECTED_ANCHOR = "c6e81cd608d5f4b5444199212f40e3646d5b1e4f8b3ac1cbd78704205f9ba063"


class AnchorDayWatchdogTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.state = self.root / "genome-state.json"
        self.day26 = self.root / "daily" / "2026-11-26.json"
        self.day26.parent.mkdir()
        shutil.copy2(FIX / "v1_checkpoint_2026-11-26.json", self.state)
        shutil.copy2(FIX / "v1_calendar_2026-11-26.json", self.day26)
        self.original_report = self.day26.read_bytes()
        self.original_state = self.state.read_bytes()

    def test_explicit_migration_accepts_original_anchor_day_readonly(self):
        old = inspect_checkpoint(self.state)
        self.assertEqual(old["sha256"], EXPECTED_ANCHOR)
        v2 = migrate_checkpoint(self.state, expected_anchor_sha=EXPECTED_ANCHOR)
        before_state = self.state.read_bytes()
        result = inspect_day_v2(self.root, day="2026-11-26")
        self.assertEqual((result["tick"], result["population"], result["births"],
                          result["control_births"]), (160, 12, 229, 0))
        self.assertEqual(self.state.read_bytes(), before_state)
        self.assertEqual(self.day26.read_bytes(), self.original_report)
        self.assertEqual(v2["anchor"], json.loads(self.original_state))

    def test_wrongly_resigned_anchor_day_report_is_rejected(self):
        migrate_checkpoint(self.state, expected_anchor_sha=EXPECTED_ANCHOR)
        before = self.state.read_bytes()
        forged = json.loads(self.day26.read_bytes())
        forged["observed"]["births"] += 1
        forged.pop("sha256")
        forged["sha256"] = _hash(forged)
        self.day26.write_text(json.dumps(forged), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, r"Daily (?:V2 )?report"):
            inspect_day_v2(self.root, day="2026-11-26")
        self.assertEqual(self.state.read_bytes(), before)

    def test_missing_anchor_report_and_wrong_day_fail_closed(self):
        migrate_checkpoint(self.state, expected_anchor_sha=EXPECTED_ANCHOR)
        with self.assertRaises(ValueError):
            inspect_day_v2(self.root, day="2026-11-25")
        self.day26.unlink()
        with self.assertRaises(FileNotFoundError):
            inspect_day_v2(self.root, day="2026-11-26")

    def test_post_anchor_day_still_requires_v2_and_preserves_v1_history(self):
        migrate_checkpoint(self.state, expected_anchor_sha=EXPECTED_ANCHOR)
        report = run_day_v2(self.root, day="2026-11-27", expected_anchor_sha=EXPECTED_ANCHOR)
        self.assertEqual(report["schema"], "cano-calendar-digital-cycle-v2")
        self.assertEqual(inspect_day_v2(self.root, day="2026-11-27")["status"], "verified")
        self.assertEqual(self.day26.read_bytes(), self.original_report)
        with self.assertRaises(ValueError):
            inspect_day_v2(self.root, day="2026-11-26")  # stale compared to 27-Nov state

    def test_anchor_day_symlink_report_denied_where_supported(self):
        migrate_checkpoint(self.state, expected_anchor_sha=EXPECTED_ANCHOR)
        target = self.root / "displaced-report.json"
        target.write_bytes(self.day26.read_bytes())
        self.day26.unlink()
        try:
            self.day26.symlink_to(target)
        except (NotImplementedError, OSError):
            self.skipTest("host does not permit local test symlinks")
        with self.assertRaisesRegex(ValueError, "symlink"):
            inspect_day_v2(self.root, day="2026-11-26")


if __name__ == "__main__":
    unittest.main()
