import json, unittest
from datetime import datetime, timezone
from unittest.mock import patch
from organism_lab.tests import test_reserve_v3
from organism_lab.calendar_gap_recovery import recover_days
from organism_lab.reserve_v3 import report

class GapPreflight(unittest.TestCase):
    def setUp(self):
        self.fixture = test_reserve_v3.Native(); self.fixture.setUp(); self.addCleanup(self.fixture.doCleanups)
        self.fixture.migrate(); self.root=self.fixture.root
    def snapshot(self):
        return {str(p.relative_to(self.root)):p.read_bytes() for p in self.root.rglob('*') if p.is_file() and not p.is_symlink() and not p.name.endswith('.lock')}
    def recover(self):
        with patch('organism_lab.calendar_gap_recovery.datetime') as clock:
            clock.now.return_value=datetime(2026,12,15,tzinfo=timezone.utc)
            return recover_days(self.root, day='2026-12-15',lookback_days=2)
    def test_late_corruption_rejected_without_earlier_writes(self):
        bad=self.fixture.daily/'2026-12-15.json';bad.write_text('{}')
        before=self.snapshot()
        with self.assertRaises(ValueError): self.recover()
        self.assertEqual(self.snapshot(),before)
    def test_late_symlink_rejected_without_earlier_writes(self):
        bad=self.fixture.daily/'2026-12-15.json'
        try: bad.symlink_to(self.fixture.old)
        except OSError as e: self.skipTest(f"symlink unavailable: {e}")
        before=self.snapshot()
        with self.assertRaises(ValueError): self.recover()
        self.assertEqual(self.snapshot(),before); self.assertTrue(bad.is_symlink())
    def test_valid_existing_late_report_allows_gap_recovery(self):
        p=self.fixture.daily/'2026-12-15.json';p.write_text(json.dumps(report(self.fixture.anchor,'2026-12-15')))
        before=p.read_bytes();r=self.recover(); self.assertEqual(r['created_days'],['2026-12-13','2026-12-14']); self.assertEqual(p.read_bytes(),before)
