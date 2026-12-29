#!/usr/bin/env python3
"""Rev S: independent OEM-orientation and mounting-uncertainty gate for Rev R.

Applies six axis-aligned permutations of official 20x34x26 outer dimensions,
then conservatively expands every AABB face by an assumed position uncertainty.
This is a CAD screening tool, not an OEM motor STEP or a fabrication release.
"""
from __future__ import annotations
import argparse, hashlib, itertools, json, math
from pathlib import Path
import numpy as np
from revH_screen import EXPECTED_SHA
from revN_collision_gate import load_inventory, interval_pair_gate
from revM_ground_gate import check_limits, PROPOSED_LIMITS_DEG
from revL_4dof import PIVOTS_MM
from revR_yaw_sidecar import (CANDIDATE_CENTER_MM, OUTER_BOX_MM, exact_aabb_gap,
    screen as original_revR_screen)

OEM_DIMENSIONS_MM=(20.0,34.0,26.0)
MODEL_GAP_REQUIREMENT_MM=10.0
GROUND_MIN_MM=8.0


def finite_vec3(x,label,positive=False):
    y=np.asarray(x,dtype=float)
    if y.shape!=(3,) or not np.all(np.isfinite(y)) or (positive and np.min(y)<=0):
        raise ValueError(f'invalid {label}')
    return y


def evaluate(source,center_mm=CANDIDATE_CENTER_MM,uncertainty_mm=0.0,
             gap_mm=MODEL_GAP_REQUIREMENT_MM,ground_min_mm=GROUND_MIN_MM,
             dimensions_mm=OEM_DIMENSIONS_MM):
    p=Path(source)
    if not p.is_file() or hashlib.sha256(p.read_bytes()).hexdigest()!=EXPECTED_SHA:
        raise ValueError('Source CAD not authenticated: refuse analysis')
    center=finite_vec3(center_mm,'center')
    dims=finite_vec3(dimensions_mm,'reference OEM outer dimensions',positive=True)
    if tuple(sorted(np.round(dims,6)))!=tuple(sorted(OEM_DIMENSIONS_MM)):
        raise ValueError('dimensions are not approved OEM nominal envelope')
    for value,name,allow_zero in [(uncertainty_mm,'uncertainty',True),
                                 (gap_mm,'gap',False),(ground_min_mm,'floor',True)]:
        if isinstance(value,bool) or not isinstance(value,(float,int)) or not math.isfinite(value) or (value < 0 if allow_zero else value <= 0):
            raise ValueError(f'invalid {name}')
    if uncertainty_mm>10:raise ValueError('Beyond defined uncertainty study range')
    inv_orig=load_inventory(p)
    limits={key:list(value) for key,value in PROPOSED_LIMITS_DEG.items()}
    floor_report=check_limits(p,limits,require_clearance_mm=0)
    upper_lower_z=float(floor_report['per_link_whole_domain_lower_z_mm']['upper'])
    evaluated=[]
    for raw in sorted(set(itertools.permutations(dims.tolist(),3))):
        effective=np.asarray(raw)+2.0*uncertainty_mm
        low=center-effective/2
        high=center+effective/2
        b=(low,high)
        base_sep=float(np.max(exact_aabb_gap(b,inv_orig['rest_aabb']['base'])))
        floor_sep=float(low[2])
        upper_sep=float(upper_lower_z-high[2])
        inv=load_inventory(p)
        inv['rest_aabb']['base']=b
        groups={}
        for link in ('yaw','forearm','wrist'):
            gate=interval_pair_gate(inv,('base',link),limits,
              max_depth=20,max_boxes=100000,min_gap_mm=gap_mm)
            yes=bool(gate['whole_angle_domain_certified_separated'])
            groups[link]={
                'status':'MODEL_CERTIFIED' if yes else 'UNKNOWN_NOT_CERTIFIED',
                'certified_axis_gap_mm':float(gate['certified_min_axis_gap_mm']) if yes else None,
                'interval_boxes_checked':int(gate['boxes_visited'])}
        groups['upper']={'status':'MODEL_CERTIFIED' if upper_sep>gap_mm else 'UNKNOWN_NOT_CERTIFIED',
            'certified_axis_gap_mm':upper_sep if upper_sep>gap_mm else None}
        candidate_pass=bool(base_sep>gap_mm and floor_sep>=ground_min_mm
             and all(v['status']=='MODEL_CERTIFIED' for v in groups.values()))
        evaluated.append({'orientation_box_xyz_mm':list(map(float,raw)),
          'expanded_box_xyz_mm':effective.tolist(),
          'base_model_gap_mm':base_sep,'ground_model_gap_mm':floor_sep,
          'upper_model_gap_mm':upper_sep,
          'group_gates':groups,
          'all_required_model_gates_pass':candidate_pass})
    robust=all(x['all_required_model_gates_pass'] for x in evaluated)
    return {
        'revision':'Rev S','original_revC_glb_sha256':EXPECTED_SHA,
        'motor_dimensions_source':'ROBOTIS XL330 / XC330 published nominal 20x34x26 mm outer dimensions',
        'axis_aligned_orientation_cases':len(evaluated),
        'arbitrary_rotation_not_checked':True,
        'candidate_motor_center_mm':center.tolist(),
        'motor_modeling_reference':'rectangular bounding-volume approximation only; no motor output shaft or OEM STEP',
        'uncertainty_on_each_axis_mm':uncertainty_mm,
        'uncertainty_interpretation':'Conservative possible +/- center translation along every axis; nominal box dilated 2*uncertainty on each axis',
        'reference_required_model_clearance_mm':gap_mm,
        'reference_min_floor_mm':ground_min_mm,
        'all_six_axis_aligned_cases_model_certified':robust,
        'Rev_R_original_single_orientation_may_not_imply_robust_design':True,
        'orientation_cases':evaluated,
        'current_candidate_design_gate':'MODEL_ORIENTATION_ROBUST' if robust else 'REJECT_AS_ORIENTATION_UNCERTAIN',
        'transfer_mechanism_modeled':False,
        'power_transmission_bearing_shaft_or_mount_ready':False,
        'OEM_step_downloaded':False,
        'manufacturer_horn_and_mounting_holes_verified':False,
        'full_cable_and_belt_swept_collision_checked':False,
        'physical_release':'NO_GO','hardware_energization_authorized':False,
        'missing_requirements':['OEM STEP+shaft coordinate frame','actual motor fasteners and bracket',
         'loaded belt/gear torque transfer','independent yaw bearing support','brake/fall arrest',
         'two-channel hardware emergency stop','measured motor and printed physical tolerances',
         'thermal/torque capacity and fatigue tests']}


