#!/usr/bin/env python3
from pathlib import Path
import hashlib, json
from revU_pulley_audit import ROOT,SRC,SOURCE_SHA,audit

def verify():
    m=json.loads((ROOT/'SHA256_MANIFEST.json').read_text())
    assert len(m['files'])>=15
    for p,digest in m['files'].items():
        v=ROOT/p
        if not v.is_file() or hashlib.sha256(v.read_bytes()).hexdigest()!=digest:raise AssertionError('SHA mismatch '+p)
    if hashlib.sha256(SRC.read_bytes()).hexdigest()!=SOURCE_SHA:raise AssertionError('Wrong source')
    r,_=audit();orig=json.loads((ROOT/'output/REV_U_PULLEY_INTERFERENCE_AUDIT.json').read_text())
    if r!=orig or orig['physical_release']!='NO_GO' or orig['power_up_permission']:raise AssertionError('Unsafe/changed report')
    gate=json.loads((ROOT/'CURRENT_ENGINEERING_GATE.json').read_text())
    if gate['physical_release']!='NO_GO' or gate['motor_power_authorized'] or gate['manufacturing_authorized'] or not gate['retracted_reference']['invalid_as_belt_contact_assembly']:
        raise AssertionError('Outdated unsafe release gate')
    print(json.dumps({'status':'PASS','sha_files':len(m['files']),'baseline_intersections_reproduced':True,'physical_release':'NO_GO'},indent=2))
if __name__=='__main__': verify()