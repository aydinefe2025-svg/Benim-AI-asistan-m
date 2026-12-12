#!/usr/bin/env python3
"""CANO R1-V2 Rev X: model-only electrical / open GT2 belt-force preflight.

NO powered operation or manufacturing is authorized. ROBOTIS's 'estimated rated'
value is a disclosure, NOT a qualified continuous output test. Stall is momentary.
All load values are screening scenarios, not accepted design loads or margins.
"""
from __future__ import annotations
import csv, hashlib, json, math, zipfile
from pathlib import Path

ROOT=Path(__file__).resolve().parent
SOURCE_ZIP=ROOT/'input/RevW_source_provenance.zip'
REVW_SHA='2674d92dbad8baa5550b1c6b8a05b539e2bfb3bea24d44704f1ff46357b7ed2e'
REV_V_SHA='87376552a92700119da6ff936221902a5bbb83043c9291de655d9fb5a9fe4ae3'
BELT_PITCH_MM=2.0
DRIVE_TEETH=20
DRIVEN_TEETH=60
BELT_TEETH=104
BELT_LENGTH_MM=BELT_PITCH_MM*BELT_TEETH
ESTIMATED_EFFICIENCY=0.85  # illustrative, not measured
ASSUMED_OUTPUT_OVERHANG_MM=10.0  # what-if only: not a measured shaft/bearing datum
ASSUMED_SLACK_TENSIONS_N=(0.0,5.0,10.0,20.0)  # scenarios, NOT actual belt pretension

MOTOR_CATALOG={
 'XL330-M288-T': {
   'voltage_min_v':3.7,'voltage_max_v':6.0,'preferred_voltage_v':5.0,
   'est_torque_nm':0.10,'instant_stall_nm':0.52,
   'source':'https://robotis.us/products/dynamixel-xl330-m288-t',
   'manual':'https://emanual.robotis.com/docs/en/dxl/x/xl330-m288/',
   'note':'Estimated rated=0.10Nm is ROBOTIS 20%-of-stall disclosure, not a validated continuous torque.'},
 'XC330-T288-T': {
   'voltage_min_v':6.5,'voltage_max_v':12.0,'preferred_voltage_v':11.1,
   'est_torque_nm':0.184,'instant_stall_nm':0.92,
   'source':'https://www.robotis.us/dynamixel-xc330-t288-t/',
   'manual':'https://emanual.robotis.com/docs/en/dxl/x/xc330-t288/',
   'note':'Estimated rated=0.184Nm is ROBOTIS 20%-of-stall disclosure, not a validated continuous torque.'}}
class NoRelease(ValueError):pass


def source_sha(path: Path) -> str:
 h=hashlib.sha256()
 with path.open('rb') as f:
  while True:
   b=f.read(1024*1024)
   if not b:break
   h.update(b)
 return h.hexdigest()


def verify_inputs(path:Path=SOURCE_ZIP) -> dict:
 if source_sha(path)!=REVW_SHA:
  raise NoRelease('Original Rev W provenance ZIP SHA mismatch; output blocked')
 with zipfile.ZipFile(path) as archive:
  if archive.testzip() is not None:raise NoRelease('Rev W ZIP CRC invalid')
  data=archive.read('input/RevV_original_provenance.zip')
  if hashlib.sha256(data).hexdigest()!=REV_V_SHA:
   raise NoRelease('Rev V original provenance inside Rev W SHA mismatch')
  gate=json.loads(archive.read('output/BENCH_AND_SOURCE_GATE.json'))
  if gate['physical_robot_release']!='NO_GO' or gate['canonical_official_step_verified']:
   raise NoRelease('Unexpected source gate; robot may not be released')
 return {'RevW_source_sha256':REVW_SHA,'RevV_nested_source_sha256':REV_V_SHA,
         'canonical_official_oem_step_verified':False}


def pitch_radii_mm() -> tuple[float,float]:
 return (DRIVE_TEETH*BELT_PITCH_MM/(2*math.pi),DRIVEN_TEETH*BELT_PITCH_MM/(2*math.pi))


