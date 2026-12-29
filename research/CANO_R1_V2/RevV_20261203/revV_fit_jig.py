#!/usr/bin/env python3
"""Rev V: static bench-only 208-2GT alignment/center-distance fixture.

This is NOT a yaw robot mount, a pulley, a structural bearing housing,
or a motor shaft adapter. Never authorize manufacture of load-bearing robot
components or any motor power on the basis of these bench fit geometry files.
"""
from __future__ import annotations
import hashlib, json, math
from pathlib import Path
import cadquery as cq
from scipy.optimize import brentq
import trimesh

ROOT=Path(__file__).resolve().parent
SRC=ROOT/'input/source/R1_V2_M2_BOLT_CORRECTED_45PART_DEMO.glb'
SOURCE_SHA='d0eb9c255882fe97af54f26f7ee1332b4c80236e55fa7cf685ef0e7d0cbb0b1d'
PITCH=2.0
DRIVE_TEETH=20
YAW_TEETH=60
BELT_TEETH=104
BELT_WIDTH_ASSUMED=6.0  # Confirm stock SKU before purchase/fit
SHAFT_TEST_BORE_D=5.2  # 5 mm test pin only, not ROBOTIS horn/shaft
RING_TEST_BORE_D=20.4  # Matches Rev U reference empty ring bore only
PLATE_W=50.0
PLATE_LENGTH=112.0
PLATE_THICK=7.0
PLATE_Y_CENTER=-27.5
MOTOR_SLOT_TRAVEL_HALF=1.5


def source_guard(path=SRC):
    p=Path(path)
    if not p.exists() or hashlib.sha256(p.read_bytes()).hexdigest()!=SOURCE_SHA:
        raise ValueError('Authenticated original Rev C GLB absent or modified')
    sc=trimesh.load(str(p),force='scene',process=False)
    if len(sc.geometry)!=45:raise ValueError('Unexpected source mesh count')
    return sc


def belt_length(c, r, R):
    if not all(math.isfinite(v) for v in (c,r,R)) or min(r,R)<=0 or c<=abs(R-r):
        raise ValueError('Invalid belt center or pulley radii')
    alpha=math.asin((R-r)/c)
    return 2*math.sqrt(c*c-(R-r)**2)+math.pi*(R+r)+2*(R-r)*alpha


def pitch_geometry():
    r=PITCH*DRIVE_TEETH/(2*math.pi);R=PITCH*YAW_TEETH/(2*math.pi)
    length=BELT_TEETH*PITCH
    c=brentq(lambda x:belt_length(x,r,R)-length,abs(R-r)+1e-5,150,xtol=1e-12)
    return {'belt_code':'208-2GT', 'belt_pitch_length_mm':length,'belt_teeth':BELT_TEETH,
     'driver_teeth':DRIVE_TEETH,'driven_teeth':YAW_TEETH,'ratio_motor_turns_per_yaw_turn':3,
     'drive_pitch_radius_mm':r,'yaw_pitch_radius_mm':R,'center_distance_exact_mm':c,
     'center_travel_range_mm':[c-MOTOR_SLOT_TRAVEL_HALF,c+MOTOR_SLOT_TRAVEL_HALF],
     'approx_required_belt_length_at_endpoints_mm':[belt_length(c-MOTOR_SLOT_TRAVEL_HALF,r,R),belt_length(c+MOTOR_SLOT_TRAVEL_HALF,r,R)]}


def plate_cad():
    c=pitch_geometry()['center_distance_exact_mm']
    # Bench verification fixture, two 5-mm gauge pins. Motor position slot only.
    plate=cq.Workplane('XY').box(PLATE_W,PLATE_LENGTH,PLATE_THICK,centered=(True,True,False)).translate((0,PLATE_Y_CENTER,0))
    yaw_hole=cq.Workplane('XY').circle(SHAFT_TEST_BORE_D/2).extrude(PLATE_THICK+2).translate((0,0,-1))
    slot_length=SHAFT_TEST_BORE_D+2*MOTOR_SLOT_TRAVEL_HALF
    motor_slot=cq.Workplane('XY').slot2D(slot_length,SHAFT_TEST_BORE_D,angle=90).extrude(PLATE_THICK+2).translate((0,-c,-1))
    part=plate.cut(yaw_hole).cut(motor_slot)
    # Optional visual landmarks only, not hardware attachment holes.
    for x in (-17.0,17.0):
        for y in (13.0,-75.0):
            datum=cq.Workplane('XY').center(x,y).circle(1.7).extrude(PLATE_THICK+2).translate((0,0,-1))
            part=part.cut(datum)
    return part


