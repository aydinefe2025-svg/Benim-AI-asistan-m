#!/usr/bin/env python3
"""R1-V2 Rev L: assumption-labelled 4-axis load model from authenticated Rev C solids.

No manufacturer continuous-torque certificate or mechanical safety claim. No output
from this module can authorize fabrication or power. No motion controller exists here.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import math
from pathlib import Path
import numpy as np
import trimesh
from revH_screen import EXPECTED_SHA, G, classify, metal_assumed

DENSITY = {'polymer': 1.25, 'metal': 7.85}  # g/cm^3, NOT measured
SERVO_BOX_MM = (20., 26., 34.)  # orientation hypothesis; official outer dims 20x34x26
PIVOTS_MM = np.array([[0., 0., 45.], [0., 16.5, 70.],
                      [41.04241711759925,14.5,182.76311445827573],
                      [139.52315278132368,14.5,200.1279261754317]])
GRIP_PAYLOAD_POINT_MM = np.array([232., 0., 214.])  # test hypothesis, not approved COM
LINKS = ('yaw', 'upper', 'forearm', 'wrist')
GROUP2LINK = {'FIXED_OR_YAW': 'yaw', 'UPPER_PROVISIONAL': 'upper',
              'FOREARM_PROVISIONAL': 'forearm', 'WRIST_PROVISIONAL': 'wrist'}
AXES_REST = (np.array([0., 0., 1.]), np.array([0., 1., 0.]),
             np.array([0., 1., 0.]), np.array([0., 1., 0.]))

def rot_z(x):
    c,s = math.cos(float(x)), math.sin(float(x))
    return np.array([[c,-s,0],[s,c,0],[0,0,1]], dtype=float)

def rot_y(x):
    c,s = math.cos(float(x)), math.sin(float(x))
    return np.array([[c,0,s],[0,1,0],[-s,0,c]],dtype=float)

def validate_positive(x,label):
    if not isinstance(x,(int,float)) or isinstance(x,bool) or not math.isfinite(x) or x<0:
        raise ValueError(f'Invalid {label}')
    return float(x)

def mesh_component(mesh, rho_g_cm3, name):
    if not mesh.is_watertight or not mesh.is_winding_consistent or mesh.volume<=0:
        raise ValueError(f'Invalid CAD solid: {name}')
    vol=float(mesh.volume)
    mass=vol*rho_g_cm3/1e6  # mm3*g/cm3 /1e6 = kg
    c=np.asarray(mesh.center_mass,dtype=float)/1000.
    I=np.asarray(mesh.moment_inertia,dtype=float)*rho_g_cm3/1000. * 1e-9
    if not np.isfinite(I).all() or np.linalg.eigvalsh((I+I.T)/2).min() < -1e-10:
        raise ValueError(f'Invalid inertia tensor: {name}')
    return {'mass_kg':mass,'center_m':c,'I_com_kg_m2':(I+I.T)*.5,'name':name,'volume_mm3':vol}

def point_component(mass_kg,loc_m,name,box_dims_mm=None):
    loc=np.asarray(loc_m,float)
    if loc.shape!=(3,) or not np.isfinite(loc).all():raise ValueError('Nonfinite location')
    if not (mass_kg>0 and math.isfinite(mass_kg)):raise ValueError('Invalid mass')
    I=np.zeros((3,3))
    if box_dims_mm is not None:
        d=np.asarray(box_dims_mm,float)/1000.
        if d.shape!=(3,) or not np.isfinite(d).all() or np.min(d)<=0:raise ValueError('Invalid box dims')
        I=np.diag(mass_kg/12.*np.array([d[1]**2+d[2]**2,d[0]**2+d[2]**2,d[0]**2+d[1]**2]))
    return {'mass_kg':mass_kg,'center_m':loc,'I_com_kg_m2':I,'name':name}

def combine(parts,name):
    if not parts: raise ValueError('Missing group')
    m=sum(p['mass_kg'] for p in parts)
    c=sum((p['mass_kg']*p['center_m'] for p in parts),start=np.zeros(3))/m
    I=sum((p['I_com_kg_m2'] + p['mass_kg']*((np.dot(p['center_m']-c,p['center_m']-c)*np.eye(3))-np.outer(p['center_m']-c,p['center_m']-c)) for p in parts),start=np.zeros((3,3)))
    return {'link':name,'mass_kg':m,'center_rest_m':c,'I_center_kg_m2':(I+I.T)*.5,'parts':[p['name'] for p in parts]}

def build_model(glb,servo_mass_g=0.,payload_g=0.,polymer_density_g_cm3=1.25,metal_density_g_cm3=7.85,motor_y_offsets_mm=None):
    servo_mass_g=validate_positive(servo_mass_g,'servo mass')
    payload_g=validate_positive(payload_g,'payload')
    for rho in (polymer_density_g_cm3,metal_density_g_cm3):
        if rho<=0 or rho>30:raise ValueError('Invalid density hypothesis')
    p=Path(glb)
    if hashlib.sha256(p.read_bytes()).hexdigest()!=EXPECTED_SHA:raise ValueError('Source CAD hash mismatch')
    scene=trimesh.load(str(p),force='scene',process=False)
    nodes=list(scene.graph.nodes_geometry)
    if len(nodes)!=45 or len(set(nodes))!=45:raise ValueError('45 node invariant violated')
    buckets={x:[] for x in LINKS}
    fixed=[];excluded=[]
    for node in nodes:
        T,geom=scene.graph[node]
        if not np.isfinite(T).all() or np.linalg.det(T[:3,:3])<=0: raise ValueError('Bad transform')
        m=scene.geometry[geom].copy();m.apply_transform(T)
        g=classify(node)
        if g.startswith('EXCLUDE_'):
            excluded.append(node);continue
        rho=metal_density_g_cm3 if metal_assumed(node) else polymer_density_g_cm3
        comp=mesh_component(m,rho,node)
        if node=='base': fixed.append(comp);continue
        buckets[GROUP2LINK[g]].append(comp)
    if len(excluded)!=10 or len(fixed)!=1 or sum(map(len,buckets.values()))!=34:
        raise ValueError('Unexpected part inventory')
    servos=[]
    if motor_y_offsets_mm is not None:
        if not isinstance(motor_y_offsets_mm,(dict,)) or set(motor_y_offsets_mm) != {'shoulder','elbow','wrist'}:
            raise ValueError('Invalid outboard offsets')
        if not all(math.isfinite(v) and abs(v)<=100 for v in motor_y_offsets_mm.values()):
            raise ValueError('Invalid outboard offset value')
    if servo_mass_g>0:
        for i in range(4):
            target=('base','yaw','upper','forearm')[i]
            ctr=PIVOTS_MM[i].copy()
            if motor_y_offsets_mm is not None and i>0:
                ctr[1] += motor_y_offsets_mm[('shoulder','elbow','wrist')[i-1]]
            c=point_component(servo_mass_g/1000.,ctr/1000.,f'servo_{i}_{target}',SERVO_BOX_MM)
            servos.append({'name':c['name'],'assumed_parent':target,'mass_kg':c['mass_kg']})
            if target=='base':fixed.append(c)
            else:buckets[target].append(c)
    if payload_g>0:
        buckets['wrist'].append(point_component(payload_g/1000.,GRIP_PAYLOAD_POINT_MM/1000.,'payload_assumed_point'))
    bodies=[combine(buckets[g],g) for g in LINKS]
    total=sum(sum(p['mass_kg'] for p in buckets[g]) for g in LINKS)+sum(p['mass_kg'] for p in fixed)
    return {'source_hash':EXPECTED_SHA,'pivots_rest_m':PIVOTS_MM/1000.,'bodies':bodies,
            'mass_kg_total_scenario':total,'servo_mass_g_each':servo_mass_g,'servo_count':4 if servo_mass_g>0 else 0,
            'payload_g':payload_g,'fixed':fixed,'excluded':sorted(excluded),'servo_parent_scoping':servos, 'motor_y_offsets_mm':motor_y_offsets_mm,
            'assumptions':'Material density, 4 axes, servo box orientation and links UNMEASURED. Geometry real. No brake, payload rigging, wiring, friction, FEA, fatigue, certified motor.'}

def frame(model,q):
    q=np.asarray(q,dtype=float)
    if q.shape!=(4,) or not np.isfinite(q).all(): raise ValueError('Four finite joint angles required')
    piv=np.asarray(model['pivots_rest_m'],float)
    R=[rot_z(q[0])]+[rot_y(x) for x in q[1:]]
    wpiv=[];centers=[];orient=[]
    for k in range(4):
        x=piv[k].copy()
        for j in range(k-1,-1,-1):x=piv[j]+R[j]@(x-piv[j])
        wpiv.append(x)
        body=model['bodies'][k]
        x=body['center_rest_m'].copy()
        for j in range(k,-1,-1):x=piv[j]+R[j]@(x-piv[j])
        centers.append(x)
        Q=np.eye(3)
        for j in range(k+1):Q=Q@R[j]
        orient.append(Q)
    axes=np.array([AXES_REST[0],R[0]@AXES_REST[1],R[0]@AXES_REST[2],R[0]@AXES_REST[3]])
    return np.array(wpiv),np.array(centers),orient,axes

def joint_properties(model,q):
    wpiv,centers,orient,axes=frame(model,q)
    M=np.zeros((4,4));grav=np.zeros(4)
    part_jacs=[]
    for k,b in enumerate(model['bodies']):
        Jv=np.zeros((3,4));Jw=np.zeros((3,4))
        for j in range(k+1):
            Jv[:,j]=np.cross(axes[j],centers[k]-wpiv[j])
            Jw[:,j]=axes[j]
        I=orient[k]@b['I_center_kg_m2']@orient[k].T
        M += b['mass_kg']*Jv.T@Jv + Jw.T@I@Jw
        grav += b['mass_kg']*G*Jv[2,:]
        part_jacs.append((Jv,Jw))
    return (M+M.T)*.5,grav,part_jacs

def coriolis(model,q,dq,h=2e-5):
    dq=np.asarray(dq,float)
    if dq.shape!=(4,) or not np.isfinite(dq).all():raise ValueError('Four finite speeds required')
    if np.count_nonzero(dq)==0:return np.zeros(4)
    dM=np.zeros((4,4,4))
    for j in range(4):
        e=np.zeros(4);e[j]=h
        dM[j]=(joint_properties(model,np.asarray(q)+e)[0]-joint_properties(model,np.asarray(q)-e)[0])/(2*h)
    # i,j,k: Christoffel symbols times dq_j dq_k.
    C=np.zeros(4)
    for i in range(4):
        for j in range(4):
            for k in range(4):
                C[i]+=.5*(dM[k,i,j]+dM[j,i,k]-dM[i,j,k])*dq[j]*dq[k]
    return C

def inverse_dynamics(model,q,dq,ddq):
    ddq=np.asarray(ddq,float)
    if ddq.shape!=(4,) or not np.isfinite(ddq).all():raise ValueError('Four finite accelerations required')
    M,gr,_=joint_properties(model,q)
    return M@ddq+coriolis(model,q,dq)+gr

def kinetic_energy(model,q,dq):
    M,_,_=joint_properties(model,q)
    return float(.5*np.asarray(dq)@M@np.asarray(dq))

def potential_energy(model,q):
    _,centers,_,_=frame(model,q)
    return float(sum(b['mass_kg']*G*centers[k,2] for k,b in enumerate(model['bodies'])))

def scan(model,n=256,seed=20261202):
    """Sample only model poses inside Rev M mathematical ground-safe range.
    No actuation or physical power approval is provided.
    """
    if not isinstance(n,int) or n<1 or n>50000:raise ValueError('Invalid sample count')
    rng=np.random.default_rng(seed)
    angle_lo=np.deg2rad([-120.,-25.,-145.,-90.])
    angle_hi=np.deg2rad([120.,32.,0.,90.])
    mx=np.zeros(4);mxg=np.zeros(4);worst=[None]*4
    for i in range(n):
        q=rng.uniform(angle_lo,angle_hi)
        dq=rng.uniform(-1.,1.,4)
        ddq=rng.uniform(-2.,2.,4)
        tau=inverse_dynamics(model,q,dq,ddq)
        _,gr,_=joint_properties(model,q)
        mxg=np.maximum(mxg,abs(gr))
        for j in range(4):
            if abs(tau[j])>mx[j]:
                mx[j]=abs(tau[j]);worst[j]={'i':i,'joint_q_deg':np.rad2deg(q).tolist(),'joint_torque_Nm':float(tau[j])}
    return {'sampled_max_abs_Nm':mx.tolist(),'sampled_max_abs_gravity_Nm':mxg.tolist(),
            'worst_cases':dict(zip(['yaw','shoulder','elbow','wrist'],worst)),
            'samples':n,'motion_limit_per_joint':{'speed_rad_s':1.,'acceleration_rad_s2':2.},
            'proven_upper_bound':False,'scope':'MODEL_WITH_ASSUMED_MASS_AXES', 'hardware_release':'NO_GO'}

def serialize_model(m):
    def enc(x):
        if isinstance(x,np.ndarray):return x.tolist()
        if isinstance(x,(np.floating,np.integer)):return x.item()
        raise TypeError(type(x))
    return json.loads(json.dumps(m,default=enc))

def run(glb,out,samples=128):
    result={'source_sha256':EXPECTED_SHA,'scenarios':[], 'hardware_approval':'NO_GO',
            'manufacturer_stall_torque_is_not_continuous_torque':True,
            'mass_target_g_legacy':149.536, 'not_certified_for_power_or_motion':True}
    models=[(0.,None),(18.,None),(23.,None),(18.,{'shoulder':27.5,'elbow':-29.,'wrist':-29.}),
            (23.,{'shoulder':27.5,'elbow':-29.,'wrist':-29.})]
    for servo_g,offset in models:
        for payload_g in (0.,10.,25.):
            model=build_model(glb,servo_g,payload_g,motor_y_offsets_mm=offset)
            sim=scan(model,samples,seed=20261202)
            result['scenarios'].append({'each_motor_g':servo_g,'payload_g':payload_g,
                 'motor_placement':'AXIS_CENTER_HYPOTHESIS' if offset is None else 'OUTBOARD_AABB_NEUTRAL_ONLY',
                 'mass_total_scenario_g':1000*model['mass_kg_total_scenario'],
                 'mass_excess_legacy_target_g':1000*model['mass_kg_total_scenario']-149.536,
                 'sample_only':sim,'provisional_link_mass_g':[1000*b['mass_kg'] for b in model['bodies']]})
    Path(out).write_text(json.dumps(result,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    return result

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('source_glb');parser.add_argument('--out',default='output/SCENARIOS.json')
    parser.add_argument('--samples',type=int,default=128)
    a=parser.parse_args();r=run(a.source_glb,a.out,a.samples)
    for s in r['scenarios']:
        print(f"motor={s['each_motor_g']:>4} g, payload={s['payload_g']:>4} g, layout={s['motor_placement']:28}, total={s['mass_total_scenario_g']:.3f} g, sampled torques={[round(v,5) for v in s['sample_only']['sampled_max_abs_Nm']]}")