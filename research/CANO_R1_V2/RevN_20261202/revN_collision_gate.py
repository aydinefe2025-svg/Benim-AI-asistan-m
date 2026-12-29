#!/usr/bin/env python3
"""Certified conservative link AABB *non-overlap* over angle intervals.

Only for the explicitly provisional rigid Rev L/M kinematic model and source CAD.
An unresolved AABB overlap is NOT evidence that triangle meshes intersect.
No physical motion, manufacturing or safety approval is produced.
"""
from __future__ import annotations
import argparse, hashlib, json, math
from pathlib import Path
import numpy as np
import trimesh
from revH_screen import EXPECTED_SHA, classify
from revL_4dof import PIVOTS_MM, rot_y, rot_z
from revM_ground_gate import PROPOSED_LIMITS_DEG, check_limits, lower_bound_link, load_hulls
from scipy.spatial import ConvexHull

NAMES=('base','yaw','upper','forearm','wrist')
GROUPS={'FIXED_OR_YAW':'yaw','UPPER_PROVISIONAL':'upper',
        'FOREARM_PROVISIONAL':'forearm','WRIST_PROVISIONAL':'wrist'}
INDEX={'yaw':0,'upper':1,'forearm':2,'wrist':3}
PAIRS=[('base','upper'),('base','forearm'),('base','wrist'),
       ('yaw','forearm'),('yaw','wrist'),('upper','wrist')]
JOINTS=('yaw','shoulder','elbow','wrist')


def load_inventory(path):
    p=Path(path)
    if not p.is_file() or hashlib.sha256(p.read_bytes()).hexdigest()!=EXPECTED_SHA:
        raise ValueError('Untrusted or missing Rev C source GLB')
    s=trimesh.load(str(p),force='scene',process=False)
    nodes=list(s.graph.nodes_geometry)
    if len(nodes)!=45 or len(set(nodes))!=45:raise ValueError('CAD inventory mismatch')
    bodies={n:[] for n in NAMES};perpart={n:{} for n in NAMES};seen=[];excluded=[]
    for n in nodes:
        T,g=s.graph[n]
        m=s.geometry[g]
        if not np.isfinite(T).all() or np.linalg.det(T[:3,:3])<=0 or not m.is_watertight or m.volume<=0:
            raise ValueError('Invalid CAD solid '+n)
        group=classify(n)
        if group.startswith('EXCLUDE_'):
            excluded.append(n);continue
        pts=trimesh.transform_points(m.vertices,T)
        if not np.isfinite(pts).all():raise ValueError('Invalid vertices '+n)
        k='base' if n=='base' else GROUPS[group]
        bodies[k].append(pts)
        perpart[k][n]=(pts.min(axis=0),pts.max(axis=0))
        seen.append(n)
    if len(excluded)!=10 or len(seen)!=35 or any(not bodies[n] for n in NAMES):
        raise ValueError('Unexpected CAD classification')
    boxes={n:(np.concatenate(bodies[n]).min(axis=0),np.concatenate(bodies[n]).max(axis=0)) for n in NAMES}
    return {'source_sha256':EXPECTED_SHA,'rest_aabb':boxes,'part_aabbs':perpart,'parts_by_link':{k:len(v) for k,v in bodies.items()},
            'excluded':sorted(excluded),'included_count':len(seen)}


def I(a,b=None):
    if b is None:b=a
    return (float(a),float(b))


def ia(x,y):return (x[0]+y[0],x[1]+y[1])
def isub(x,y):return (x[0]-y[1],x[1]-y[0])
def imul(x,y):
    z=(x[0]*y[0],x[0]*y[1],x[1]*y[0],x[1]*y[1])
    return min(z),max(z)


def trig_interval(lo,hi,kind):
    if not np.isfinite([lo,hi]).all() or lo>hi:raise ValueError('Bad trig interval')
    if hi-lo>=2*math.pi:return (-1.,1.)
    fun=math.sin if kind=='sin' else math.cos
    vals=[fun(lo),fun(hi)]
    # Check interior stationary extrema of sine/cosine.
    start=math.pi/2 if kind=='sin' else 0.
    k0=math.ceil((lo-start)/math.pi)
    k1=math.floor((hi-start)/math.pi)
    for k in range(k0,k1+1):vals.append(fun(start+k*math.pi))
    return min(vals)-1e-14,max(vals)+1e-14


