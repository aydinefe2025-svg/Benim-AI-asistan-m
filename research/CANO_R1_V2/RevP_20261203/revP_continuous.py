#!/usr/bin/env python3
"""Rev P - conservative 1-DOF swept-triangle CAD separation for ADJACENT LINKS.

Actual source GLB node meshes are used, but link-to-joint classification and
axis location are still PROVISIONAL. Returned PASS is **model-only**.

For an interval [lo,hi] and moving mesh B rotating about a fixed axis, every
point of B moves at most rho*abs(hi-lo)/2 away from its position at midpoint,
where rho is maximum distance to the rotation axis. If all triangle pairs at
midpoint are separated by > rho*halfwidth + numerical guard, they cannot touch
for any angle inside the interval. The algorithm uses mesh BVH to check that
necessary condition, and splits intervals otherwise. UNKNOWN never means safe.
"""
from __future__ import annotations
import argparse,hashlib,heapq,json,math
from pathlib import Path
import numpy as np
from revO_adjacent_gate import load_source,broadphase,JOINT_SWEEPS
from revL_4dof import PIVOTS_MM
from revH_screen import EXPECTED_SHA
from triangle_geom import tri_tri_sq

# Numerical tolerance is not physical manufacturing clearance.
NUMERIC_GUARD_MM=0.0001
PART_LIMIT=1_000_000

class BVH:
    def __init__(self,mesh,leaf_size=6):
        self.tris=np.asarray(mesh.triangles,dtype=np.float64)
        self.lo=self.tris.min(axis=1)
        self.hi=self.tris.max(axis=1)
        self.center=(self.lo+self.hi)*0.5
        self.nodes=[]
        self.root=self._node(np.arange(len(self.tris)),leaf_size)
    def _node(self,ids,leaf):
        lo=self.lo[ids].min(axis=0);hi=self.hi[ids].max(axis=0)
        nid=len(self.nodes)
        self.nodes.append({'lo':lo,'hi':hi,'left':None,'right':None,'ids':None})
        if len(ids)<=leaf:
            self.nodes[nid]['ids']=ids
            return nid
        axis=int(np.argmax(hi-lo))
        ids=ids[np.argsort(self.center[ids,axis],kind='stable')]
        mid=len(ids)//2
        self.nodes[nid]['left']=self._node(ids[:mid],leaf)
        self.nodes[nid]['right']=self._node(ids[mid:],leaf)
        return nid

def rotation(axis,theta):
    c=math.cos(theta);s=math.sin(theta)
    return np.array([[c,-s,0.],[s,c,0.],[0.,0.,1.]]) if axis==0 else np.array([[c,0.,s],[0.,1.,0.],[-s,0.,c]])

def rotate_points(points,pivot,rot):return (points-pivot)@rot.T+pivot

def rotate_box(lo,hi,pivot,rot):
    center=(lo+hi)/2;extent=(hi-lo)/2
    newcenter=(center-pivot)@rot.T+pivot
    newextent=np.abs(rot)@extent
    return newcenter-newextent,newcenter+newextent

def box_sq(a,b,c,d):
    sep=np.maximum(np.maximum(c-b,a-d),0.0)
    return float(np.dot(sep,sep))

def radial_bound(lo,hi,pivot,axis):
    dims=(0,1) if axis==0 else (0,2)
    return math.hypot(*[max(abs(lo[k]-pivot[k]),abs(hi[k]-pivot[k])) for k in dims])

def bvh_swept_test(A,B,axis,pivot,mid,delta,max_triangle_tests=PART_LIMIT):
    """True iff all source triangle pairs are provably disjoint throughout arc.

    Uses each BVH node's radial bound, NOT the entire part radial bound.
    This is essential for joint holes: near-axis triangles move much less than
    the far end of a long arm. Every bounding calculation is conservative.
    """
    if not all(map(math.isfinite,[mid,delta])) or delta<0:
        raise ValueError('Invalid angle inputs')
    rot=rotation(axis,mid)
    triB=rotate_points(B.tris,pivot,rot)
    # Per-triangle swept AABB: tighter than a 6-triangle BVH leaf box.
    dims=(0,1) if axis==0 else (0,2)
    local_max=np.maximum(np.abs(B.lo[:,dims]-pivot[list(dims)]),np.abs(B.hi[:,dims]-pivot[list(dims)]))
    tri_rhos=np.sqrt(np.square(local_max).sum(axis=1))
    tlo=triB.min(axis=1);thi=triB.max(axis=1)
    for k in dims:
        tlo[:,k]-=tri_rhos*delta
        thi[:,k]+=tri_rhos*delta
    dynamic=[];rhos=[]
    for n in B.nodes:
        blo,bhi=rotate_box(n['lo'],n['hi'],pivot,rot)
        rho=radial_bound(n['lo'],n['hi'],pivot,axis)
        motion=rho*delta
        if axis==0:
            blo[:2]-=motion;bhi[:2]+=motion
        else:
            blo[[0,2]]-=motion;bhi[[0,2]]+=motion
        dynamic.append((blo,bhi));rhos.append(rho)
    stack=[(A.root,B.root)]
    checks=0;tri_checks=0
    while stack:
        ai,bi=stack.pop();checks+=1
        a=A.nodes[ai];b=B.nodes[bi]
        blo,bhi=dynamic[bi]
        if box_sq(a['lo'],a['hi'],blo,bhi)>NUMERIC_GUARD_MM**2:
            continue
        if a['ids'] is not None and b['ids'] is not None:
            for i in a['ids']:
                for j in b['ids']:
                    tri_checks+=1
                    if tri_checks>max_triangle_tests:return False,tri_checks,checks
                    if box_sq(A.lo[i],A.hi[i],tlo[j],thi[j])>NUMERIC_GUARD_MM**2:
                        continue
                    threshold=tri_rhos[j]*delta+NUMERIC_GUARD_MM
                    if tri_tri_sq(A.tris[i],triB[j])<=threshold*threshold:
                        return False,tri_checks,checks
        elif a['ids'] is None and (b['ids'] is not None or np.linalg.norm(a['hi']-a['lo'])>=np.linalg.norm(b['hi']-b['lo'])):
            stack.append((a['left'],bi));stack.append((a['right'],bi))
        else:
            stack.append((ai,b['left']));stack.append((ai,b['right']))
    return True,tri_checks,checks

