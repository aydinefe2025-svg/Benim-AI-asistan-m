#!/usr/bin/env python3
"""Rev Z: experimental 5-mm test-spindle to 60T smooth-blank positive-key interface.

CAD is for UNPOWERED BENCH measurement, not a load-bearing or energized robot.
The 2GT belt has NO compatible teeth in this smooth reference blank. The motor
and output yaw mechanism still have NO verified couplings.
"""
from __future__ import annotations
import hashlib,json,math,zipfile,tempfile
from pathlib import Path
import cadquery as cq
import trimesh

ROOT=Path(__file__).resolve().parent
SOURCE=ROOT/'input/REV_Y_VERIFIED_SOURCE.zip'
SHA_Y='79bca20e72e48cc649ffaa67ceb9a70e028211b1ccd92d540da51d449c9a0a14'
SHA_C='d0eb9c255882fe97af54f26f7ee1332b4c80236e55fa7cf685ef0e7d0cbb0b1d'
SHA_X='bbd28a1105c3714ae3fdf54902e83781573e52a7190491f2704f81a919aa5384'
SHAFT_D=5.0
KEY_W=2.0
KEY_RADIAL_MIN=1.60
KEY_RADIAL_MAX=3.70
KEY_Z=22.0
KEY_LENGTH=6.0
LARGE_PULLEY_OD=37.689186 # Rev U blank, without GT2 teeth
SMALL_PITCH_RADIUS=20.0/math.pi
RATIO=3.0
EFFICIENCY_ILLUSTRATIVE=0.85

class GateError(ValueError):pass

def hash_bytes(data):return hashlib.sha256(data).hexdigest()

def source_gate(path=SOURCE):
    path=Path(path)
    if not path.is_file() or hash_bytes(path.read_bytes())!=SHA_Y:raise GateError('Pinned Rev Y source absent or altered')
    with zipfile.ZipFile(path) as z:
        if z.testzip() is not None:raise GateError('Rev Y ZIP CRC failed')
        manifest=json.loads(z.read('SHA256_MANIFEST.json'))
        # Rev Y manifest may define files dict; SHA-pin upstream ZIP is already mandatory.
        report=json.loads(z.read('output/REV_Y_DUAL625_LOAD_GATE.json'))
        if report.get('physical_robot_release')!='NO_GO' or report.get('cad',{}).get('mockup_BRep_solids')!=15:
            raise GateError('Rev Y upstream report not fail-closed')
        if hash_bytes(z.read('input/RevC_original_45part.glb'))!=SHA_C or hash_bytes(z.read('input/RevX_original_evidence.zip'))!=SHA_X:
            raise GateError('Embedded CAD or Rev X SHA mismatch')
    return report

def shaft_with_keyseat():
    spindle=cq.Workplane('XY').circle(SHAFT_D/2).extrude(46).translate((0,0,2))
    notch=(cq.Workplane('XY').box(KEY_RADIAL_MAX-KEY_RADIAL_MIN,KEY_W,KEY_LENGTH,centered=(False,True,False))
           .translate((KEY_RADIAL_MIN,0,KEY_Z)))
    return spindle.cut(notch)

def pulley_with_integral_hub_web():
    # Continuous annular 60T OD blank and hub web, ONE solid; 2GT teeth are absent.
    blank=cq.Workplane('XY').circle(LARGE_PULLEY_OD/2).circle(SHAFT_D/2).extrude(KEY_LENGTH).translate((0,0,KEY_Z))
    radial_keyslot=(cq.Workplane('XY').box(KEY_RADIAL_MAX-KEY_RADIAL_MIN,KEY_W,KEY_LENGTH,centered=(False,True,False))
                    .translate((KEY_RADIAL_MIN,0,KEY_Z)))
    return blank.cut(radial_keyslot)

def loose_key():
    # Rectangular test key in open radial keyway, not a DIN/ISO-qualified key.
    return (cq.Workplane('XY').box(KEY_RADIAL_MAX-KEY_RADIAL_MIN,KEY_W,KEY_LENGTH,centered=(False,True,False))
            .translate((KEY_RADIAL_MIN,0,KEY_Z)))

def parts():
    return {'BENCH_5MM_SHAFT_WITH_CANDIDATE_KEYSEAT':shaft_with_keyseat(),
            'BENCH_60T_SMOOTH_PULLEY_WITH_INTEGRAL_WEB_NO_TEETH':pulley_with_integral_hub_web(),
            'BENCH_RECTANGULAR_2MM_KEY_NOT_RATED':loose_key()}

