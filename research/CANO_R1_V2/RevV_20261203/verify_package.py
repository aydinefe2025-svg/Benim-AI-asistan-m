#!/usr/bin/env python3
"""Verify exact ZIP evidence bytes, source authenticity, and fail-closed release gate."""
from pathlib import Path
import hashlib,json,zipfile,sys
ROOT=Path(__file__).resolve().parent
SOURCE='d0eb9c255882fe97af54f26f7ee1332b4c80236e55fa7cf685ef0e7d0cbb0b1d'

def check():
    manifest=json.loads((ROOT/'SHA256_MANIFEST.json').read_text())
    for filename,expected in manifest['files'].items():
        p=ROOT/filename
        if not p.is_file() or hashlib.sha256(p.read_bytes()).hexdigest()!=expected:
            raise RuntimeError('SHA-256 failed: '+filename)
    all_files={str(p.relative_to(ROOT)) for p in ROOT.rglob('*') if p.is_file() and str(p.relative_to(ROOT))!='SHA256_MANIFEST.json'}
    extras=all_files-set(manifest['files'])
    if extras:raise RuntimeError('Unmanifested content: '+str(sorted(extras)))
    src=ROOT/'input/source/R1_V2_M2_BOLT_CORRECTED_45PART_DEMO.glb'
    if hashlib.sha256(src.read_bytes()).hexdigest()!=SOURCE:raise RuntimeError('Source hash mismatch')
    physical=json.loads((ROOT/'PHYSICAL_NO_GO.json').read_text())
    assert physical['physical_robot_release']=='NO_GO' and not physical['motor_power_authorized']
    gauge=json.loads((ROOT/'output/REV_V_FIT_GATE.json').read_text())
    bearing=json.loads((ROOT/'bearing_output/BENCH_625_GAUGE_GATE.json').read_text())
    assert gauge['physical_release']=='NO_GO' and bearing['physical_robot_release']=='NO_GO'
    return {'manifest_verified_files':len(manifest['files']),'source_sha':SOURCE,'motor_power_authorized':False,'status':'PASS'}

if __name__=='__main__':
    try:print(json.dumps(check(),indent=2))
    except Exception as ex:print('FAIL:',ex,file=sys.stderr);sys.exit(1)