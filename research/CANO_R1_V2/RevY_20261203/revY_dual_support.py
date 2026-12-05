#!/usr/bin/env python3
"""CANO Rev Y: two-sided, *unpowered bench* 625 supported shaft test concept.

No motor interface, GT2 teeth, torque coupling, static/axial rated assembly,
measured print tolerance, or live robot attachment. Not a production mechanism.
Each number and candidate geometry is a conditional pre-design screen only.
"""
from __future__ import annotations
import hashlib, json, math, zipfile
from pathlib import Path
import cadquery as cq
import trimesh

ROOT=Path(__file__).resolve().parent
SRC_X=ROOT/'input/RevX_original_evidence.zip'
SRC_C=ROOT/'input/RevC_original_45part.glb'
SHA_X='bbd28a1105c3714ae3fdf54902e83781573e52a7190491f2704f81a919aa5384'
SHA_C='d0eb9c255882fe97af54f26f7ee1332b4c80236e55fa7cf685ef0e7d0cbb0b1d'
C=62.70278527202824
BELT_CENTER_Z=25.0
LOWER_BEARING_Z=11.5
UPPER_BEARING_Z=38.5
SUPPORT_SPAN=UPPER_BEARING_Z-LOWER_BEARING_Z
SHAFT_D=5.0
BEARING_ID=5.0
BEARING_OD=16.0
BEARING_W=5.0
SEAT_D=16.2   # conceptual +0.1mm radial looseness; NOT verified fit
SMALL_OD=12.224395  # smooth schematic only, no genuine 2GT grooves
LARGE_OD=37.689186
CANDIDATE_OVERHANG_MM=10.0
POSTS=[(x,y) for x in (-23.0,23.0) for y in (14.0,-78.0)]
SKF_625_2RS1_STATIC_N=290.0
SKF_625_2RS1_DYNAMIC_N=936.0
SKF_PAGE='https://www.skf.com/ba/products/rolling-bearings/ball-bearings/deep-groove-ball-bearings/productid-625-2RS1'
HANDBOOK='https://sdp-si.com/D820/PDFS/Technical-Section.pdf'

class GateError(ValueError):pass

def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def source_gate(path_x=SRC_X,path_c=SRC_C):
    if digest(path_x)!=SHA_X or digest(path_c)!=SHA_C:
        raise GateError('Source Rev X ZIP or Rev C GLB SHA-256 does not match pinned original')
    with zipfile.ZipFile(path_x) as z:
        if z.testzip() is not None:raise GateError('Bad source archive CRC')
        report=json.loads(z.read('output/REV_X_BELT_LOAD_POWER_GATE.json'))
    if len(report.get('force_cases',[]))!=16 or report.get('robot_energization_authorized') is not False:
        raise GateError('Upstream Rev X report missing or unsafe')
    sc=trimesh.load(str(path_c),force='scene',process=False)
    if len(sc.geometry)!=45:raise GateError('Unexpected Rev C source mesh count')
    return report

def react_midspan(force_n, z_n= BELT_CENTER_Z, low=LOWER_BEARING_Z,high=UPPER_BEARING_Z):
    # Supports are POINT REACTIONS, and shaft remains ideal simply supported.
    if not all(math.isfinite(v) for v in (force_n,z_n,low,high)):
        raise GateError('Nonfinite load geometry')
    if force_n<0 or not low<z_n<high:
        raise GateError('Only positive force BETWEEN separate bearings is allowed')
    L=high-low
    Ra=force_n*(high-z_n)/L
    Rb=force_n*(z_n-low)/L
    M=Ra*(z_n-low)
    return {'force_n':force_n,'lower_bearing_n':Ra,'upper_bearing_n':Rb,
            'maximum_shaft_bending_nmm':M,'span_mm':L,
            'belt_force_z_mm':z_n,'bearing_centers_z_mm':[low,high]}

