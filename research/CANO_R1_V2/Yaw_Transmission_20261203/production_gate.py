#!/usr/bin/env python3
"""Fail-closed engineering gate; intentionally cannot energize or command actuators."""
import json,math
from pathlib import Path
from yaw_belt_reference import model
from orientation_crosscheck import crosscheck

# Readiness categories are explicit and no measured hardware means hard NO_GO.
NEEDED_PHYSICAL_EVIDENCE={
    'OEM_motor_STEP_and_output_axis':False,
    'motor_horn_coupling_and_bearing_loadpath':False,
    'yaw_positive_drive_attachment':False,
    'toothed_pulleys_and_belt_tension_measured':False,
    'whole_angle_motor_belt_cable_clearance':False,
    'measured_real_joint_axes_and_tolerances':False,
    'real_motor_continuous_torque_and_thermal':False,
    'independent_absolute_yaw_position_reference':False,
    'hard_stop_mechanical_test':False,
    'independent_pitch_drop_guard':False,
    'dual_channel_hardware_ESTOP_test':False,
    'electrical_short_overcurrent_fault_test':False,
    'physical_load_endurance_fatigue_test':False,
}

def preliminary_belt_torque(joint_torque_nm, efficiency_assumption=0.85):
    if isinstance(joint_torque_nm,bool) or isinstance(efficiency_assumption,bool):raise ValueError('Invalid input')
    torque=float(joint_torque_nm);eta=float(efficiency_assumption)
    if not math.isfinite(torque) or torque<0 or not math.isfinite(eta) or not 0<eta<=1:
        raise ValueError('Invalid torque/efficiency')
    pitch_radius=60/math.pi/1000 # 60 tooth, 2mm pitch: r=60/pi millimeters
    return {'example_joint_torque_nm':torque,'assumed_efficiency':eta,
            'ideal_belt_tension_difference_N':torque/pitch_radius,
            'motor_torque_reference_nm':torque/(3*eta),
            'only_load_example_not_capacity_or_design_load':True}

def evaluate(source):
    geometry=model(source)
    orient=crosscheck(source)
    physical=dict(NEEDED_PHYSICAL_EVIDENCE)
    if any(physical.values()):
        raise ValueError('Unmeasured physical evidence cannot be auto-filled')
    return {
       'source_sha256':geometry['source_sha256'],
       'geometry_scenario':{'belt_teeth':geometry['belt_teeth'],'ratio':geometry['motor_turns_per_yaw_turn'],
           'motor_center':geometry['motor_center_xyz_mm'],'center_distance':geometry['center_distance_mm']},
       'compared_orientation_screen':orient,
       'illustrative_load_only':preliminary_belt_torque(0.1),
       'real_hardware_evidence':physical,
       'required_firmware_interlocks':['extended position control mode if 3:1 and yaw range ±120deg',
           'independent absolute yaw output sensor / safe homing after power cycle',
           'mechanical stops, redundant limit monitoring and fault-latched drive disable',
           'physical dual-channel E-stop outside software motion controller'],
       'power_up_permission':False,
       'firmware_motion_command_permission':False,
       'manufacturing_ready':False,
       'physical_release':'NO_GO',
       'not_a_live_motor_controller':True}

def write(source,output):
    out=evaluate(source)
    path=Path(output);path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(out,sort_keys=True,indent=2,ensure_ascii=False)+'\n',encoding='utf8')
    return out

if __name__=='__main__':
    src=Path(__file__).parent/'source/R1_V2_M2_BOLT_CORRECTED_45PART_DEMO.glb'
    o=write(src,Path(__file__).parent/'output/ENGINEERING_RELEASE_GATE.json')
    print('power permission',o['power_up_permission'],'mechanical',o['physical_release'])