def link_world_interval(rest_box,link,limits_rad):
    """Mathematically enclosing 3-D AABB for all vertices and joint angles.
    Successively rotate about REST joint pivots from inner to outer.
    Conservative dependency overestimation allowed; underestimation is not.
    """
    if link=='base':return rest_box
    lo,hi=rest_box
    X,Y,Z=I(lo[0],hi[0]),I(lo[1],hi[1]),I(lo[2],hi[2])
    for j in range(INDEX[link],-1,-1):
        l,h=limits_rad[j]
        c=trig_interval(l,h,'cos');s=trig_interval(l,h,'sin')
        px,py,pz=PIVOTS_MM[j]
        if j==0:
            dx=isub(X,I(px));dy=isub(Y,I(py))
            X,Y=ia(I(px),isub(imul(c,dx),imul(s,dy))),ia(I(py),ia(imul(s,dx),imul(c,dy)))
        else:
            dx=isub(X,I(px));dz=isub(Z,I(pz))
            X,Z=ia(I(px),ia(imul(c,dx),imul(s,dz))),ia(I(pz),isub(imul(c,dz),imul(s,dx)))
    out_lo=np.array([X[0],Y[0],Z[0]])-1e-7
    out_hi=np.array([X[1],Y[1],Z[1]])+1e-7
    return out_lo,out_hi


def point_pose(points,link,q_rad):
    pts=np.asarray(points,dtype=float).copy()
    if link=='base':return pts
    for j in range(INDEX[link],-1,-1):
        R=rot_z(q_rad[j]) if j==0 else rot_y(q_rad[j])
        pts=(pts-PIVOTS_MM[j])@R.T+PIVOTS_MM[j]
    return pts


def gap_axis(a,b):
    l1,h1=a;l2,h2=b
    # Positive on any coordinate implies guaranteed disjoint AABBs.
    return np.maximum(l2-h1,l1-h2)


def interval_pair_gate(inventory,pair,limits_deg,max_depth=12,max_boxes=8192,min_gap_mm=0.):
    if max_depth<0 or max_depth>25 or max_boxes<1:raise ValueError('Invalid budget')
    A,B=pair
    limit=np.deg2rad(np.array([limits_deg[j] for j in JOINTS],float))
    # Any shared ancestor joints rigidly move BOTH objects together, so
    # removing that common prefix preserves distances and intersection.
    # e.g. upper versus wrist share yaw AND shoulder.
    if A!='base' and B!='base':
        for j in range(min(INDEX[A], INDEX[B])+1):limit[j]=0.
    stack=[(limit,0)];visited=0;cleared=0;unresolved=0;min_proven_gap=math.inf
    witness=None
    while stack:
        intervals,d=stack.pop()
        visited+=1
        if visited>max_boxes:
            unresolved+=len(stack)+1
            if witness is None:witness=intervals.tolist()
            break
        a=link_world_interval(inventory['rest_aabb'][A],A,intervals)
        b=link_world_interval(inventory['rest_aabb'][B],B,intervals)
        gaps=gap_axis(a,b)
        if np.any(gaps>min_gap_mm):
            cleared+=1;min_proven_gap=min(min_proven_gap,float(np.max(gaps)));continue
        if d>=max_depth:
            unresolved+=1
            if witness is None:witness=intervals.tolist()
            continue
        widths=intervals[:,1]-intervals[:,0]
        j=int(np.argmax(widths))
        if widths[j]<=1e-12:
            unresolved+=1
            if witness is None:witness=intervals.tolist()
            continue
        mid=float(sum(intervals[j])/2)
        left=intervals.copy();right=intervals.copy()
        left[j,1]=mid;right[j,0]=mid
        stack.extend([(right,d+1),(left,d+1)])
    return {'pair':list(pair),'whole_angle_domain_certified_separated':unresolved==0,
            'unresolved_subdomains':unresolved,'proven_nonoverlap_subdomains':cleared,
            'boxes_visited':visited,'budget':max_boxes,'depth':max_depth,
            'unresolved_example_joint_intervals_rad':witness,
            'certified_min_axis_gap_mm':min_proven_gap if unresolved==0 and cleared else None,
            'aabb_overlap_does_not_prove_mesh_contact':True}



