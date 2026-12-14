#!/usr/bin/env python3
"""625-2RS bench alignment carrier with axially supported 5-mm gauge pins.

Reference FDM geometry ONLY. Bearing seat fit, material strength, belt
pretension, drive load, and actual robot base interfaces are UNVERIFIED.
"""
from __future__ import annotations
import json
from pathlib import Path
import cadquery as cq
import trimesh
from revV_fit_jig import source_guard,pitch_geometry,PLATE_THICK,PLATE_W,PLATE_LENGTH,PLATE_Y_CENTER,SHAFT_TEST_BORE_D,MOTOR_SLOT_TRAVEL_HALF

ROOT=Path(__file__).resolve().parent
BEARING_OD=16.0
BEARING_ID=5.0
BEARING_WIDTH=5.0
SEAT_BORE_DIAMETER=16.2
POCKET_BOTTOM_SUPPORT_THICKNESS=2.0
CARRIAGE_W=33.0
CARRIAGE_L=25.0
CARRIAGE_THICK=7.0
M3_CLEARANCE_D=3.4
M3_BOLTS_X=(-11.0,11.0)


def annulus_bearing_envelope():
    return cq.Workplane('XY').circle(BEARING_OD/2).circle(BEARING_ID/2).extrude(BEARING_WIDTH)


def counterbore(part,x,y,z_bottom,depth):
    big=(cq.Workplane('XY').center(x,y).circle(SEAT_BORE_DIAMETER/2)
          .extrude(depth+0.02).translate((0,0,z_bottom)))
    return part.cut(big)


def build_yaw_plate():
    c=pitch_geometry()['center_distance_exact_mm']
    base=(cq.Workplane('XY').box(PLATE_W,PLATE_LENGTH,PLATE_THICK,centered=(True,True,False))
          .translate((0,PLATE_Y_CENTER,0)))
    # Fixed yaw bearing boss raises its pocket to the SAME height as the
    # separate 7 mm high sliding carriage. Without the boss the two bearing
    # support planes would be axially misaligned by 7 mm.
    yaw_boss=cq.Workplane('XY').circle(15.0).extrude(7.0).translate((0,0,7.0))
    base=base.union(yaw_boss)
    through=cq.Workplane('XY').circle(SHAFT_TEST_BORE_D/2).extrude(16).translate((0,0,-1))
    base=base.cut(through)
    base=counterbore(base,0,0,9.0,5.0)
    motor_slot=(cq.Workplane('XY').slot2D(SHAFT_TEST_BORE_D+2*MOTOR_SLOT_TRAVEL_HALF,SHAFT_TEST_BORE_D,angle=90)
                .extrude(9).translate((0,-c,-1)))
    base=base.cut(motor_slot)
    # M3 slots are *prototype clamp screw clearances*, not rated robot fasteners.
    for x in M3_BOLTS_X:
        cut=cq.Workplane('XY').slot2D(M3_CLEARANCE_D+2*MOTOR_SLOT_TRAVEL_HALF,M3_CLEARANCE_D,angle=90).extrude(9).translate((x,-c,-1))
        base=base.cut(cut)
    return base


def sliding_carriage():
    part=cq.Workplane('XY').box(CARRIAGE_W,CARRIAGE_L,CARRIAGE_THICK,centered=(True,True,False))
    part=part.cut(cq.Workplane('XY').circle(SHAFT_TEST_BORE_D/2).extrude(CARRIAGE_THICK+2).translate((0,0,-1)))
    part=counterbore(part,0,0,2.0,5.0)
    for x in M3_BOLTS_X:
        part=part.cut(cq.Workplane('XY').center(x,0).circle(M3_CLEARANCE_D/2).extrude(CARRIAGE_THICK+2).translate((0,0,-1)))
    return part


def bearing_report():
    c=pitch_geometry()['center_distance_exact_mm']
    return {'revision':'Rev V benchtop bearing/slider fixture','source_shas_verified':True,
            'stock_bearing_family_reference':'625-2RS / 625ZZ',
            'bearing_boundary_dimensions_mm':[BEARING_ID,BEARING_OD,BEARING_WIDTH],
            'bearing_fit_cavity_od_mm':SEAT_BORE_DIAMETER,
            'bearing_seat_radial_clearance_each_side_mm':(SEAT_BORE_DIAMETER-BEARING_OD)/2,
            'bearing_axial_bottom_lip_mm':POCKET_BOTTOM_SUPPORT_THICKNESS,
            'coaxial_yaw_and_motor_bearing_seat_z_interval_mm':[9.0,14.0],
            'motor_carriage_adjustment_full_mm':2*MOTOR_SLOT_TRAVEL_HALF,
            'motor_pin_nominal_y_mm':-c,
            'motor_carriage_mounting_holes_M3_diameter_mm':M3_CLEARANCE_D,
            'shaft_gauge_bore_mm':SHAFT_TEST_BORE_D,
            'fixture_has_two_bearing_pockets':True,
            'motor_carriage_clamp_force_calculated':False,
            'bearing_radial_loading_verified':False,
            'printed_material_crush_fatigue_verified':False,
            'bearing_seat_fdm_fit_measured':False,
            'motor_spline_pattern_or_servo_mount_present':False,
            'positive_yaw_torque_connection_present':False,
            'robot_base_mounting_interface_present':False,
            'safe_to_use_for':'unpowered fit and belt-center calibration with separately selected 5-mm bench gauge pins only',
            'physical_robot_release':'NO_GO', 'robot_power_up_allowed':False}


def export(path=None):
    source_guard()
    out=Path(path or ROOT/'bearing_output');out.mkdir(exist_ok=True,parents=True)
    models={'BENCH_625_YAW_FIXED_SEAT_PLATE':build_yaw_plate(),
            'BENCH_625_MOTOR_SLIDING_CARRIAGE':sliding_carriage(),
            'BENCH_625_BEARING_OUTER_ENVELOPE':annulus_bearing_envelope()}
    for name,p in models.items():
        assert len(p.solids().vals())==1 and p.val().Volume()>0
        cq.exporters.export(p,str(out/(name+'.step')))
        cq.exporters.export(p,str(out/(name+'.stl')),tolerance=.03,angularTolerance=.15)
    c=pitch_geometry()['center_distance_exact_mm']
    sc=trimesh.Scene()
    translations={'BENCH_625_YAW_FIXED_SEAT_PLATE':(0,0,0),
          'BENCH_625_MOTOR_SLIDING_CARRIAGE':(0,-c,7)}
    for name,xyz in translations.items():
        mesh=trimesh.load_mesh(out/(name+'.stl'))
        mesh.apply_translation(xyz)
        sc.add_geometry(mesh,node_name=name,geom_name=name)
    for name,xyz in (('YAW_625_ENVELOPE',(0,0,9)),('MOTOR_625_ENVELOPE',(0,-c,9))):
        m=trimesh.load_mesh(out/'BENCH_625_BEARING_OUTER_ENVELOPE.stl');m.apply_translation(xyz)
        sc.add_geometry(m,node_name=name,geom_name=name)
    (out/'BENCH_625_SLIDER_FIT_ASSEMBLY_4_MESHES.glb').write_bytes(sc.export(file_type='glb'))
    report=bearing_report()
    (out/'BENCH_625_GAUGE_GATE.json').write_text(json.dumps(report,indent=2,sort_keys=True)+'\n')
    return report

if __name__=='__main__':print(json.dumps(export(),indent=2))