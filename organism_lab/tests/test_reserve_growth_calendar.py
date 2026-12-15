import hashlib,json,subprocess,sys,tempfile,unittest
from datetime import datetime,timezone
from pathlib import Path
from unittest.mock import patch
from organism_lab import reserve_v3 as v
from organism_lab.calendar_cycle import run_day
from organism_lab.calendar_health import inspect_day
from organism_lab.calendar_gap_recovery import recover_days
from organism_lab.versioned_calendar import _hash,_report_v2,inspect_checkpoint
from organism_lab.genome_checkpoint import _serialize

FIXTURE=Path(__file__).parent/'fixtures'/'reserve_v3'/'anchor_304.json'
PLAN={'offered':([24]*34+[0]*6)*3,'capacity':120,'ticks_per_day':8,'population_cap':18,'reserve_target':108}
class GrowthCalendar(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
  self.root=Path(self.tmp.name); self.state=self.root/'genome-state.json'; self.anchor=json.loads(FIXTURE.read_bytes());self.state.write_bytes(FIXTURE.read_bytes()); self.daily=self.root/'daily'; self.daily.mkdir(); self.history=self.daily/'2026-12-14.json';self.history.write_bytes(_serialize(_report_v2(self.anchor['anchor'],day='2026-12-14')));self.history_bytes=self.history.read_bytes()
 def migrate(self):return v.migrate_reserve(self.root,expected_v2_sha=self.anchor['sha256'],expected_plan_sha=_hash(PLAN))
 def snapshot(self):return {str(p.relative_to(self.root)):p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
 def test_explicit_growth_pin(self):
  try:d=self.migrate()
  except ValueError as exc:self.fail('Growth plan rejected: '+str(exc))
  self.assertEqual(d['plan_sha256'],_hash(PLAN));self.assertEqual(d['state'],self.anchor['state']);self.assertEqual(self.history.read_bytes(),self.history_bytes)
 def test_calendar_restart_and_replay(self):
  self.migrate()
  run_day(self.root,day='2026-12-15')
  code="import os,sys;import organism_lab.reserve_v3 as v;from organism_lab.calendar_cycle import run_day;v._atomic_create_report=lambda *a:os._exit(73);run_day(sys.argv[1],day='2026-12-16')"
  p=subprocess.run([sys.executable,'-c',code,str(self.root)],capture_output=True,timeout=30);self.assertEqual(p.returncode,73,p.stderr)
  before=self.state.read_bytes();self.assertEqual(inspect_checkpoint(self.state)['ticks'],320);self.assertFalse((self.daily/'2026-12-16.json').exists())
  p=subprocess.run([sys.executable,'-m','organism_lab.calendar_cycle','--state-dir',str(self.root),'--day','2026-12-16'],check=True,capture_output=True,timeout=30);self.assertEqual(json.loads(p.stdout)['tick'],320);self.assertEqual(self.state.read_bytes(),before)
  with patch('organism_lab.calendar_gap_recovery.datetime') as clock:
   clock.now.return_value=datetime(2026,12,29,tzinfo=timezone.utc);result=recover_days(self.root,day='2026-12-29',lookback_days=14)
  self.assertEqual(len(result['created_days']),13)
  d=inspect_checkpoint(self.state);m=d['state']['metrics'];self.assertEqual((m['population'],m['births'],m['deaths']),(18,271,254));self.assertEqual(d['ledger']['births_delta'],6);self.assertEqual(d['ledger']['deaths_delta'],0);self.assertEqual(d['ledger']['used'],2148);self.assertEqual(d['ledger']['reserve'],12);self.assertEqual(d['ledger']['discarded'],288)
  self.assertEqual(self.history.read_bytes(),self.history_bytes);before=self.snapshot();q=subprocess.run([sys.executable,'-m','organism_lab.calendar_health','--state-dir',str(self.root),'--day','2026-12-29'],check=True,capture_output=True,timeout=30);self.assertEqual(json.loads(q.stdout)['status'],'verified');self.assertEqual(before,self.snapshot());run_day(self.root,day='2026-12-29');self.assertEqual(before,self.snapshot())
  self.assertEqual(json.loads((self.daily/'2026-12-29.json').read_bytes())['division_disabled_control']['births'],0)
 def test_plan_switch_and_expiry_no_write(self):
  self.migrate();before=self.snapshot()
  with self.assertRaises(ValueError):v.migrate_reserve(self.root,expected_v2_sha=self.anchor['sha256'],expected_plan_sha=_hash(v.PLAN))
  with self.assertRaises(ValueError):run_day(self.root,day='2026-12-30')
  self.assertEqual(before,self.snapshot())
 def test_tampered_later_report_no_partial_writes(self):
  self.migrate();(self.daily/'2026-12-17.json').write_text('{}');before=self.snapshot()
  with patch('organism_lab.calendar_gap_recovery.datetime') as clock:
   clock.now.return_value=datetime(2026,12,17,tzinfo=timezone.utc)
   with self.assertRaises(ValueError):recover_days(self.root,day='2026-12-17',lookback_days=2)
  self.assertEqual(before,self.snapshot())
 def test_tampered_plan_rehashed_rejected(self):
  d=self.migrate();d['plan_sha256']=_hash(v.PLAN);d['sha256']=_hash({k:x for k,x in d.items() if k!='sha256'});self.state.write_bytes(_serialize(d))
  with self.assertRaises(ValueError):inspect_checkpoint(self.state)