def _ivec_add(a,b):
    return np.column_stack((a[:,0]+b[:,0],a[:,1]+b[:,1]))

def _ivec_sub(a,b):
    return np.column_stack((a[:,0]-b[:,1],a[:,1]-b[:,0]))

def _ivec_mul(a,b):
    z=np.stack((a[:,0]*b[0],a[:,0]*b[1],a[:,1]*b[0],a[:,1]*b[1]),axis=1)
    return np.column_stack((z.min(axis=1),z.max(axis=1)))

def _ivec_const(x,n):return np.full((n,2),float(x))


def wrist_hull_interval(points_xyz,elbow_interval_rad,wrist_interval_rad):
    """Conservative enclosure of *all source vertices* in wrist relative to upper.

    Common yaw and shoulder act as the same rigid transform on both objects,
    and thus can be removed without affecting separation. Only elbow and
    wrist pitch remain. A 2D XZ convex hull contains every source vertex;
    any linear X/Z support value under a fixed rotation extremizes on hull.
    The Y coordinate is unaffected by both pitch rotations.
    """
    vertices=np.asarray(points_xyz,dtype=float)
    if vertices.ndim!=2 or vertices.shape[1]!=3 or len(vertices)<4 or not np.isfinite(vertices).all():
        raise ValueError('Malformed mesh vertices')
    hull_ids=ConvexHull(vertices[:,[0,2]]).vertices
    verts=vertices[hull_ids]
    n=len(verts)
    X=np.column_stack((verts[:,0],verts[:,0]));Z=np.column_stack((verts[:,2],verts[:,2]))
    for j,arc in ((3,wrist_interval_rad),(2,elbow_interval_rad)):
        px,py,pz=PIVOTS_MM[j]
        c=trig_interval(float(arc[0]),float(arc[1]),'cos')
        si=trig_interval(float(arc[0]),float(arc[1]),'sin')
        dx=_ivec_sub(X,_ivec_const(px,n));dz=_ivec_sub(Z,_ivec_const(pz,n))
        X,Z=(_ivec_add(_ivec_const(px,n),_ivec_add(_ivec_mul(dx,c),_ivec_mul(dz,si))),
             _ivec_add(_ivec_const(pz,n),_ivec_sub(_ivec_mul(dz,c),_ivec_mul(dx,si))))
    return (np.array([X[:,0].min(),vertices[:,1].min(),Z[:,0].min()])-1e-7,
            np.array([X[:,1].max(),vertices[:,1].max(),Z[:,1].max()])+1e-7)


