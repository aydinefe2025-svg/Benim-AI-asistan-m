#!/usr/bin/env python3
"""Rest-pose AABB-space motor occupancy experiment; not installable motor mounts."""
from pathlib import Path
import json
import numpy as np
import trimesh
import cadquery as cq
from revL_4dof import PIVOTS_MM,SERVO_BOX_MM,EXPECTED_SHA
from revH_screen import classify
from cad_motor_envelopes import NAMES
import hashlib

# Positive side for shoulder; negative side for elbow/wrist. Includes >1mm AABB clearance at rest.
# These offsets make actual output-shaft/bearing coupling LONGER, still NOT DESIGNED.
SHIFT_Y_MM={'shoulder':27.5,'elbow':-29.0,'wrist':-29.0}

def make(glb, out):
    glb=Path(glb);out=Path(out);out.mkdir(parents=True,exist_ok=True)
    if hashlib.sha256(glb.read_bytes()).hexdigest()!=EXPECTED_SHA:raise ValueError('source sha mismatch')
    s=trimesh.load(str(glb),force='scene',process=False);new=s.copy()
    bounds={}
    for n in s.graph.nodes_geometry:
        if classify(n).startswith('EXCLUDE_'):continue
        T,g=s.graph[n];m=s.geometry[g].copy();m.apply_transform(T);bounds[n]=m.bounds
    cases=[]
    for i,jn in enumerate(NAMES):
        center=PIVOTS_MM[i].copy()
        if jn in SHIFT_Y_MM:center[1]+=SHIFT_Y_MM[jn]
        low=center-np.array(SERVO_BOX_MM)/2;high=center+np.array(SERVO_BOX_MM)/2
        overlaps=[];min_distance=np.inf
        for n,b in bounds.items():
            v=np.minimum(high,b[1])-np.maximum(low,b[0])
            if np.all(v>0):overlaps.append(n)
            # not Euclidean distance: negative axis overlap means gap on at least one principal axis.
        item={'joint':jn,'joint_center_mm':PIVOTS_MM[i].tolist(), 'housing_center_mm':center.tolist(),
              'motor_box_xyz_mm':list(SERVO_BOX_MM), 'aabb_source_overlaps_rest_pose':overlaps,
              'aabb_rest_nominal_clear':not overlaps,
              'hypothetical_face_to_joint_axis_Y_mm':abs(center[1]-PIVOTS_MM[i][1])-SERVO_BOX_MM[1]/2 if jn!='yaw' else None,
              'RELEASE':'NO_GO','restrictions':['No true OEM shaft datum','No coupler','No mounting holes','No full-range collision','No wiring','No bearing support']}
        cases.append(item)
        solid=cq.Workplane('XY').box(*SERVO_BOX_MM,centered=True).translate(tuple(center))
        cq.exporters.export(solid,str(out/f'{jn}_OFFSET_MOTOR_REFERENCE_ONLY.step'))
        cq.exporters.export(solid,str(out/f'{jn}_OFFSET_MOTOR_REFERENCE_ONLY.stl'),tolerance=.02,angularTolerance=.2)
        m=trimesh.creation.box(extents=SERVO_BOX_MM);m.apply_translation(center)
        new.add_geometry(m,geom_name=f'{jn}_OFFSET_MOTOR_REFERENCE_ONLY',node_name=f'{jn}_OFFSET_MOTOR_REFERENCE_ONLY')
    glbo=out/'R1_RevL_49PART_OUTBOARD_NEUTRAL_PREVIEW.glb'
    glbo.write_bytes(new.export(file_type='glb'))
    r={'source_sha256':EXPECTED_SHA,'safety_status':'NO_GO',
       'interpretation':'AABB broad phase only, neutral position only; NO valid torque transmission or physical fit',
       'motor_cases':cases,'motor_centers_yaw_axis_centered':{x['joint']:x['housing_center_mm'] for x in cases},
       'axis_Y_offset_for_pitch_mm':SHIFT_Y_MM}
    (out/'OUTBOARD_REST_AABB_ONLY.json').write_text(json.dumps(r,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    return r

if __name__=='__main__':
 import argparse
 p=argparse.ArgumentParser();p.add_argument('glb');p.add_argument('out');a=p.parse_args();r=make(a.glb,a.out)
 for x in r['motor_cases']:print(x['joint'],'overlaps=',x['aabb_source_overlaps_rest_pose'],'axis_face_gap_mm=',x['hypothetical_face_to_joint_axis_Y_mm'])