def check_mechanics(parts_dict=None,penetration_threshold=1e-6):
    ps=parts_dict if parts_dict is not None else parts()
    if set(ps)!=set(parts()):raise GateError('Missing assembly part')
    for name,solid in ps.items():
        if len(solid.solids().vals())!=1 or solid.val().Volume()<=0:
            raise GateError('Non-positive or multi-solid '+name)
    names=list(ps)
    intersections=[]
    for i,name_a in enumerate(names):
        for name_b in names[i+1:]:
            try:v=ps[name_a].intersect(ps[name_b]).val().Volume()
            except Exception as e:raise GateError('BRep Boolean failed: '+str(e)) from e
            if v>penetration_threshold:raise GateError(f'Assembly penetration {name_a} vs {name_b}: {v} mm3')
            intersections.append({'part_a':name_a,'part_b':name_b,'intersection_mm3':round(v,9)})
    # If we accidentally reintroduce Rev Y's disconnected 20.4mm ID annulus,
    # key would FLOAT inside a 20.4mm hole and no functional torque coupling exists.
    blank=ps['BENCH_60T_SMOOTH_PULLEY_WITH_INTEGRAL_WEB_NO_TEETH']
    # Positive web material exists at 5.0mm from center on either side of key.
    for yy in (-3.0,3.0):
        probe=cq.Workplane('XY').box(.15,.15,.15).translate((5,yy,25))
        if blank.intersect(probe).val().Volume()<.002:
            raise GateError('Integral torque-carrying web absent')
    return intersections

def illustrative_key_load(torque_input_nm=0.184,efficiency=EFFICIENCY_ILLUSTRATIVE):
    if not all(math.isfinite(x) for x in (torque_input_nm,efficiency)) or torque_input_nm<0 or not 0<efficiency<=1:
        raise GateError('Invalid hypothetical motor torque or efficiency')
    transmitted_nm=torque_input_nm*RATIO*efficiency
    force_n=transmitted_nm*1000/(SHAFT_D/2)
    shear_area_mm2=KEY_W*KEY_LENGTH
    return {'hypothetical_input_motor_torque_nm':torque_input_nm,
            'hypothetical_output_torque_nm':transmitted_nm,
            'force_at_shaft_radius_n':force_n,
            'nominal_key_shear_area_mm2':shear_area_mm2,
            'illustrative_avg_key_shear_n_per_mm2':force_n/shear_area_mm2,
            'unknown_key_material_and_proof_strength':True,
            'unknown_real_motor_continuous_torque':True,
            'not_rated_not_a_robot_drive':True}

def build(out=None,verify_source=True):
    report=source_gate() if verify_source else None
    out=Path(out or ROOT/'output');out.mkdir(parents=True,exist_ok=True)
    model=parts();overlaps=check_mechanics(model)
    scene=trimesh.Scene()
    for name,obj in model.items():
        cq.exporters.export(obj,str(out/(name+'.step')))
        cq.exporters.export(obj,str(out/(name+'.stl')),tolerance=.025,angularTolerance=.12)
        mesh=trimesh.load_mesh(str(out/(name+'.stl')),process=False)
        scene.add_geometry(mesh,geom_name=name,node_name=name)
    glb=out/'BENCH_KEYED_YAW_HUB_THREE_PARTS_NOT_FOR_ROBOT.glb'
    glb.write_bytes(scene.export(file_type='glb'))
    result={'revision':'Rev Z','scope':'UNPOWERED BENCH 5mm key experiment, 60T smooth pulley blank',
            'source_revY_zip_SHA256':SHA_Y,'rev_c_source_SHA256':SHA_C,
            'revY_upstream_force_cases':len(report['force_cases']) if report else None,
            'cad_parts':len(model),'cad_intersection_checks':overlaps,
            'shaft_d_mm':SHAFT_D,'nominal_key_width_mm':KEY_W,'nominal_key_length_mm':KEY_LENGTH,
            'key_radial_extent_mm':[KEY_RADIAL_MIN,KEY_RADIAL_MAX],
            'pulley_nominal_smooth_od_mm':LARGE_PULLEY_OD,
            'integral_web_and_positive_key_interface_modelled':True,
            'key_proof_strength_or_standard_verified':False,
            'real_gt2_pulley_teeth_modelled':False,'motor_to_drive_shaft_coupler_verified':False,
            'supported_yaw_shaft_to_actual_robot_coupled':False,
            'bearing_axial_retention_verified':False,
            'real_motor_rated_thermal_torque_verified':False,
            'load_cases':[illustrative_key_load(.100),illustrative_key_load(.184)],
            'real_robot_manufacture_authorized':False,'energization_authorized':False,
            'physical_robot_release':'NO_GO',
            'unresolved':['OE motor shaft spline and connection','real 2GT grooves+208mm belt tooth engagement',
                'key material, tolerance and strength plus 5mm spindle groove fatigue',
                'bearing fits + true axial retention and mounting bolts',
                'independent output yaw coupling and support mount',
                'servo voltage isolation, brake, hardware E-stop, physical torque/thermal tests']}
    (out/'REV_Z_KEYED_HUB_GATE.json').write_text(json.dumps(result,sort_keys=True,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    return result

if __name__=='__main__':
    b=build();print(json.dumps({'parts':b['cad_parts'],'checks':len(b['cad_intersection_checks']),
                                 'hypothetical_key_shear':b['load_cases'][1]['illustrative_avg_key_shear_n_per_mm2'],
                                 'physical_release':b['physical_robot_release']},indent=2))