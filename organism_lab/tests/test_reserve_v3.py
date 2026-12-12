import json, tempfile, unittest, hashlib, shutil, subprocess, sys, os
from datetime import datetime, timezone
from unittest.mock import patch
from pathlib import Path
from organism_lab.versioned_calendar import inspect_checkpoint, _report_v2, _hash
from organism_lab.calendar_cycle import run_day
from organism_lab.calendar_health import inspect_day
from organism_lab.calendar_gap_recovery import recover_days
from organism_lab.reserve_v3 import migrate_reserve, PLAN
FIXTURES=Path(__file__).parent/'fixtures'/'reserve_v3'
A=FIXTURES/'anchor_288.json'
OLD=FIXTURES/'actual_anchor.json'
class Native(unittest.TestCase):
 def setUp(self):
  self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup);self.root=Path(self.t.name);self.state=self.root/'genome-state.json';shutil.copyfile(A,self.state);self.anchor=inspect_checkpoint(self.state);self.daily=self.root/'daily';self.daily.mkdir();self.old=self.daily/'2026-12-12.json';self.old.write_bytes((json.dumps(_report_v2(self.anchor['anchor'],day='2026-12-12'),sort_keys=True,separators=(',',':'))+'\n').encode());self.before=self.old.read_bytes()
 def migrate(self):return migrate_reserve(self.root,expected_v2_sha=self.anchor['sha256'],expected_plan_sha=_hash(PLAN))
 def test_native_calendar_and_watchdog(self):
  self.migrate();self.assertEqual(inspect_day(self.root,day='2026-12-12')['tick'],288);r=run_day(self.root,day='2026-12-13');self.assertEqual(r['tick'],296);self.assertEqual(r['schema'],'cano-calendar-digital-cycle-v3-reserve');self.assertEqual(inspect_day(self.root,day='2026-12-13')['tick'],296);self.assertEqual(self.old.read_bytes(),self.before)
 def test_gap_recovery_existing_entrypoint(self):
  shutil.copyfile(OLD,self.state);self.old.unlink();self.anchor=inspect_checkpoint(self.state);p=self.daily/'2026-12-04.json';p.write_text(json.dumps(_report_v2(self.anchor['anchor'],day='2026-12-04')));before=p.read_bytes();self.migrate();r=recover_days(self.root,day='2026-12-12',lookback_days=8);self.assertEqual(len(r['created_days']),8);self.assertEqual(p.read_bytes(),before);self.assertEqual(inspect_day(self.root,day='2026-12-12')['tick'],288)
 def test_history_and_replay(self):
  self.migrate();run_day(self.root,day='2026-12-27');d=inspect_checkpoint(self.state);self.assertEqual(_hash(d['state']),'7ee1e333b8134377037495a770853347e92ac275f14863fc7e4e2d9ed5ae6f7a');self.assertEqual(_hash(d['ledger']),'20e3e0024e9d5761dffdf86ee08f1d11b081a19646157b9a2c0d84815ffdcbbb');self.assertEqual(d['state']['metrics']['population'],12);before=self.state.read_bytes();run_day(self.root,day='2026-12-13');self.assertEqual(self.state.read_bytes(),before);self.assertEqual(self.old.read_bytes(),self.before)
 def test_wrong_pin_and_exhaustion(self):
  before=self.state.read_bytes();
  with self.assertRaises(ValueError):migrate_reserve(self.root,expected_v2_sha='0'*64,expected_plan_sha=_hash(PLAN))
  self.assertEqual(self.state.read_bytes(),before);self.migrate();before=self.state.read_bytes()
  with self.assertRaises(ValueError):run_day(self.root,day='2026-12-28')
  self.assertEqual(self.state.read_bytes(),before)
 def test_tampered_report_no_advance(self):
  self.migrate();p=self.daily/'2026-12-13.json';p.write_text('{}');before=self.state.read_bytes()
  with self.assertRaises(ValueError):run_day(self.root,day='2026-12-13')
  self.assertEqual(self.state.read_bytes(),before)
 def test_tampered_checkpoint_rehashed(self):
  self.migrate();d=inspect_checkpoint(self.state);d['ledger']['reserve']=1;d['sha256']=_hash({k:v for k,v in d.items() if k!='sha256'});self.state.write_text(json.dumps(d));
  with self.assertRaises(ValueError):inspect_checkpoint(self.state)
 def test_gap_expiry_has_no_partial_writes(self):
  self.migrate();before=self.state.read_bytes()
  with patch('organism_lab.calendar_gap_recovery.datetime') as clock:
   clock.now.return_value=datetime(2026,12,28,tzinfo=timezone.utc)
   with self.assertRaises(ValueError):recover_days(self.root,day='2026-12-28',lookback_days=14)
  self.assertEqual(self.state.read_bytes(),before);self.assertEqual(list(self.daily.iterdir()),[self.old])
 def test_real_process_exit_after_checkpoint_before_report(self):
  self.migrate()
  code="import os,sys;import organism_lab.reserve_v3 as v;from organism_lab.calendar_cycle import run_day;v._atomic_create_report=lambda *a:os._exit(73);run_day(sys.argv[1],day='2026-12-13')"
  p=subprocess.run([sys.executable,'-c',code,str(self.root)],capture_output=True,timeout=20);self.assertEqual(p.returncode,73,p.stderr)
  before=self.state.read_bytes();self.assertEqual(inspect_checkpoint(self.state)['ticks'],296);self.assertFalse((self.daily/'2026-12-13.json').exists())
  p=subprocess.run([sys.executable,'-m','organism_lab.calendar_cycle','--state-dir',str(self.root),'--day','2026-12-13'],check=True,capture_output=True,timeout=20);self.assertEqual(json.loads(p.stdout)['tick'],296);self.assertEqual(self.state.read_bytes(),before)
  names={p.relative_to(self.root):p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
  q=subprocess.run([sys.executable,'-m','organism_lab.calendar_health','--state-dir',str(self.root),'--day','2026-12-13'],check=True,capture_output=True,timeout=20);self.assertEqual(json.loads(q.stdout)['status'],'verified');self.assertEqual(names,{p.relative_to(self.root):p.read_bytes() for p in self.root.rglob('*') if p.is_file()})
if __name__=='__main__':unittest.main()
