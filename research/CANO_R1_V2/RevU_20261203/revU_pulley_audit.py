#!/usr/bin/env python3
"""CANO R1-V2 Rev U: fail-closed reference geometry correction and interference audit.

CAD is NOT GT2 tooth geometry, does not provide belts, shafts, bearings, brakes,
operational limits, or authorization to manufacture or power a robot.
"""
from __future__ import annotations
import hashlib, json, math
from pathlib import Path
import cadquery as cq
import trimesh
from shapely.geometry import Polygon
from yaw_belt_reference import authenticate_source, belt_centerline, pitch_radii, solve_center_distance

ROOT=Path(__file__).resolve().parent
ORIG=ROOT/'baseline_step'
OUTPUT=ROOT/'output'
SRC=ROOT/'source/R1_V2_M2_BOLT_CORRECTED_45PART_DEMO.glb'
SOURCE_SHA='d0eb9c255882fe97af54f26f7ee1332b4c80236e55fa7cf685ef0e7d0cbb0b1d'
BELT_PITCH=2.0
DRIVER=20
DRIVEN=60
BELT_TEETH=104
TIP_DIAMETER_REDUCTION_MM=0.508 # reference GT2 pitch diameter minus tooth-tip outside diameter
PLANE_Z=48.0
WIDTH=6.0
RING_BORE=10.2


def nominal_dimensions():
    r,R=pitch_radii(BELT_PITCH,DRIVER,DRIVEN)
    outer_r=r-TIP_DIAMETER_REDUCTION_MM/2
    outer_R=R-TIP_DIAMETER_REDUCTION_MM/2
    d=solve_center_distance(BELT_TEETH,BELT_PITCH,DRIVER,DRIVEN)
    assert outer_R>RING_BORE and outer_r>0
    return {'pitch_radius_motor_mm':r,'pitch_radius_yaw_mm':R,
            'reference_tip_radius_motor_mm':outer_r,'reference_tip_radius_yaw_mm':outer_R,
            'center_distance_mm':d,'belt_pitch_length_mm':BELT_TEETH*BELT_PITCH,
            'motor_tip_diameter_mm':2*outer_r,'yaw_tip_diameter_mm':2*outer_R}


def read_baseline():
    files={'yaw':'DRIVEN_YAW_RING_BLANK_NO_TEETH_NO_MOUNT.step',
           'motor':'MOTOR_PULLEY_BLANK_NO_SHAFT_PROFILE.step',
           'belt':'BELT_SWEEP_ENVELOPE_NO_TEETH.step'}
    shapes={k:cq.importers.importStep(str(ORIG/v)) for k,v in files.items()}
    for k,obj in shapes.items():
        if len(obj.solids().vals())!=1 or obj.val().Volume()<=0:raise ValueError('Baseline missing/non-solid '+k)
    return shapes


def intersection_volume(a,b):
    return a.intersect(b).val().Volume()


def make_reference():
    m=nominal_dimensions();r=m['pitch_radius_motor_mm'];R=m['pitch_radius_yaw_mm'];d=m['center_distance_mm']
    yaw=(cq.Workplane('XY').circle(m['reference_tip_radius_yaw_mm']).circle(RING_BORE)
         .extrude(WIDTH).translate((0,0,PLANE_Z)))
    motor=(cq.Workplane('XY').center(0,-d).circle(m['reference_tip_radius_motor_mm'])
           .extrude(WIDTH).translate((0,0,PLANE_Z)))
    points=belt_centerline(d,r,R)
    # Only the *outside flank* of a belt pitch line; deliberately NOT a real belt
    # and does NOT imply contact/GT2 meshing. A near-zero radial clearance to
    # tooth-tip geometry would be a false comfort without tooth profile.
    region=Polygon(points)
    if not region.is_valid or region.area<=0:raise ValueError('invalid centerline polygon')
    outer_shell=region.buffer(0.70,resolution=16).difference(region.buffer(0.30,resolution=16))
    if not outer_shell.is_valid or outer_shell.geom_type!='Polygon' or len(outer_shell.interiors)!=1:
        raise ValueError('invalid outer-side pitch guide')
    shell=(cq.Workplane('XY')
           .polyline(list(outer_shell.exterior.coords)).close()
           .polyline(list(outer_shell.interiors[0].coords)).close()
           .extrude(WIDTH).translate((0,0,PLANE_Z)))
    return {'yaw':yaw,'motor':motor,'guide':shell}