def react_overhung(force_n, overhang_mm=CANDIDATE_OVERHANG_MM, span_mm=SUPPORT_SPAN):
    if not all(math.isfinite(v) for v in (force_n,overhang_mm,span_mm)):
        raise GateError('Nonfinite overhang geometry')
    if force_n<0 or overhang_mm<0 or span_mm<=0:
        raise GateError('Invalid overhang geometry')
    return {'near_bearing_n':force_n*(1+overhang_mm/span_mm),
            'far_bearing_signed_n':-force_n*overhang_mm/span_mm,
            'maximum_shaft_bending_nmm':force_n*overhang_mm,
            'overhang_mm':overhang_mm,'span_mm':span_mm}

def shaft_model_what_if(force_n, E_n_mm2=200000.0, shaft_d=SHAFT_D):
    """Optional *assumed* E=200GPa solid-steel and elastic small deflection; not a material spec."""
    if not all(math.isfinite(a) for a in (force_n,E_n_mm2,shaft_d)) or force_n<0 or E_n_mm2<=0 or shaft_d<=0:
        raise GateError('Invalid illustrative shaft parameters')
    I=math.pi*shaft_d**4/64
    M=react_midspan(force_n)['maximum_shaft_bending_nmm']
    return {'nominal_shaft_d_mm':shaft_d,'assumed_E_n_per_mm2':E_n_mm2,
            'model_second_moment_mm4':I,
            'illustrative_midspan_deflection_mm':force_n*SUPPORT_SPAN**3/(48*E_n_mm2*I),
            'illustrative_max_bending_stress_n_mm2':32*M/(math.pi*shaft_d**3),
            'validated_material_property':False,'qualified_fatigue_design':False}

def plate_blank(z,upper=False):
    # Base and bridge are separate FDM *bench geometry*. No robot bolt pattern.
    base=cq.Workplane('XY').box(56,112,7,centered=(True,True,False)).translate((0,-31.35,z))
    for y in (0.0,-C):
        # Supported bearing pockets. Low pocket open top; high pocket open bottom.
        boss_z=36 if upper else 7
        boss=(cq.Workplane('XY').center(0,y).circle(11.0)
              .extrude(7).translate((0,0,boss_z)))
        base=base.union(boss)
        base=base.cut(cq.Workplane('XY').center(0,y).circle(2.7).extrude(16).translate((0,0,35 if upper else -1)))
        pocket_z=36 if upper else 9
        base=base.cut(cq.Workplane('XY').center(0,y).circle(SEAT_D/2)
                      .extrude(5).translate((0,0,pocket_z)))
    for x,y in POSTS:
        base=base.cut(cq.Workplane('XY').center(x,y).circle(1.7).extrude(10).translate((0,0,z-1)))
    return base

def bearing_envelope():
    return cq.Workplane('XY').circle(8).circle(2.5).extrude(5)

def shaft_envelope():
    # Real motor shaft interfaces and pulley hubs unknown. NON-LOAD-RATED DUMMY.
    return cq.Workplane('XY').circle(2.5).extrude(46).translate((0,0,2))

def post_envelope():
    return cq.Workplane('XY').circle(4).circle(1.7).extrude(36).translate((0,0,7))

def wheel_smooth(od,id_d):
    return cq.Workplane('XY').circle(od/2).circle(id_d/2).extrude(6).translate((0,0,22))

def hub_datum():
    # This cylinder floats inside 20.4mm ID reference ring: **NO TORQUE PATH**.
    return cq.Workplane('XY').circle(10.0).circle(2.7).extrude(6).translate((0,0,22))