def open_belt_length_mm(center_mm:float) -> float:
 r,R=pitch_radii_mm()
 delta=R-r
 if not math.isfinite(center_mm) or center_mm<=delta:raise NoRelease('Invalid or too-short belt center distance')
 return 2*math.sqrt(center_mm**2-delta**2)+math.pi*(r+R)+2*delta*math.asin(delta/center_mm)


def solve_center_mm(length_mm:float=BELT_LENGTH_MM) -> float:
 if not math.isfinite(length_mm) or length_mm<=0:raise NoRelease('Invalid belt length')
 r,R=pitch_radii_mm();lo=R-r+1e-9;hi=max(lo*2,length_mm)
 if open_belt_length_mm(lo)>=length_mm:raise NoRelease('Belt too short')
 if open_belt_length_mm(hi)<=length_mm:raise NoRelease('Belt too long for search range')
 for _ in range(75):
  mid=(lo+hi)/2
  if open_belt_length_mm(mid)<length_mm:lo=mid
  else:hi=mid
 return (hi+lo)/2


def voltage_window(models:list[str]) -> dict:
 if not models or any(m not in MOTOR_CATALOG for m in models):
  raise NoRelease('Unrecognized motor or missing list')
 lo=max(MOTOR_CATALOG[m]['voltage_min_v'] for m in models)
 hi=min(MOTOR_CATALOG[m]['voltage_max_v'] for m in models)
 return {'motor_models':models,'shared_direct_power_rail_possible':lo<=hi,
         'intersection_low_v':lo,'intersection_high_v':hi,
         'must_isolate_motor_power_rails':lo>hi,
         'ttl_bus_wiring_qualified':False,'energization_authorized':False}


def force_case(model:str,torque_kind:str,slack_tension_n:float,
               efficiency:float=ESTIMATED_EFFICIENCY,overhang_mm:float=ASSUMED_OUTPUT_OVERHANG_MM)->dict:
 if model not in MOTOR_CATALOG:raise NoRelease('Unsupported motor model')
 if torque_kind not in ('estimated_disclosure','instantaneous_stall'):
  raise NoRelease('Torque source must be explicit; a theoretical case is not a continuous rating')
 for a in (slack_tension_n,efficiency,overhang_mm):
  if not math.isfinite(a):raise NoRelease('Nonfinite load screen')
 if slack_tension_n<0 or overhang_mm<0 or efficiency<=0 or efficiency>1:
  raise NoRelease('Invalid assumptions')
 m=MOTOR_CATALOG[model]
 motor_torque=m['est_torque_nm'] if torque_kind=='estimated_disclosure' else m['instant_stall_nm']
 r,R=pitch_radii_mm()
 C=solve_center_mm();alpha=math.asin((R-r)/C)
 delta_force_n=motor_torque/(r/1000)
 tension_tight_n=slack_tension_n+delta_force_n
 sum_tension_n=2*slack_tension_n+delta_force_n
 # Open belt: upper/lower tangent reactions oriented approximately toward the
 # other pulley, separated by 2*alpha. This is a free-body resultant MAGNITUDE.
 radial_n=math.hypot(sum_tension_n*math.cos(alpha),delta_force_n*math.sin(alpha))
 return {'motor':model,'torque_case':torque_kind,'motor_torque_nm':motor_torque,
   'not_a_measured_continuous_limit':True,'small_pitch_radius_mm':r,
   'large_pitch_radius_mm':R,'center_distance_mm':C,'tangent_alpha_deg':math.degrees(alpha),
   'slack_tension_n_assumed':slack_tension_n,'tight_tension_n':tension_tight_n,
   'force_difference_n':delta_force_n,'minimum_radial_n_if_slack_zero':delta_force_n,
   'motor_pulley_radial_n_screen':radial_n,
   'output_yaw_torque_nm_ideal_efficiency_screen':motor_torque*(R/r)*efficiency,
   'assumed_overhang_mm':overhang_mm,
   'motor_pulley_bending_moment_nm_screen':radial_n*overhang_mm/1000,
   'unknown_bearing_radial_load_capacity':True,
   'unknown_belt_tension_allowable':True,
   'unknown_pulley_to_horn_attachment':True,
   'unknown_gear_to_yaw_mechanical_lock':True,
   'qualified_design_load':False,'physical_approval':False}


