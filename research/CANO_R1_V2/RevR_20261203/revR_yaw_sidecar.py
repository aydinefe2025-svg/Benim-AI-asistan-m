#!/usr/bin/env python3
"""Rev R yaw servo sidecar *occupancy-only* CAD design candidate.

Validates SHA-pinned Rev C GLB, all-angle AABB clearance for five modeled links,
and floor clearance for a base-fixed motor envelope. No motor shaft, coupler,
mounting pattern, cable, brake, control output, or fabrication authorization.
"""
from __future__ import annotations
import argparse,hashlib,json,math
from pathlib import Path
import numpy as np
import cadquery as cq
import trimesh
from revN_collision_gate import load_inventory,interval_pair_gate
from revM_ground_gate import check_limits,PROPOSED_LIMITS_DEG
from revH_screen import EXPECTED_SHA
from revL_4dof import PIVOTS_MM

OUTER_BOX_MM=(20.0,26.0,34.0)  # unverified orientation of OEM 20x34x26 outer dimensions
CANDIDATE_CENTER_MM=(0.0,-58.0,26.0)
MIN_AABB_GAP_MM=10.0
MIN_FLOOR_CLEARANCE_MM=8.0
UNSUPPORTED=['motor shaft datum and horn','real OEM motor STEP','mount hole/thread and support load path',
  'belt/gear or direct drive kinematics','bearing and torque capacity','cable routing/strain relief',
  'brake and independent fall arrest','dual-channel hardware emergency stop',
  'real tolerances, materials, fatigue, thermal test and actual motor']

def _finite3(x,name):
    v=np.asarray(x,dtype=float)
    if v.shape!=(3,) or not np.isfinite(v).all():raise ValueError(f'Invalid {name}')
    return v

def exact_aabb_gap(box_a,box_b):
    a,b=box_a;c,d=box_b
    return np.maximum(c-b,a-d)

def floor_gate(center,dims):
    return float(center[2]-dims[2]/2)

def screen(source,center=CANDIDATE_CENTER_MM,dims=OUTER_BOX_MM,clearance_mm=MIN_AABB_GAP_MM):
    source=Path(source);c=_finite3(center,'motor center');d=_finite3(dims,'motor dims')
    if np.min(d)<=0 or not math.isfinite(clearance_mm) or clearance_mm<=0:raise ValueError('Invalid clearance or dims')
    if tuple(np.round(d,6))!=OUTER_BOX_MM:raise ValueError('Non-standard servo reference envelope orientation')
    if not source.is_file() or hashlib.sha256(source.read_bytes()).hexdigest()!=EXPECTED_SHA:
        raise ValueError('Original CAD missing or source hash mismatch')
    inv=load_inventory(source)
    b=(c-d/2,c+d/2)
    original_base=inv['rest_aabb']['base']
    base_gaps=exact_aabb_gap(b,original_base)
    base_sep=float(np.max(base_gaps))
    floor=floor_gate(c,d)
    # Replace only the 'base' screening AABB. This does not modify original source CAD.
    inv['rest_aabb']['base']=b
    limits={k:list(v) for k,v in PROPOSED_LIMITS_DEG.items()}
    full={}
    for link in ['yaw','forearm','wrist']:
        gate=interval_pair_gate(inv,('base',link),limits,
             max_depth=20,max_boxes=100000,min_gap_mm=clearance_mm)
        full[link]={'method':'WHOLE_DOMAIN_INTERVAL_AABB','pass':bool(gate['whole_angle_domain_certified_separated']),
           'minimum_proven_interval_axis_gap_mm':gate['certified_min_axis_gap_mm'],
           'intervals_checked':gate['boxes_visited'],'unresolved':gate['unresolved_subdomains']}
    # Plain interval AABB for upper is far too broad; use independent Rev M
    # whole-domain (rigid, provisional) trig-height lower bound for 3 pitch joints.
    ground=check_limits(source,limits,require_clearance_mm=0.0)
    upper_lb=ground['per_link_whole_domain_lower_z_mm']['upper']
    upper_sep=float(upper_lb-b[1][2])
    full['upper']={'method':'REV_M_ANALYTIC_Z_LOWER_BOUND','pass':upper_sep>clearance_mm,
                   'minimum_proven_interval_axis_gap_mm':upper_sep,'unresolved':0 if upper_sep>clearance_mm else 1}
    fixed_ok=base_sep>clearance_mm
    floor_ok=floor>=MIN_FLOOR_CLEARANCE_MM
    all_ok=bool(fixed_ok and floor_ok and all(x['pass'] for x in full.values()))
    yaw_pivot=PIVOTS_MM[0]
    report={'revision':'Rev R','source_sha256':EXPECTED_SHA,
       'status':'MODEL_SIDE_CAR_ENVELOPE_CLEAR' if all_ok else 'MODEL_SIDE_CAR_UNKNOWN',
       'candidate_center_xyz_mm':c.tolist(), 'reference_motor_box_xyz_mm':d.tolist(),
       'motor_box_dimensions_are_not_oem_step':True,
       'requested_reference_gap_mm':clearance_mm,
       'ground_gap_mm':floor,'ground_rule_min_mm':MIN_FLOOR_CLEARANCE_MM,'ground_rule_pass':floor_ok,
       'base_static_axis_gap_mm':base_sep,'base_rule_pass':fixed_ok,
       'moving_links_all_angle_clearance':full,
       'nominal_yaw_motor_center_to_joint_axis_mm':float(np.linalg.norm(c-yaw_pivot)),
       'motor_drive_transfer_defined':False,'prototype_mount_strength_verified':False,
       'actual_motor_mount_can_be_assembled':False,
       'physical_release':'NO_GO','hardware_energization_authorized':False,
       'actuator_commands_generated':False,
       'OEM_CAD_NOT_DOWNLOADED':True,
       'missing_physical_items':UNSUPPORTED,
       'limitations':['Model-only and unmeasured motor orientation','AABB envelope, not OEM mounting CAD',
          'Rigid provisional kinematics/axes and 35 model solid candidates','10 excluded CAD items not included',
          'Swept motor cable, drivetrain, link flexibility and impacts not represented',
          'No finite-precision formal certificate or physical experiment']}
    return report