def write(source,dest,center=CANDIDATE_CENTER_MM):
    dest=Path(dest);dest.mkdir(parents=True,exist_ok=True)
    nominal=evaluate(source,center_mm=center)
    tolerance_1mm=evaluate(source,center_mm=center,uncertainty_mm=1.0)
    tolerance_2mm=evaluate(source,center_mm=center,uncertainty_mm=2.0)
    # Baseline confirms Rev R single orientation is reproduced separately.
    baseline=original_revR_screen(source,center=center)
    final={'original_single_orientation_revR':{
      'assumed_box_xyz_mm':list(OUTER_BOX_MM),'status':baseline['status'],
      'reference_wrist_gap_mm':baseline['moving_links_all_angle_clearance']['wrist']['minimum_proven_interval_axis_gap_mm'],
      'physical_release':baseline['physical_release']},
      'nominal_6_orientations':nominal,'one_mm_uncertainty_6_orientations':tolerance_1mm,
      'two_mm_uncertainty_6_orientations':tolerance_2mm,
      'assurance_summary':'Rev R is a single-assumed-orientation box only. It cannot be promoted to OEM/installation safe without verifying real orientation and hardware.',
      'manufacturing':False,'physical_release':'NO_GO'}
    out=dest/'REV_S_ORIENTATION_AND_TOLERANCE_AUDIT.json'
    out.write_text(json.dumps(final,sort_keys=True,indent=2,ensure_ascii=False)+'\n',encoding='utf8')
    return final

if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('glb');ap.add_argument('--out',default='out/revS');a=ap.parse_args()
    result=write(a.glb,a.out)
    print(json.dumps({k:result[k]['current_candidate_design_gate'] for k in
      ('nominal_6_orientations','one_mm_uncertainty_6_orientations','two_mm_uncertainty_6_orientations')},indent=2))
    # An unverified real design must not become an erroneous process success.
    raise SystemExit(0 if result['physical_release']=='NO_GO' else 3)