def assembly():
    models={'BENCH_DUAL625_LOWER_BASE':(plate_blank(0), (0,0,0)),
            'BENCH_DUAL625_UPPER_BRIDGE':(plate_blank(43,True),(0,0,0))}
    for j,(x,y) in enumerate(POSTS,1):
        models[f'POST_DUMMY_{j}']=(post_envelope(),(x,y,0))
    for axis,y in [('YAW',0.0),('DRIVE',-C)]:
        models[f'{axis}_SHAFT_DUMMY']=(shaft_envelope(),(0,y,0))
        for label,z in [('LOW',9.0),('HIGH',36.0)]:
            models[f'{axis}_{label}_625_OUTER_ENVELOPE']=(bearing_envelope(),(0,y,z))
    models['YAW_60T_SMOOTH_OD_NO_TEETH']=(wheel_smooth(LARGE_OD,20.4),(0,0,0))
    models['DRIVE_20T_SMOOTH_OD_NO_TEETH']=(wheel_smooth(SMALL_OD,5.2),(0,-C,0))
    models['YAW_FLOATING_DATUM_NOT_COUPLER']=(hub_datum(),(0,0,0))
    return models

def collision_audit(models):
    # CAD clearance only checks that fixed supports do not intersect rotating smooth
    # wheel *schematics*. Bearings/shafts have intentional nesting/contact and are
    # not interpreted as collision-free mechanical engineering.
    keys=['BENCH_DUAL625_LOWER_BASE','BENCH_DUAL625_UPPER_BRIDGE']+[f'POST_DUMMY_{j}' for j in range(1,5)]
    checks=[]
    for moving in ['YAW_60T_SMOOTH_OD_NO_TEETH','DRIVE_20T_SMOOTH_OD_NO_TEETH']:
        part,xyz=models[moving];p=part.translate(xyz)
        for fixed in keys:
            shell,offset=models[fixed]
            try:
                overlap=p.intersect(shell.translate(offset)).val().Volume()
            except Exception as exc:
                raise GateError(f'CAD Boolean failed for {moving}/{fixed}: {exc}')
            if overlap>1e-5:raise GateError(f'Smooth reference wheel intersects {fixed}: {overlap:.5f}mm3')
            checks.append({'moving':moving,'fixed':fixed,'intersection_mm3':round(overlap,9)})
    return checks