def build()->dict:
 provenance=verify_inputs()
 C=solve_center_mm();r,R=pitch_radii_mm()
 cases=[force_case(name,kind,slack)
        for name in MOTOR_CATALOG
        for kind in ('estimated_disclosure','instantaneous_stall')
        for slack in ASSUMED_SLACK_TENSIONS_N]
 report={'revision':'Rev X 2026-12-03','intent':'ANALYSIS_ONLY / NO_MANUFACTURING',
  'input_provenance':provenance,
  'belt':{'pitch_mm':BELT_PITCH_MM,'teeth':BELT_TEETH,
          'pitch_length_mm':BELT_LENGTH_MM,'small_pulley_teeth':DRIVE_TEETH,
          'large_pulley_teeth':DRIVEN_TEETH,'center_mm':C,
          'ideal_reduction':R/r,'nominal_fully_verified_gt2_tooth_engagement':False},
  'motor_catalog':MOTOR_CATALOG,
  'mixed_motor_direct_rail':voltage_window(list(MOTOR_CATALOG)),
  'force_cases':cases,
  'critical_findings':[
    'XL330-M288-T and XC330-T288-T published allowable supply ranges do not overlap: shared direct power rail rejected.',
    'XC330 estimated 0.184Nm disclosure already creates at least 28.9N belt tension difference at nominal 20T pitch radius.',
    'XC330 momentary stall 0.92Nm implies 144.5N illustrative tension difference, NOT usable continuous load.',
    'The estimated radial force excludes true preload, shock, dynamic loads, worst-case misalignment, and shaft support load rating.',
    'ROBOTIS online catalogs list radial load limit as NA for both candidate servos.',
    'Do not add belt load to an unsupported servo spline/shaft; provide independent bearing support and test.'
  ],
  'unverified_still_required':['true OEM STEP SHA and origin','motor horn and shaft dimensions',
    'bearing arrangement and radial/axial ratings','bearing actual load path',
    'belt tooth strength and installation tension','servo continuous torque-temperature curve',
    'separate motor power rails or verified single-model BOM','qualified power isolation and dual channel hardware E-stop',
    'loss-of-power brake and pitch fall arrest','physical M2/625 printed fit testing',
    'full robot swept collision including belts and cables','fatigue and mechanical proof'],
  'electrical_design_release':'NO_GO','mechanical_design_release':'NO_GO',
  'robot_energization_authorized':False,
  'permission_to_merge_into_live_control':False}
 out=ROOT/'output';out.mkdir(exist_ok=True)
 (out/'REV_X_BELT_LOAD_POWER_GATE.json').write_text(json.dumps(report,indent=2,sort_keys=True)+'\n',encoding='utf-8')
 with (out/'REV_X_LOAD_CASES.csv').open('w',encoding='utf-8',newline='') as fp:
  writer=csv.writer(fp)
  writer.writerow(['model','kind','assumed_slack_N','motor_torque_Nm','delta_tension_N','radial_load_N','assumed_overhang_mm','bending_moment_Nm','ideal_output_torque_Nm'])
  for c in cases:
   writer.writerow([c['motor'],c['torque_case'],f"{c['slack_tension_n_assumed']:.1f}",
    f"{c['motor_torque_nm']:.6f}",f"{c['force_difference_n']:.6f}",
    f"{c['motor_pulley_radial_n_screen']:.6f}",f"{c['assumed_overhang_mm']:.1f}",
    f"{c['motor_pulley_bending_moment_nm_screen']:.6f}",
    f"{c['output_yaw_torque_nm_ideal_efficiency_screen']:.6f}"])
 return report

if __name__=='__main__':
 r=build();print(json.dumps({'results':len(r['force_cases']),'mixed_rail_ok':r['mixed_motor_direct_rail']['shared_direct_power_rail_possible'],'xc_est_no_slack_N':next(c['motor_pulley_radial_n_screen'] for c in r['force_cases'] if c['motor']=='XC330-T288-T' and c['torque_case']=='estimated_disclosure' and c['slack_tension_n_assumed']==0),'release':r['mechanical_design_release']},indent=2))