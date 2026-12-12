#!/usr/bin/env python3
"""CANO R1-V2 Rev M: rigorously conservative ground-plane gate for a declared
provisional planar rigid kinematic model. NOT a real robot motion authorization.

Coordinates and grouping match Rev L and are not measured on an assembled robot.
All model vertices are source SHA checked. Yaw about Z preserves height.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import math
from pathlib import Path
import numpy as np
import trimesh
from scipy.spatial import ConvexHull
from revH_screen import classify, EXPECTED_SHA

PIVOTS_XZ_MM = np.array([[0., 70.], [41.04241711759925, 182.76311445827573],
                         [139.52315278132368, 200.1279261754317]], dtype=float)
GROUPS = {'FIXED_OR_YAW':0, 'UPPER_PROVISIONAL':1,
          'FOREARM_PROVISIONAL':2, 'WRIST_PROVISIONAL':3}
OLD_LIMITS_DEG = {'yaw':[-120., 120.], 'shoulder':[-25., 100.],
                  'elbow':[-145.,0.], 'wrist':[-90.,90.]}
PROPOSED_LIMITS_DEG = {'yaw':[-120.,120.], 'shoulder':[-25.,32.],
                        'elbow':[-145.,0.], 'wrist':[-90.,90.]}


def load_hulls(glb):
    path=Path(glb)
    if not path.is_file():raise ValueError('source geometry is missing')
    if hashlib.sha256(path.read_bytes()).hexdigest()!=EXPECTED_SHA:
        raise ValueError('Rev C GLB source SHA mismatch')
    scene=trimesh.load(str(path),force='scene',process=False)
    names=list(scene.graph.nodes_geometry)
    if len(names)!=45 or len(set(names))!=45:
        raise ValueError('Expected 45 unique CAD geometry nodes')
    groups={0:[],1:[],2:[],3:[]}
    excluded=[]
    base=None
    for name in names:
        kind=classify(name)
        T,geom=scene.graph[name]
        mesh=scene.geometry[geom]
        if not np.isfinite(T).all() or not mesh.is_watertight or mesh.volume<=0:
            raise ValueError('Invalid source solid '+name)
        pts=trimesh.transform_points(mesh.vertices,T)
        if kind.startswith('EXCLUDE_'):
            excluded.append(name);continue
        if name=='base':
            base=pts;continue
        groups[GROUPS[kind]].append(pts)
    if base is None or len(excluded)!=10:
        raise ValueError('Bad CAD class inventory')
    hulls={}
    for k,v in groups.items():
        all_pts=np.concatenate(v,axis=0)
        proj=all_pts[:,[0,2]]
        hulls[k]=proj[ConvexHull(proj).vertices]
    return {'hulls':hulls,'yaw_min_z_mm':float(hulls[0][:,1].min()),
            'base_min_z_mm':float(base[:,2].min()),
            'excluded_count':len(excluded),'source_hash':EXPECTED_SHA,
            'original_mesh_count':len(names)}


def segment_minimum(dx,dz,angle_range_deg):
    """Exact global minimum of dz*cos(a)-dx*sin(a) over the given closed arc."""
    lo,hi=map(float,angle_range_deg)
    if not np.isfinite([dx,dz,lo,hi]).all() or lo>hi:
        raise ValueError('Invalid segment/arcs')
    if hi-lo>=360.:return -math.hypot(dx,dz)
    a,b=math.radians(lo),math.radians(hi)
    phi=math.atan2(-dx,dz)
    ts=[a,b]
    for n in range(-4,5):
        c=phi+math.pi+2*math.pi*n
        if a<=c<=b:ts.append(c)
    return float(min(dz*math.cos(t)-dx*math.sin(t) for t in ts))


def compose_bounds(s,e,w):
    if any(len(x)!=2 or not np.isfinite(x).all() or x[0]>x[1] for x in (s,e,w)):
        raise ValueError('Invalid angle bounds')
    return ((s[0],s[1]),(s[0]+e[0],s[1]+e[1]),
            (s[0]+e[0]+w[0],s[1]+e[1]+w[1]))


def lower_bound_link(k, hull, limits):
    """Conservative bound across ALL angle triples and ALL vertices.
    Each cumulative angle is bounded separately: ignores correlations, so
    the returned bound can be lower than actual minimum, NEVER higher.
    This is a genuine whole-domain mathematical lower bound conditional
    on source-to-link rigid transforms, axes and classification being correct.
    """
    s=limits['shoulder'];e=limits['elbow'];w=limits['wrist']
    arcs=compose_bounds(s,e,w)
    p1,p2,p3=PIVOTS_XZ_MM
    out=[]
    for x,z in hull:
        if k==1:terms=[(x-p1[0],z-p1[1],arcs[0])]
        elif k==2:terms=[(p2[0]-p1[0],p2[1]-p1[1],arcs[0]),
                         (x-p2[0],z-p2[1],arcs[1])]
        elif k==3:terms=[(p2[0]-p1[0],p2[1]-p1[1],arcs[0]),
                         (p3[0]-p2[0],p3[1]-p2[1],arcs[1]),
                         (x-p3[0],z-p3[1],arcs[2])]
        else:raise ValueError('bad group')
        out.append(p1[1]+sum(segment_minimum(dx,dz,r) for dx,dz,r in terms))
    return float(min(out))


def exact_pose_height(k,hull,q_degrees):
    """Exact mesh height minimum in this planar rigid-chain pose; hull vertices suffice."""
    if len(q_degrees)!=3 or not np.isfinite(q_degrees).all():raise ValueError('bad pose')
    pts=np.asarray(hull,dtype=float).copy()
    for j in range(k,0,-1):
        a=math.radians(float(q_degrees[j-1]));c,ss=math.cos(a),math.sin(a)
        px,pz=PIVOTS_XZ_MM[j-1]
        dx,dz=pts[:,0]-px,pts[:,1]-pz
        pts=np.column_stack([px+c*dx+ss*dz, pz-ss*dx+c*dz])
    return float(pts[:,1].min())


def check_limits(glb,limits=None,require_clearance_mm=10.):
    if limits is None:limits=PROPOSED_LIMITS_DEG
    if set(limits)!=set(PROPOSED_LIMITS_DEG):raise ValueError('Missing/extra joints')
    for name,b in limits.items():
        if len(b)!=2 or not np.isfinite(b).all() or b[0]>b[1]:raise ValueError('bad joint limits '+name)
        lo,hi=OLD_LIMITS_DEG[name]
        if b[0]<lo or b[1]>hi:raise ValueError('proposed domain exceeds legacy definition '+name)
    if not math.isfinite(require_clearance_mm) or require_clearance_mm<0:
        raise ValueError('Invalid required clearance')
    g=load_hulls(glb)
    bnds={'yaw':g['yaw_min_z_mm']}
    for i,name in ((1,'upper'),(2,'forearm'),(3,'wrist')):
        bnds[name]=lower_bound_link(i,g['hulls'][i],limits)
    lower=min(bnds.values())
    return {'source_glb_sha256':EXPECTED_SHA,'model_type':'PROVISIONAL_RIGID_PLANAR_YAW_PITCH_CHAIN',
            'limits_deg':limits,'per_link_whole_domain_lower_z_mm':bnds,
            'mathematical_model_ground_lower_z_mm':lower,
            'ground_clearance_requirement_mm':require_clearance_mm,
            'mathematical_ground_gate': 'PASS' if lower>=require_clearance_mm else 'FAIL',
            'physical_movement_release':'NO_GO',
            'missing':['actual joint axis metrology','true link ancestry','servo horn/bearings','flexible cables',
                       'self-collision and actual floor table verification','brakes and E-stop','calibrated hardware end stops']}


def known_original_failure(glb):
    g=load_hulls(glb)
    q=(100.,0.,0.)
    values={name:exact_pose_height(i,g['hulls'][i],q) for i,name in ((1,'upper'),(2,'forearm'),(3,'wrist'))}
    return {'legacy_pose_deg':{'yaw':0.,'shoulder':100.,'elbow':0.,'wrist':0.},
            'per_link_pose_lowest_z_mm':values,
            'lowest_moving_link_mm':min(values.values()),
            'legacy_domain_floor_violation':min(values.values())<0}


def run(glb, out):
    result=check_limits(glb)
    result['legacy_failure_witness']=known_original_failure(glb)
    result['legacy_limits_deg']=OLD_LIMITS_DEG
    result['model_pass_does_not_authorize_hardware']=True
    result['NO_MOTION_COMMANDS_GENERATED']=True
    Path(out).write_text(json.dumps(result,ensure_ascii=False,sort_keys=True,indent=2)+'\n',encoding='utf-8')
    return result

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('glb');p.add_argument('--out',default='REV_M_GROUND_GATE.json')
    a=p.parse_args();r=run(a.glb,a.out)
    print(json.dumps({'model_ground_gate':r['mathematical_ground_gate'],
                      'lower_z_mm':r['mathematical_model_ground_lower_z_mm'],
                      'legacy_witness_mm':r['legacy_failure_witness']['lowest_moving_link_mm'],
                      'physical_release':r['physical_movement_release']},indent=2))