def sweep_pair(mesh_a,mesh_b,axis,pivot,lo_deg,hi_deg,max_depth=18,max_boxes=20000):
    if not all(map(math.isfinite,[lo_deg,hi_deg])) or lo_deg>hi_deg or max_depth<1 or max_boxes<1:
        raise ValueError('Invalid angle/sweep arguments')
    A=BVH(mesh_a);B=BVH(mesh_b)
    pivot=np.asarray(pivot,dtype=float)
    rho=radial_bound(B.nodes[B.root]['lo'],B.nodes[B.root]['hi'],pivot,axis)
    lo,hi=math.radians(lo_deg),math.radians(hi_deg)
    stack=[(lo,hi,0)];seen=0;cleared=0;unresolved=0;tri_checks=0;bvh_checks=0
    witnesses=[]
    while stack:
        al,ah,depth=stack.pop()
        seen+=1
        if seen>max_boxes:
            unresolved+=1+len(stack)
            witnesses.append([math.degrees(al),math.degrees(ah),'BUDGET'])
            break
        mid=(al+ah)*0.5;delta=(ah-al)*0.5
        success,t,b=bvh_swept_test(A,B,axis,pivot,mid,delta)
        tri_checks+=t;bvh_checks+=b
        if success:
            cleared+=1;continue
        if depth>=max_depth:
            unresolved+=1
            if len(witnesses)<10:witnesses.append([math.degrees(al),math.degrees(ah),'DISTANCE_NOT_PROVEN'])
            continue
        stack.extend([(mid,ah,depth+1),(al,mid,depth+1)])
    return dict(whole_angle_model_proven_triangle_nonintersection=unresolved==0,
                checked_intervals=seen,cleared_intervals=cleared,unresolved_intervals=unresolved,
                triangle_distance_checks=tri_checks,bvh_tests=bvh_checks,max_depth=max_depth,
                angular_range_deg=[lo_deg,hi_deg],axis_index=axis,radial_bound_mm=rho,
                numerical_guard_mm=NUMERIC_GUARD_MM,
                witnesses=witnesses,
                physical_release='NO_GO')

def run(source,out,max_depth=18,max_boxes=20000):
    source=Path(source)
    if not source.is_file() or hashlib.sha256(source.read_bytes()).hexdigest()!=EXPECTED_SHA:
        raise ValueError('Original Rev C GLB source SHA mismatch')
    meshes=load_source(source)
    broad=broadphase(meshes)
    cases={}
    for a,b,axis,lo,hi in JOINT_SWEEPS:
        key=f'{a}--{b}'
        for cand in broad[key]['candidate_part_pairs']:
            aa,bb=cand['part_a'],cand['part_b']
            res=sweep_pair(meshes[a][aa],meshes[b][bb],axis,PIVOTS_MM[axis],lo,hi,max_depth,max_boxes)
            cases[f'{aa}__{bb}']=res
    report=dict(source_sha256=EXPECTED_SHA,method='INTERVAL_SWEPT_TRIANGLE_MIN_DISTANCE_LOWER_BOUND',
                joint_axes_provisional=True,mechanical_tolerances_included=False,
                analyzed_candidate_count=len(cases),results=cases,
                all_adjacent_candidate_pairs_proven=all(x['whole_angle_model_proven_triangle_nonintersection'] for x in cases.values()),
                physical_release='NO_GO',motor_drive_authorized=False)
    Path(out).write_text(json.dumps(report,indent=2,sort_keys=True)+'\n')
    return report

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('source');p.add_argument('--out',default='RevP_result.json');p.add_argument('--depth',type=int,default=18);p.add_argument('--boxes',type=int,default=20000)
    args=p.parse_args()
    r=run(args.source,args.out,args.depth,args.boxes)
    for k,v in r['results'].items():
        print(k, 'PASS' if v['whole_angle_model_proven_triangle_nonintersection'] else 'UNKNOWN',v['checked_intervals'],v['triangle_distance_checks'],v['witnesses'][:2])