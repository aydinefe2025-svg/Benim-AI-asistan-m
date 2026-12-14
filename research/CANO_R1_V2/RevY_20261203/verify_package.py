#!/usr/bin/env python3
"""Fail closed on corrupt, missing, extra, or physically authorized files."""
import hashlib,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent

def verify():
    m=json.loads((ROOT/'SHA256_MANIFEST.json').read_text())
    expected=m['files']
    if not expected or m.get('schema')!='CANO Rev Y SHA-256 sealed evidence':raise ValueError('Bad manifest schema')
    current={str(p.relative_to(ROOT)) for p in ROOT.rglob('*') if p.is_file() and not any(s in p.parts for s in ('__pycache__','.pytest_cache')) and p.name!='SHA256_MANIFEST.json'}
    if current!=set(expected):raise ValueError(f'File set differs. Missing={set(expected)-current}, extra={current-set(expected)}')
    for path,meta in expected.items():
        p=ROOT/path
        if p.stat().st_size!=meta['bytes'] or hashlib.sha256(p.read_bytes()).hexdigest()!=meta['sha256']:
            raise ValueError('SHA/size mismatch '+path)
    x=json.loads((ROOT/'output/REV_Y_DUAL625_LOAD_GATE.json').read_text())
    for key in ('mechanical_release','physical_robot_release'):
        if x[key]!='NO_GO':raise ValueError('Invalid physical gate')
    if x['robot_energization_authorized'] or x['manufacture_as_load_bearing_robot_components'] or x['bench_rig_power_allowed']:
        raise ValueError('Unauthorized power or manufacturing')
    if x['cad']['real_GT2_teeth'] or x['cad']['real_motor_coupler'] or x['cad']['real_yaw_positive_torque_hub']:
        raise ValueError('Invalid completion claim')
    if x['original_sources_sha256']['RevX_zip']!='bbd28a1105c3714ae3fdf54902e83781573e52a7190491f2704f81a919aa5384':
        raise ValueError('Upstream evidence source mismatch')
    if len(x['force_cases'])!=16 or x['cad']['mockup_BRep_solids']!=15 or x['cad']['wheel_vs_frame_boolean_comparisons']!=12:
        raise ValueError('Missing calculated cases and CAD comparisons')
    return len(expected)
if __name__=='__main__':
    try:print(f'PASS: {verify()} SHA-256 files, physical NO_GO')
    except Exception as e:print('FAIL:',e,file=sys.stderr);sys.exit(1)