def hull_refine_upper_wrist(glb,limits_deg,max_depth=15,max_boxes=8192,min_gap_mm=0.):
    """Last stage: full-domain separation for authentic upper/wrist mesh solids.
    This is a 2-body conditional collision certificate ONLY (not entire robot).
    """
    p=Path(glb)
    if hashlib.sha256(p.read_bytes()).hexdigest()!=EXPECTED_SHA:raise ValueError('Source tampering')
    scene=trimesh.load(str(p),force='scene',process=False)
    if set(scene.graph.nodes_geometry)!=set(list(scene.graph.nodes_geometry)) or len(list(scene.graph.nodes_geometry))!=45:
        raise ValueError('Bad source geometry index')
    meshes={}
    for node in ('upper','wrist'):
        T,g=scene.graph[node];m=scene.geometry[g]
        if not m.is_watertight or m.volume<=0:raise ValueError('Untrusted source solid')
        meshes[node]=trimesh.transform_points(m.vertices,T)
    a=(meshes['upper'].min(axis=0),meshes['upper'].max(axis=0))
    angles=np.deg2rad(np.array([limits_deg['elbow'],limits_deg['wrist']],dtype=float))
    stack=[(angles,0)];visited=0;clear=0;unknown=0;min_gap=math.inf
    while stack:
        arcs,depth=stack.pop();visited+=1
        if visited>max_boxes:
            unknown+=len(stack)+1;break
        b=wrist_hull_interval(meshes['wrist'],arcs[0],arcs[1])
        gap=gap_axis(a,b)
        if np.any(gap>min_gap_mm):
            clear+=1;min_gap=min(min_gap,float(np.max(gap)));continue
        if depth>=max_depth:
            unknown+=1;continue
        j=int(np.argmax(arcs[:,1]-arcs[:,0]))
        mid=float(sum(arcs[j])/2)
        left=arcs.copy();right=arcs.copy()
        left[j,1]=mid;right[j,0]=mid
        stack.extend([(right,depth+1),(left,depth+1)])
    return {'part_a':'upper','part_b':'wrist','method':'XZ_CONVEX_HULL_VERTEX_INTERVAL_WITH_COMMON_YAW_SHOULDER_CANCELED',
            'encloses_all_source_mesh_vertices':True,'whole_angle_domain_certified_separated':unknown==0,
            'interval_nodes':visited,'cleared_subdomains':clear,'unresolved_subdomains':unknown,
            'certified_min_axis_gap_mm':min_gap if unknown==0 else None,
            'physical_mechanical_clearance_approved':False}