def yaw_pilot_insert():
    # Clearance plug for Rev U **reference** ring bore. Not a keyed torque coupling.
    stem_od=20.0;stem_h=6.5;flange_od=26.0;flange_h=1.5
    flange=cq.Workplane('XY').circle(flange_od/2).extrude(flange_h)
    stem=cq.Workplane('XY').circle(stem_od/2).extrude(stem_h).translate((0,0,flange_h))
    part=flange.union(stem)
    return part.cut(cq.Workplane('XY').circle(SHAFT_TEST_BORE_D/2).extrude(flange_h+stem_h+2).translate((0,0,-1)))


def test_pin():
    # Dummy geometry for visual alignment, not actual steel shaft selection.
    return cq.Workplane('XY').circle(2.5).extrude(21)


def nominal_wheels():
    # Smooth nominal OD **schematics** with 5.2 mm dummy bores; not GT2 teeth.
    d=pitch_geometry();offset=0.508/2
    big=(cq.Workplane('XY').circle(d['yaw_pitch_radius_mm']-offset).circle(RING_TEST_BORE_D/2).extrude(6))
    small=(cq.Workplane('XY').circle(d['drive_pitch_radius_mm']-offset).circle(SHAFT_TEST_BORE_D/2).extrude(6))
    return big,small


def build(out=None):
    source_guard()
    out=Path(out or ROOT/'output');out.mkdir(exist_ok=True,parents=True)
    p=pitch_geometry();c=p['center_distance_exact_mm']
    models={'BENCH_ONLY_208_2GT_CENTER_GAUGE':plate_cad(),
       'BENCH_ONLY_REVU_RING_BORE_PILOT':yaw_pilot_insert(),
       'BENCH_ONLY_5MM_TEST_PIN':test_pin(),
       'YAW_60T_SMOOTH_OD_ONLY':nominal_wheels()[0],
       'MOTOR_20T_SMOOTH_OD_ONLY':nominal_wheels()[1]}
    for name,part in models.items():
        assert len(part.solids().vals())==1 and part.val().Volume()>0,name
        cq.exporters.export(part,str(out/(name+'.step')))
        cq.exporters.export(part,str(out/(name+'.stl')),tolerance=.03,angularTolerance=.15)
    sc=trimesh.Scene()
    poses={'BENCH_ONLY_208_2GT_CENTER_GAUGE':(0,0,0),
      'BENCH_ONLY_REVU_RING_BORE_PILOT':(0,0,7),
      'BENCH_ONLY_5MM_TEST_PIN':(0,0,0),
      'YAW_60T_SMOOTH_OD_ONLY':(0,0,8.5),
      'MOTOR_20T_SMOOTH_OD_ONLY':(0,-c,8.5)}
    for name,pos in poses.items():
        m=trimesh.load_mesh(str(out/(name+'.stl')),process=False)
        m.apply_translation(pos)
        sc.add_geometry(m,geom_name=name,node_name=name)
    # A second dummy shaft to show motor position. Separate node.
    m=trimesh.load_mesh(str(out/'BENCH_ONLY_5MM_TEST_PIN.stl'),process=False)
    m.apply_translation((0,-c,0));sc.add_geometry(m,geom_name='MOTOR_TEST_PIN',node_name='MOTOR_TEST_PIN')
    (out/'BENCH_ONLY_ASSEMBLY_6_MESHES.glb').write_bytes(sc.export(file_type='glb'))
    # Noncontact fiducial check between plate vs actual robot: intentionally separate.
    p.update({'source_sha256':SOURCE_SHA,'plate_dimensions_mm':[PLATE_W,PLATE_LENGTH,PLATE_THICK],
      'test_shaft_nominal_diameter_mm':5.0,'bench_shaft_bore_mm':SHAFT_TEST_BORE_D,
      'reference_ring_bore_diameter_mm':RING_TEST_BORE_D,'pilot_stem_diameter_mm':20.0,
      'belt_width_assumed_mm':BELT_WIDTH_ASSUMED,
      'test_fixture_only':True,'real_motor_shaft_connection_validated':False,
      'genuine_tooth_profile_in_CAD':False,'real_belt_tension_verified':False,
      'real_bearing_support_verified':False,'yaw_ring_torque_coupling_verified':False,
      'mount_to_robot_base_validated':False,'physical_release':'NO_GO','motor_power_allowed':False,
      'notes':['Bench test pin diameter 5mm is a chosen jig size only: not the OEM XL330 output spline.',
      'The belt is a stock catalog item; its availability and individual belt dimensions were not inspected.',
      'CAD surfaces for nominal pulleys are smooth test visualizations; buy matching toothed 2GT stock pulleys.',
      'A jig is not a rated load-bearing motor mount, and slot travel does not specify belt tension.',
      'Real motor STEP/horn, yaw ring keyed fixture, side load bearings, physical hardware safety still unknown.']})
    (out/'REV_V_FIT_GATE.json').write_text(json.dumps(p,indent=2,ensure_ascii=False,sort_keys=True)+'\n')
    return p

if __name__=='__main__':
    print(json.dumps(build(),indent=2,ensure_ascii=False))