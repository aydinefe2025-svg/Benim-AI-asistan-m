#!/usr/bin/env python3
"""Rev H: geometry-grounded *sensitivity*, not approved physical mass or motor sizing.
Source is Rev C GLB. Numeric density scenarios are explicit assumptions, not measurements.
Loads and pins have provisional grouping and origin; no fabricated test results.
"""
import csv,hashlib,json,math,sys
from pathlib import Path
import numpy as np
import trimesh
EXPECTED_SHA='d0eb9c255882fe97af54f26f7ee1332b4c80236e55fa7cf685ef0e7d0cbb0b1d'
EXPECTED_N=45
G=9.80665
PIVOTS={'shoulder':'pin_shoulder','elbow':'pin_elbow','wrist':'pin_wrist'}
NONPHYSICAL={'gearmotor_5139_conservative_envelope','M3_nut_smooth_proxy','coupler_smooth_bore','lead_screw_unthreaded_proxy'}

def classify(n):
    if n in NONPHYSICAL:return 'EXCLUDE_REFERENCE_PROXY'
    if 'MEASURE_BEFORE_FAB' in n:return 'EXCLUDE_UNMEASURED_SHIM'
    if n in ('base','yaw','pin_shoulder'):return 'FIXED_OR_YAW'
    if n.startswith('upper_') or n=='upper' or n=='pin_elbow':return 'UPPER_PROVISIONAL'
    if n.startswith('forearm_') or n=='forearm' or n=='pin_wrist':return 'FOREARM_PROVISIONAL'
    if n.startswith('wrist_') or n=='wrist':return 'WRIST_PROVISIONAL'
    if n in ('gripper','gripper_moving_jaw','pin_gripper','guide_rod_left','guide_rod_right','nut_keeper_cap','removable_right_shaft_collar_bore','thrust_washer_lower','thrust_washer_upper'):
        return 'WRIST_PROVISIONAL'
    raise ValueError(f'unclassified CAD node: {n}')

def metal_assumed(n):
    return n.startswith('pin_') or 'bolt' in n or '_nut_' in n or 'shaft_collar' in n or 'washer' in n or n=='guide_rod_left' or n=='guide_rod_right'