def audit():
    authenticate_source(SRC)
    old=read_baseline()
    old_big=intersection_volume(old['yaw'],old['belt'])
    old_small=intersection_volume(old['motor'],old['belt'])
    old_pulleys=intersection_volume(old['yaw'],old['motor'])
    if old_big<100 or old_small<100 or old_pulleys>1e-4:
        raise RuntimeError('Baseline interference finding not reproduced; fail closed')
    new=make_reference()
    new_big=intersection_volume(new['yaw'],new['guide'])
    new_small=intersection_volume(new['motor'],new['guide'])
    new_pulleys=intersection_volume(new['yaw'],new['motor'])
    if max(new_big,new_small,new_pulleys)>1e-4:raise RuntimeError('Reference guide intersections remain')
    nom=nominal_dimensions()
    report={
        'revision':'Rev U - pulley pitch-vs-OD reconciliation',
        'source_sha256':SOURCE_SHA,
        'original_belt_yaw_intersection_mm3':old_big,
        'original_belt_motor_intersection_mm3':old_small,
        'original_pulley_pulley_intersection_mm3':old_pulleys,
        'old_yaw_outer_diameter_mm':40.8,
        'old_motor_outer_diameter_mm':15.2,
        'nominal_dimensions':nom,
        'corrected_yaw_pulley_guide_intersection_mm3':new_big,
        'corrected_motor_pulley_guide_intersection_mm3':new_small,
        'corrected_pulley_pulley_intersection_mm3':new_pulleys,
        'reference_guide_is_real_belt':False,
        'GT2_teeth_and_belt_engagement_defined':False,
        'OEM_motor_shaft_adapter_and_output_coupling_defined':False,
        'belt_sweep_vs_robot_whole_angle_certified':False,
        'physical_release':'NO_GO', 'power_up_permission':False,
        'notes':['Old STEP solids interpenetrate with previous belt envelope.',
                 'Corrected tooth-tip nominal ODs are reference envelope sizes only.',
                 'New exterior pitch-guide has no physical belt teeth or engagement and is deliberately separated from pulley blanks.',
                 'Real toothed belt/pulley assembly collision remains UNVERIFIED.']
    }
    return report,new


def build():
    report,shapes=audit()
    OUTPUT.mkdir(parents=True,exist_ok=True)
    names={'yaw':'YAW_60T_NOMINAL_TIP_BLANK_NO_TEETH_NO_MOUNT',
           'motor':'MOTOR_20T_NOMINAL_TIP_BLANK_NO_TEETH_NO_SHAFT',
           'guide':'OUTER_PITCH_GUIDE_NOT_A_BELT'}
    for k,obj in shapes.items():
        name=names[k]
        cq.exporters.export(obj,str(OUTPUT/(name+'.step')))
        cq.exporters.export(obj,str(OUTPUT/(name+'.stl')),tolerance=.05,angularTolerance=.2)
    sc=trimesh.load(str(SRC),force='scene',process=False)
    for name in names.values():
        mesh=trimesh.load_mesh(str(OUTPUT/(name+'.stl')),process=False)
        sc.add_geometry(mesh,node_name=name,geom_name=name)
    glb=OUTPUT/'CANO_R1_V2_REVU_48_NODE_PITCH_GUIDE_ONLY.glb'
    glb.write_bytes(sc.export(file_type='glb'))
    assert len(trimesh.load(str(glb),force='scene',process=False).geometry)==48
    (OUTPUT/'REV_U_PULLEY_INTERFERENCE_AUDIT.json').write_text(json.dumps(report,indent=2,ensure_ascii=False,sort_keys=True)+'\n')
    return report

if __name__=='__main__':
    print(json.dumps(build(),indent=2))