def assess(source,out,max_depth=12,max_boxes=8192,limits_deg=None,required_nonadjacent_gap_mm=0.):
    if limits_deg is None:limits_deg=PROPOSED_LIMITS_DEG
    if not isinstance(required_nonadjacent_gap_mm,(float,int)) or not math.isfinite(required_nonadjacent_gap_mm) or required_nonadjacent_gap_mm<0 or required_nonadjacent_gap_mm>100:
        raise ValueError('Invalid nonadjacent gap target')
    if set(limits_deg)!=set(PROPOSED_LIMITS_DEG):
        raise ValueError('Unknown or missing joint bounds')
    for j in JOINTS:
        b=np.asarray(limits_deg[j],dtype=float)
        trusted=np.asarray(PROPOSED_LIMITS_DEG[j],dtype=float)
        if b.shape!=(2,) or not np.isfinite(b).all() or b[0]>b[1] or b[0]<trusted[0] or b[1]>trusted[1]:
            raise ValueError('Rev N domain exceeds audited Rev M joint limit '+j)
    inventory=load_inventory(source)
    ground=check_limits(source,limits_deg)
    if ground['mathematical_ground_gate']!='PASS':raise ValueError('Rev M floor gate failed')
    rest_base_top=float(inventory['rest_aabb']['base'][1][2])
    revm_hulls=load_hulls(source)['hulls']
    zlo={'upper':lower_bound_link(1,revm_hulls[1],limits_deg),
         'forearm':lower_bound_link(2,revm_hulls[2],limits_deg),
         'wrist':lower_bound_link(3,revm_hulls[3],limits_deg)}
    results=[]
    for pair in PAIRS:
        if pair[0]=='base' and zlo[pair[1]]>rest_base_top+required_nonadjacent_gap_mm+1e-6:
            results.append({'pair':list(pair),'whole_angle_domain_certified_separated':True,
              'proof':'REV_M_ANALYTIC_Z_LOWER_BOUND_VERSUS_FIXED_BASE_Z_UPPER',
              'guaranteed_vertical_gap_mm':zlo[pair[1]]-rest_base_top,
              'certified_min_axis_gap_mm':zlo[pair[1]]-rest_base_top,
              'unresolved_subdomains':0,'proven_nonoverlap_subdomains':1,'boxes_visited':0,
              'aabb_overlap_does_not_prove_mesh_contact':True})
        else:
            x=interval_pair_gate(inventory,pair,limits_deg,max_depth,max_boxes,min_gap_mm=required_nonadjacent_gap_mm)
            x['proof']='SOUND_INTERVAL_AABB_BRANCH_AND_BOUND' if x['whole_angle_domain_certified_separated'] else 'UNRESOLVED'
            if not x['whole_angle_domain_certified_separated']:
                part_hits=[];clear_gaps=[];parts_examined=0
                for part_a,box_a in inventory['part_aabbs'][pair[0]].items():
                    for part_b,box_b in inventory['part_aabbs'][pair[1]].items():
                        parts_examined+=1
                        local_inv={'rest_aabb':{pair[0]:box_a,pair[1]:box_b}}
                        pr=interval_pair_gate(local_inv,pair,limits_deg,max_depth=13,max_boxes=8192,min_gap_mm=required_nonadjacent_gap_mm)
                        if not pr['whole_angle_domain_certified_separated']:
                            part_hits.append({'part_a':part_a,'part_b':part_b,
                                              'unresolved_subdomains':pr['unresolved_subdomains'],
                                              'interval_boxes_visited':pr['boxes_visited']})
                        else:clear_gaps.append(pr['certified_min_axis_gap_mm'])
                x['part_pair_refinement']={'total_part_pairs':parts_examined,
                        'certified_clear_part_pairs':len(clear_gaps),
                        'unresolved_part_pairs':part_hits}
                if len(part_hits)==1 and pair==('upper','wrist') and \
                   part_hits[0]['part_a']=='upper' and part_hits[0]['part_b']=='wrist':
                    improved=hull_refine_upper_wrist(source,limits_deg,min_gap_mm=required_nonadjacent_gap_mm)
                    x['convex_hull_refinement']=improved
                    if improved['whole_angle_domain_certified_separated']:
                        part_hits.clear()
                        clear_gaps.append(improved['certified_min_axis_gap_mm'])
                        x['part_pair_refinement']['certified_clear_part_pairs']+=1
                if not part_hits:
                    x['whole_angle_domain_certified_separated']=True
                    x['unresolved_subdomains']=0
                    x['certified_min_axis_gap_mm']=min(clear_gaps)
                    x['proof']='SOUND_PARTWISE_INTERVAL_AABB_PLUS_MESH_CONVEX_HULL' if 'convex_hull_refinement' in x else 'SOUND_PARTWISE_INTERVAL_AABB_BRANCH_AND_BOUND'
                else:
                    x['proof']='UNRESOLVED_AFTER_PARTWISE_AABB; NOT_COLLISION_EVIDENCE'
            results.append(x)
    report={'source_sha256' :EXPECTED_SHA,'model':'REV_L_M_PROVISIONAL_RIGID_4DOF',
            'scope':'SIX_NONADJACENT_LINK_PAIRS_ONLY; no adjacent links, cables or servo solids',
            'limits_deg':limits_deg,'ground_lower_mm':ground['mathematical_model_ground_lower_z_mm'],
            'nonadjacent_min_separation_design_screen_mm':float(required_nonadjacent_gap_mm),
            'not_a_fabrication_tolerance_or_standard_requirement':True,
            'link_part_inventory':inventory['parts_by_link'],
            'whole_domain_proven_clear_pairs':[x['pair'] for x in results if x['whole_angle_domain_certified_separated']],
            'unresolved_pairs':[x['pair'] for x in results if not x['whole_angle_domain_certified_separated']],
            'pair_results':results,'ALL_COLLISIONS_PROVEN_ABSENT':False,
            'physical_release':'NO_GO','actuator_command_generated':False}
    Path(out).write_text(json.dumps(report,indent=2,ensure_ascii=False,sort_keys=True)+'\n',encoding='utf-8')
    return report

if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('source_glb');ap.add_argument('--out',default='REV_N_INTERVAL_GATE.json');ap.add_argument('--depth',type=int,default=12);ap.add_argument('--boxes',type=int,default=8192)
    a=ap.parse_args()
    r=assess(a.source_glb,a.out,a.depth,a.boxes)
    print(json.dumps({'certified_link_pairs':r['whole_domain_proven_clear_pairs'],'unresolved_pairs':r['unresolved_pairs'],'ground_lower_mm':r['ground_lower_mm'],'physical_release':r['physical_release']},indent=2))