def load_and_screen(path,polymer_density=1.25,metal_density=7.85):
    if not (0<polymer_density<20 and 0<metal_density<30 and math.isfinite(polymer_density) and math.isfinite(metal_density)):
        raise ValueError('density assumptions invalid')
    path=Path(path)
    sha=hashlib.sha256(path.read_bytes()).hexdigest()
    if sha!=EXPECTED_SHA:raise ValueError('Rev C GLB hash mismatch')
    scene=trimesh.load(str(path),force='scene',process=False)
    nodes=list(scene.graph.nodes_geometry)
    if len(nodes)!=EXPECTED_N or len(set(nodes))!=EXPECTED_N:raise ValueError('node count/duplicate failure')
    data=[]
    for n in nodes:
        T,name=scene.graph[n]
        m=scene.geometry[name].copy()
        if np.linalg.det(T[:3,:3])<=0 or not np.isfinite(T).all():raise ValueError('invalid transform')
        m.apply_transform(T)
        if not (m.is_watertight and m.is_winding_consistent and math.isfinite(m.volume) and m.volume>0):raise ValueError('bad mesh')
        c=np.asarray(m.center_mass)
        if not np.isfinite(c).all():raise ValueError('invalid centroid')
        group=classify(n)
        rho=metal_density if metal_assumed(n) else polymer_density
        mass=0.0 if group.startswith('EXCLUDE_') else m.volume*rho/1000.0 # mm3 * g/cm3 / 1000 = g
        data.append({'name':n,'group':group,'material_assumption':'METAL_UNVERIFIED' if metal_assumed(n) else 'POLYMER_UNVERIFIED',
                     'volume_mm3':float(m.volume),'centroid_mm':c.tolist(),'assumed_density_g_cm3':rho,'scenario_mass_g':mass})
    indexed={d['name']:d for d in data}
    pivots={k:np.asarray(indexed[n]['centroid_mm']) for k,n in PIVOTS.items()}
    # Full 3D lever norm gives |torque about any chosen pitch axis| <= m*g*r,
    # but only if inferred axes and group hierarchy are correct.
    chains={'shoulder':{'UPPER_PROVISIONAL','FOREARM_PROVISIONAL','WRIST_PROVISIONAL'},
            'elbow':{'FOREARM_PROVISIONAL','WRIST_PROVISIONAL'},'wrist':{'WRIST_PROVISIONAL'}}
    joints={}
    for joint,groups in chains.items():
        parts=[d for d in data if d['group'] in groups]
        contributions=[{'node':d['name'],'mass_g':d['scenario_mass_g'],'lever_mm':float(np.linalg.norm(np.array(d['centroid_mm'])-pivots[joint])),
                        'scenario_gravity_upper_Nm':G*(d['scenario_mass_g']/1000)*float(np.linalg.norm(np.array(d['centroid_mm'])-pivots[joint]))/1000} for d in parts]
        joints[joint]={'illustrative_gravity_bound_Nm':sum(x['scenario_gravity_upper_Nm'] for x in contributions),
                       'moving_assumed_mass_g':sum(d['scenario_mass_g'] for d in parts),'provisional_pivot_xyz_mm':pivots[joint].tolist(),
                       'contributions':contributions}
    groups={g:{'count':sum(d['group']==g for d in data),'scenario_mass_g':sum(d['scenario_mass_g'] for d in data if d['group']==g)} for g in sorted(set(d['group'] for d in data))}
    return {'source_glb_sha256':sha,'actual_mesh_nodes_checked':len(data),'classification':'REAL_CAD_GEOMETRY_WITH_ASSUMED_MATERIAL_AND_JOINT_GROUPS',
            'scenario_only':True,'hardware_release':'NO_GO','density_scenarios_g_cm3':{'polymer':polymer_density,'metal':metal_density},
            'pivots_inferred_from_pin_mesh_centroid_NOT_CONFIRMED_AXIS':True,
            'gravity_only_no_dynamics_or_friction':True,'no_real_motors_counterbalance_brake_estop_certified':True,
            'moving_groups_provisional_not_physical_BOM':True,'group_summary':groups,'joints':joints,'parts':sorted(data,key=lambda x:x['name'])}

def report(r,out):
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    (out/'scenario.json').write_text(json.dumps(r,indent=2,ensure_ascii=False)+'\n')
    with (out/'parts_sensitivity.csv').open('w',newline='') as f:
        w=csv.writer(f);w.writerow(['name','group','volume_mm3','assumed_density_g_cm3','scenario_mass_g','centroid_x_mm','centroid_y_mm','centroid_z_mm'])
        for x in r['parts']:w.writerow([x['name'],x['group'],x['volume_mm3'],x['assumed_density_g_cm3'],x['scenario_mass_g'],*x['centroid_mm']])
    with (out/'joint_sensitivity.csv').open('w',newline='') as f:
        w=csv.writer(f);w.writerow(['joint','gravity_only_scenario_upper_Nm','assumed_moving_mass_g'])
        for k,v in r['joints'].items():w.writerow([k,v['illustrative_gravity_bound_Nm'],v['moving_assumed_mass_g']])

if __name__=='__main__':
    if len(sys.argv)!=3:raise SystemExit('usage: revH_screen.py verified_glb_path output_directory')
    r=load_and_screen(sys.argv[1]);report(r,sys.argv[2]);print(json.dumps({'hardware_release':r['hardware_release'],'group_summary':r['group_summary'],'joints':{k:{key:v[key] for key in ('illustrative_gravity_bound_Nm','moving_assumed_mass_g')} for k,v in r['joints'].items()}},indent=2))