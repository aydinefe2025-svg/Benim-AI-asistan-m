#!/usr/bin/env python3
"""Rev O: authenticated-CAD adjacent-link screening with CAD/CGAL narrow phase.

- 1-degree discrete AABB sweep isolates candidate part pairs.
- User-defined 5-degree CGAL intersection checks on candidate pairs at sampled angles.
- No claim of continuous all-angle, physical fit, tolerances or safety certification.

All source transforms and assumed parent/link groups derive from Rev N. Fail closed.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from collections import defaultdict

import numpy as np
import trimesh
from revH_screen import EXPECTED_SHA, classify
from revN_collision_gate import point_pose

GROUP_FOR_KIND = {'FIXED_OR_YAW':'yaw', 'UPPER_PROVISIONAL':'upper',
                  'FOREARM_PROVISIONAL':'forearm','WRIST_PROVISIONAL':'wrist'}
JOINT_SWEEPS = (('base','yaw',0,-120,120),
                ('yaw','upper',1,-25,32),
                ('upper','forearm',2,-145,0),
                ('forearm','wrist',3,-90,90))
REQUIRED_PART_COUNTS={'base':1,'yaw':2,'upper':8,'forearm':8,'wrist':16}


def load_source(source):
    source=Path(source)
    if not source.is_file() or hashlib.sha256(source.read_bytes()).hexdigest()!=EXPECTED_SHA:
        raise ValueError('Source Rev C sha mismatch or missing')
    scene=trimesh.load(str(source),force='scene',process=False)
    nodes=list(scene.graph.nodes_geometry)
    if len(nodes)!=45 or len(set(nodes))!=45:
        raise ValueError('Source node inventory mismatch')
    meshes={g:{} for g in REQUIRED_PART_COUNTS}
    excluded=[]
    for node in nodes:
        T,name=scene.graph[node]
        m=scene.geometry[name].copy()
        if not np.isfinite(T).all() or np.linalg.det(T[:3,:3])<=0 or not m.is_watertight or not m.is_winding_consistent or m.volume<=0:
            raise ValueError('Invalid source mesh '+node)
        m.apply_transform(T)
        kind=classify(node)
        if kind.startswith('EXCLUDE_'):
            excluded.append(node);continue
        group='base' if node=='base' else GROUP_FOR_KIND[kind]
        meshes[group][node]=m
    if any(len(meshes[k])!=v for k,v in REQUIRED_PART_COUNTS.items()) or len(excluded)!=10:
        raise ValueError('Unexpected physical/proxy part breakdown')
    return meshes


def pose_mesh(m,group,q):
    new=m.copy()
    if group!='base':
        new.vertices=point_pose(m.vertices,group,q)
    return new


def candidate_for_angle(meshes,group_a,group_b,axis,angle):
    if not math.isfinite(angle):raise ValueError('Nonfinite angle')
    q=np.zeros(4)
    q[axis]=math.radians(angle)
    boxes={}
    for group in (group_a,group_b):
        boxes[group]={n:pose_mesh(m,group,q).bounds for n,m in meshes[group].items()}
    hits=[]
    for an,ab in boxes[group_a].items():
        for bn,bb in boxes[group_b].items():
            if np.all(np.minimum(ab[1],bb[1])-np.maximum(ab[0],bb[0])>1e-8):
                hits.append((an,bn))
    return sorted(hits)


def broadphase(meshes):
    result={}
    for a,b,j,lo,hi in JOINT_SWEEPS:
        candidates=defaultdict(list)
        for angle in range(lo,hi+1):
            for pair in candidate_for_angle(meshes,a,b,j,angle):
                candidates[pair].append(angle)
        result[f'{a}--{b}']={'joint_index':j,'angle_range_deg':[lo,hi],
           'checked_1degree_positions':hi-lo+1,
           'candidate_part_pairs':[
             {'part_a':x,'part_b':y,'angle_count':len(angles),'first_deg':angles[0],'last_deg':angles[-1]}
             for (x,y),angles in sorted(candidates.items())]}
    return result


def _cgal_one(mesh_a,mesh_b,workdir,case_id,openscad_bin):
    """Return True for positive-volume intersection, False for provably empty CGAL solid.
    Unknown/invalid CGAL output is NOT treated as empty.
    """
    if not (mesh_a.is_watertight and mesh_b.is_watertight):
        raise ValueError('Nonwatertight source export')
    w=Path(workdir)/str(case_id)
    w.mkdir(parents=True,exist_ok=True)
    pa,pb=w/'a.stl',w/'b.stl'
    mesh_a.export(pa);mesh_b.export(pb)
    # Pathnames are fixed inside private temp dir, no external scad evaluation.
    (w/'case.scad').write_text('intersection(){import("a.stl",convexity=10);import("b.stl",convexity=10);}\n')
    p=subprocess.run([openscad_bin,'-o','result.stl','case.scad'],cwd=w,
                     capture_output=True,text=True,timeout=30)
    # OpenSCAD uses exit code 1 for an empty CGAL top-level object; that
    # status is interpretable only with the explicit empty-object diagnostic.
    if 'Current top level object is empty' in p.stderr and not (w/'result.stl').is_file():
        return False,0.0
    if p.returncode!=0:
        raise RuntimeError('CGAL process failure: '+p.stderr[-400:])
    dest=w/'result.stl'
    if dest.is_file():
        m=trimesh.load(str(dest),force='mesh')
        if len(m.faces)==0 and 'Current top level object is empty' in p.stderr:
            return False,0.0
        if not (m.is_watertight and m.is_winding_consistent) or m.volume<=1e-8:
            raise RuntimeError('Ambiguous nonempty CGAL mesh')
        return True,float(m.volume)
    if 'Current top level object is empty' in p.stderr:
        return False,0.0
    raise RuntimeError('No CGAL output or explicit empty-solid confirmation')


def narrowphase(meshes,step_deg=5,workers=4, openscad_bin='openscad'):
    if not isinstance(step_deg,int) or step_deg<1 or step_deg>30:raise ValueError('step_deg must be 1..30')
    if not isinstance(workers,int) or workers<1 or workers>8:raise ValueError('workers must be 1..8')
    if shutil.which(openscad_bin) is None:raise FileNotFoundError('OpenSCAD not present')
    tests=[]
    for a,b,j,lo,hi in JOINT_SWEEPS:
        grid=sorted(set([lo,hi,0 if lo<=0<=hi else lo] + list(range(lo,hi+1,step_deg))))
        for angle in grid:
            for an,bn in candidate_for_angle(meshes,a,b,j,angle):
                tests.append((a,b,j,angle,an,bn))
    def calc(item,ix,w):
        a,b,j,angle,an,bn=item
        q=np.zeros(4);q[j]=math.radians(angle)
        x=pose_mesh(meshes[a][an],a,q);y=pose_mesh(meshes[b][bn],b,q)
        hit,vol=_cgal_one(x,y,w,ix,openscad_bin)
        return {'group_pair':f'{a}--{b}','joint_deg':angle,'part_a':an,'part_b':bn,
                'CGAL_positive_volume_intersection':hit,'volume_mm3':vol}
    with tempfile.TemporaryDirectory(prefix='revO_cgal_') as w:
        # Positive control: intersection of a real solid with itself MUST produce volume.
        ctl=meshes['base']['base']
        control_hit,control_volume=_cgal_one(ctl,ctl,w,'positive_control',openscad_bin)
        if not control_hit or abs(control_volume-ctl.volume)/ctl.volume>0.01:
            raise RuntimeError('CGAL positive control failed; narrow phase NOT trustworthy')
        with ThreadPoolExecutor(max_workers=workers) as pool:
            outputs=list(pool.map(lambda it:calc(it[1],it[0],w),enumerate(tests)))
    outputs.sort(key=lambda d:(d['group_pair'],d['joint_deg'],d['part_a'],d['part_b']))
    return {'positive_control_volume_mm3':float(control_volume),
            'tested_CGAL_part_pair_angle_cases':len(outputs),
            'actual_positive_volume_contacts':[x for x in outputs if x['CGAL_positive_volume_intersection']],
            'all_sampled_cases_without_positive_volume_contact':not any(x['CGAL_positive_volume_intersection'] for x in outputs),
            'cases':outputs,
            'sample_step_deg':step_deg}


def run(source,out,step_deg=5,workers=4,do_cgal=True):
    meshes=load_source(source)
    broad=broadphase(meshes)
    narrow=narrowphase(meshes,step_deg,workers) if do_cgal else None
    report={'source_sha256':EXPECTED_SHA,'model':'REV_N_PROVISIONAL_4DOF',
       'adjacent_pairs':[f'{a}--{b}' for a,b,*_ in JOINT_SWEEPS],
       'broadphase':broad,'narrowphase':narrow,
       'exact_CGAL_only_at_discrete_joint_angles':True,
       'whole_angle_continuum_proven_free_of_collision':False,
       'joint_bore_tolerance_or_load_fitness_certified':False,
       'motor_or_cable_fits_proven':False,
       'physical_release':'NO_GO','actuator_command_generated':False}
    Path(out).write_text(json.dumps(report,indent=2,sort_keys=True,ensure_ascii=False)+'\n',encoding='utf-8')
    return report

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('source');ap.add_argument('--out',default='REV_O_ADJACENT_GATE.json')
    ap.add_argument('--step',type=int,default=5);ap.add_argument('--workers',type=int,default=4)
    ap.add_argument('--skip-cgal',action='store_true')
    args=ap.parse_args()
    r=run(args.source,args.out,args.step,args.workers,not args.skip_cgal)
    print(json.dumps({'broadphase_counts':{k:len(v['candidate_part_pairs']) for k,v in r['broadphase'].items()},
           'CGAL_samples':r['narrowphase']['tested_CGAL_part_pair_angle_cases'] if r['narrowphase'] else None,
           'CGAL_contacts':len(r['narrowphase']['actual_positive_volume_contacts']) if r['narrowphase'] else None,
           'physical_release':r['physical_release']},indent=2))