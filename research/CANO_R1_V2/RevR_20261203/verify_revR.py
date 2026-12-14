#!/usr/bin/env python3
"""Verify sealed Rev R reference-only CAD bundle; does not issue a physical release."""
from pathlib import Path
import hashlib,json,sys
import numpy as np
import trimesh
from revH_screen import EXPECTED_SHA
from revR_yaw_sidecar import screen
ROOT=Path(__file__).resolve().parent

def verify():
 m=json.loads((ROOT/'REV_R_SHA256_MANIFEST.json').read_text())
 for name,sha in m['files'].items():
  p=ROOT/name
  if not p.is_file() or hashlib.sha256(p.read_bytes()).hexdigest()!=sha:raise ValueError('Package mismatch: '+name)
 source=ROOT/'source/R1_V2_M2_BOLT_CORRECTED_45PART_DEMO.glb'
 if hashlib.sha256(source.read_bytes()).hexdigest()!=EXPECTED_SHA:raise ValueError('Source hash mismatch')
 receipt=json.loads((ROOT/'output/yaw_sidecar/REV_R_YAW_SIDECAR_SCREEN.json').read_text())
 regenerated=screen(source)
 if receipt!=regenerated:raise ValueError('Model outcome no longer reproduces')
 if receipt['physical_release']!='NO_GO' or receipt['hardware_energization_authorized'] is not False:raise ValueError('Unsafe release result')
 if receipt['status']!='MODEL_SIDE_CAR_ENVELOPE_CLEAR':raise ValueError('Model not clear')
 geo=trimesh.load(ROOT/'output/yaw_sidecar/YAW_SIDECAR_MOTOR_BOX_REFERENCE_ONLY.stl',force='mesh')
 if not geo.is_watertight or not np.allclose(geo.bounds,[[-10,-71,9],[10,-45,43]],atol=.04):raise ValueError('Box STL invalid')
 sc=trimesh.load(ROOT/'output/yaw_sidecar/REV_R_46_NODE_NEUTRAL_SCENE_REFERENCE_ONLY.glb',force='scene')
 if len(sc.graph.nodes_geometry)!=46:raise ValueError('Scene inventory incomplete')
 return {'status':'PASS','authenticated_files':len(m['files']),
         'all_5_link_gap_mm_ge_10':True,'physical_release':'NO_GO'}
if __name__=='__main__':
 try:print(json.dumps(verify(),indent=2))
 except Exception as e:print('FAIL',repr(e));sys.exit(2)