def write_artifacts(source,output,center=CANDIDATE_CENTER_MM,reference_only=True):
    if not reference_only:raise ValueError('Fabrication permission must never be inferred')
    output=Path(output);output.mkdir(parents=True,exist_ok=True)
    r=screen(source,center)
    (output/'REV_R_YAW_SIDECAR_SCREEN.json').write_text(json.dumps(r,indent=2,sort_keys=True,ensure_ascii=False)+'\n',encoding='utf-8')
    c=np.asarray(center,float);dims=np.asarray(OUTER_BOX_MM,float)
    candidate=cq.Workplane('XY').box(*OUTER_BOX_MM,centered=True).translate(tuple(c))
    cq.exporters.export(candidate,str(output/'YAW_SIDECAR_MOTOR_BOX_REFERENCE_ONLY.step'))
    cq.exporters.export(candidate,str(output/'YAW_SIDECAR_MOTOR_BOX_REFERENCE_ONLY.stl'),tolerance=.02,angularTolerance=.2)
    source=Path(source)
    scene=trimesh.load(str(source),force='scene',process=False)
    box=trimesh.creation.box(extents=dims);box.apply_translation(c)
    scene.add_geometry(box,node_name='YAW_SIDECAR_MOTOR_BOX_REFERENCE_ONLY',geom_name='YAW_SIDECAR_MOTOR_BOX_REFERENCE_ONLY')
    (output/'REV_R_46_NODE_NEUTRAL_SCENE_REFERENCE_ONLY.glb').write_bytes(scene.export(file_type='glb'))
    return r

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('source');p.add_argument('--out',default='output/revR')
    a=p.parse_args();r=write_artifacts(a.source,a.out)
    print(json.dumps({'status':r['status'],'floor_mm':r['ground_gap_mm'],'base_mm':r['base_static_axis_gap_mm'],
      'all_motion':{k:v['pass'] for k,v in r['moving_links_all_angle_clearance'].items()},
      'physical_release':r['physical_release']},indent=2))
    raise SystemExit(0 if r['status']=='MODEL_SIDE_CAR_ENVELOPE_CLEAR' else 2)