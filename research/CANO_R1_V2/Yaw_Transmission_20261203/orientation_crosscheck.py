#!/usr/bin/env python3
"""Independent Rev S crosscheck of the *motor box*, not the newly drawn drivetrain."""
import json, math
from pathlib import Path
from revS_orientation_gate import evaluate
from yaw_belt_reference import solve_center_distance


def crosscheck(source):
    checks=[]
    for belt_teeth,motor_z in ((100,26.0),(104,28.0)):
        d=solve_center_distance(belt_teeth=belt_teeth)
        r=evaluate(source,center_mm=[0,-d,motor_z],uncertainty_mm=2.0,
                   gap_mm=10.0,ground_min_mm=8.0)
        orient=r['orientation_cases']
        failures={k:sum(1 for c in orient if c['group_gates'][k]['status']!='MODEL_CERTIFIED')
                  for k in ('yaw','upper','forearm','wrist')}
        checks.append({'belt_teeth':belt_teeth,'motor_center_xyz_mm':[0,-d,motor_z],
                       'min_static_base_axis_gap_mm':min(c['base_model_gap_mm'] for c in orient),
                       'min_ground_z_gap_mm':min(c['ground_model_gap_mm'] for c in orient),
                       'all_orientations_certified':r['all_six_axis_aligned_cases_model_certified'],
                       'passed_orientations':sum(c['all_required_model_gates_pass'] for c in orient),
                       'unresolved_link_gates_by_case':failures})
    assert checks[0]['min_static_base_axis_gap_mm']<10
    assert checks[1]['min_static_base_axis_gap_mm']>10
    assert not checks[1]['all_orientations_certified']
    return {
      'crosscheck_revision':'Yaw Belt 100T / 104T',
      'method':'Rev S six axis-aligned OEM outer dimension permutations, +/-2mm reference uncertainty and Rev M/N assumed model kinematics',
      'cases':checks,
      'design_result':'104T CANDIDATE: static base gap model improved; WRIST remaining UNKNOWN in all six orientations',
      'moving_wrist_whole_angle_clearance_certified':False,
      'whole_drivetrain_cable_belt_swept_clearance_certified':False,
      'physical_release':'NO_GO',
      'further_constraints':['OEM mounting axis and shaft datum',"GT2 tooth geometry & belt manufacturer approved tension",
        'yaw ring positive torque connection and independent bearing support',
        'real drive fasteners, belt 3D collision sweep, source link frame survey',
        'absolute yaw homing after power cycle / independent end stops',
        'dual-channel hardware emergency stop and physical proof tests']}

if __name__=='__main__':
    source=Path(__file__).parent/'source/R1_V2_M2_BOLT_CORRECTED_45PART_DEMO.glb'
    result=crosscheck(source)
    path=Path(__file__).parent/'output/ORIENTATION_CROSSCHECK.json'
    path.write_text(json.dumps(result,indent=2,sort_keys=True,ensure_ascii=False)+'\n',encoding='utf8')
    print(json.dumps({c['belt_teeth']:{'base_gap_mm':c['min_static_base_axis_gap_mm'],'wrist_unresolved_count':c['unresolved_link_gates_by_case']['wrist']} for c in result['cases']},indent=2))