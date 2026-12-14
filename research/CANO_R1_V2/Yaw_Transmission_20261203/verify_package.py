#!/usr/bin/env python3
"""Strict packaged-artifact integrity and no-hardware-GO verifier."""
from pathlib import Path
import hashlib,json
import cadquery as cq
import trimesh

ROOT=Path(__file__).resolve().parent

def verify():
    manifest=json.loads((ROOT/'SHA256_MANIFEST.json').read_text('utf8'))
    expected=manifest['sha256']
    if len(expected)<15:raise RuntimeError('Insufficient manifest')
    for f,sha in expected.items():
        p=(ROOT/f).resolve()
        if not p.is_relative_to(ROOT) or not p.is_file():raise RuntimeError('Missing or unsafe path: '+f)
        if hashlib.sha256(p.read_bytes()).hexdigest()!=sha:raise RuntimeError('SHA mismatch: '+f)
    scene=trimesh.load(ROOT/'output/CANO_YAW_GT2_REFERENCE_48_NODE_ASSEMBLY.glb',force='scene',process=False)
    if len(scene.geometry)!=48:raise RuntimeError('Scene must have original 45 plus 3 reference pieces')
    for file in (ROOT/'output').glob('*.step'):
        part=cq.importers.importStep(str(file))
        if len(part.solids().vals())!=1 or part.val().Volume()<=0:raise RuntimeError('Bad solid '+file.name)
    r=json.loads((ROOT/'output/ENGINEERING_RELEASE_GATE.json').read_text('utf8'))
    o=json.loads((ROOT/'output/ORIENTATION_CROSSCHECK.json').read_text('utf8'))
    if r['physical_release']!='NO_GO' or r['power_up_permission'] or r['manufacturing_ready']:
        raise RuntimeError('Physical guard was bypassed')
    if not (o['cases'][0]['min_static_base_axis_gap_mm']<10<o['cases'][1]['min_static_base_axis_gap_mm']):
        raise RuntimeError('Belt-length sensitivity evidence missing')
    if o['cases'][1]['all_orientations_certified']:
        raise RuntimeError('Cannot approve unknown wrist envelopes')
    return {'status':'PASS','sha_files':len(expected),'geometry_nodes':len(scene.geometry),'physical_release':'NO_GO'}

if __name__=='__main__':print(json.dumps(verify(),indent=2))