def build(out=None):
    upstream=source_gate()
    out=Path(out or ROOT/'output');out.mkdir(parents=True,exist_ok=True)
    models=assembly();coll=collision_audit(models)
    scene=trimesh.Scene()
    for name,(part,xyz) in models.items():
        if len(part.solids().vals())!=1 or part.val().Volume()<=0:
            raise GateError(f'Invalid BRep solid: {name}')
        transformed=part.translate(xyz)
        cq.exporters.export(transformed,str(out/(name+'.step')))
        cq.exporters.export(transformed,str(out/(name+'.stl')),tolerance=.04,angularTolerance=.16)
        mesh=trimesh.load_mesh(str(out/(name+'.stl')),process=False)
        scene.add_geometry(mesh,geom_name=name,node_name=name)
    (out/'BENCH_DUAL_625_15_NODE_NOT_FOR_ROBOT.glb').write_bytes(scene.export(file_type='glb'))
    cases=[]
    for upstream_case in upstream['force_cases']:
        F=upstream_case['motor_pulley_radial_n_screen']
        middle=react_midspan(F)
        overhung=react_overhung(F)
        cases.append({'motor':upstream_case['motor'],'torque_kind':upstream_case['torque_case'],
                      'assumed_slack_n':upstream_case['slack_tension_n_assumed'],
                      'midspan_bearing_loads_n':[middle['lower_bearing_n'],middle['upper_bearing_n']],
                      'midspan_max_bearing_n':max(middle['lower_bearing_n'],middle['upper_bearing_n']),
                      'overhang_near_bearing_n':overhung['near_bearing_n'],
                      'overhang_far_signed_bearing_n':overhung['far_bearing_signed_n'],
                      'midspan_bending_nm':middle['maximum_shaft_bending_nmm']/1000,
                      'overhang_bending_nm':overhung['maximum_shaft_bending_nmm']/1000,
                      'most_loaded_bearing_reduction_pct':100*(1-middle['lower_bearing_n']/overhung['near_bearing_n']),
                      'illustrative_shaft':shaft_model_what_if(F),
                      'not_measured_or_qualified':True})
    focus=next(c for c in cases if c['motor']=='XC330-T288-T' and c['torque_kind']=='estimated_disclosure' and c['assumed_slack_n']==10)
    result={'revision':'CANO R1-V2 REV Y — dual 625 unpowered support layout',
        'intent':'BENCH_ONLY / TWO_SUPPORT_FREE_BODY_SCREEN / NO_ROBOT_POWER',
        'original_sources_sha256':{'RevX_zip':SHA_X,'RevC_45_mesh_glb':SHA_C},
        'upstream_force_cases_used':len(cases),'center_distance_mm':C,
        'bearing_layout':{'family_reference':'SKF 625-2RS1','nominal_d_ID_OD_W_mm':[5,16,5],
            'model_seat_diameter_mm':SEAT_D,'unmeasured_model_radial_fit_each_side_mm':0.1,
            'lower_bearing_center_z_mm':LOWER_BEARING_Z,'upper_bearing_center_z_mm':UPPER_BEARING_Z,
            'nominal_belt_force_plane_z_mm':BELT_CENTER_Z,
            'support_spacing_mm':SUPPORT_SPAN,'force_plane_at_midspan':True,
            'independent_motor_and_yaw_shaft_dummy_supports':True,
            'nominal_skf_625_2rs1_static_C0_n':SKF_625_2RS1_STATIC_N,
            'nominal_skf_625_2rs1_dynamic_C_n':SKF_625_2RS1_DYNAMIC_N,
            'bearing_rating_source':SKF_PAGE,
            'NOT_verified_bearing_load_life':True,'bearing_fit_measured':False,
            'axial_retention_or_preload_mechanism':False,'material_and_housing_fatigue_test':False},
        'source_belt_load_handbook':HANDBOOK,
        'cad':{'mockup_BRep_solids':len(models),'mesh_nodes':len(scene.geometry),
               'wheel_vs_frame_boolean_comparisons':len(coll),'wheel_vs_frame_boolean_tests':coll,
               'real_GT2_teeth':False,'real_motor_coupler':False,'real_yaw_positive_torque_hub':False,
               'real_bearing_fit_or_fastener_clamping':False,'real_robot_mounting_interface':False},
        'focus_case_xc330_disclosed_0_184_nm_plus_10n_slack':focus,
        'force_cases':cases,
        'mechanical_release':'NO_GO','physical_robot_release':'NO_GO','robot_energization_authorized':False,
        'manufacture_as_load_bearing_robot_components':False,
        'bench_rig_power_allowed':False,
        'unresolved':['OEM motor spline/horn CAD and true coupling','GT2 involute/tooth profile verified CAD and purchased matched belt',
           'positive torque path from yaw pulley to supported yaw spindle','independent dual-shaft bearing fit and measured axial retention',
           'housing fastening and 3D printed strength/creep','actual belt pretension, runout, and tooth skipping',
           'full moving robot CAD belt cable clearance','continuous motor torque thermal qualification',
           'independent power loss pitch fall arrest and dual-channel E-stop',
           'physical measurement and fatigue test']}
    (out/'REV_Y_DUAL625_LOAD_GATE.json').write_text(json.dumps(result,indent=2,ensure_ascii=False,sort_keys=True)+'\n',encoding='utf-8')
    return result

if __name__=='__main__':
    result=build()
    focus=result['focus_case_xc330_disclosed_0_184_nm_plus_10n_slack']
    print(json.dumps({'CAD_solids':result['cad']['mockup_BRep_solids'],
          'checks':result['cad']['wheel_vs_frame_boolean_comparisons'],
          'new_max_reaction_n':focus['midspan_max_bearing_n'],
          'old_near_reaction_n':focus['overhang_near_bearing_n'],
          'new_reduction_pct':focus['most_loaded_bearing_reduction_pct'],
          'release':result['physical_robot_release']},indent=2))