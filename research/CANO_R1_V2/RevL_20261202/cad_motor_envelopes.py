#!/usr/bin/env python3
"""Pure geometry clearance PREVIEW of uninstalled motor bodies, not mount CAD.
No fastener patterns, horns, shaft offsets or harnesses are validated.
"""
from pathlib import Path
import hashlib
import json
import numpy as np
import cadquery as cq
import trimesh
from revL_4dof import EXPECTED_SHA, PIVOTS_MM, SERVO_BOX_MM
from revH_screen import classify

NAMES=['yaw','shoulder','elbow','wrist']

def build(src,output):
    src=Path(src);output=Path(output);output.mkdir(parents=True,exist_ok=True)
    if hashlib.sha256(src.read_bytes()).hexdigest()!=EXPECTED_SHA:raise ValueError('source GLB hash mismatch')
    original=trimesh.load(str(src),force='scene',process=False)
    new=original.copy()
    source_boxes={}
    for node in original.graph.nodes_geometry:
        if classify(node).startswith('EXCLUDE_'):continue
        T,g=original.graph[node];m=original.geometry[g].copy();m.apply_transform(T)
        source_boxes[node]=m.bounds
    cases=[]
    for i,(joint,pivot) in enumerate(zip(NAMES,PIVOTS_MM)):
        # Illustrative ONLY: center casing at candidate axis pivot, no true output horn datum.
        center=np.asarray(pivot,float)
        solid=cq.Workplane('XY').box(*SERVO_BOX_MM,centered=(True,True,True)).translate(tuple(center))
        cq.exporters.export(solid,str(output/f'{joint}_MOTOR_ENVELOPE_REFERENCE_ONLY.step'))
        cq.exporters.export(solid,str(output/f'{joint}_MOTOR_ENVELOPE_REFERENCE_ONLY.stl'),tolerance=.02,angularTolerance=.2)
        m=trimesh.creation.box(extents=SERVO_BOX_MM)
        m.apply_translation(center)
        new.add_geometry(m,geom_name=f'REFERENCE_ONLY_{joint}_motor',node_name=f'REFERENCE_ONLY_{joint}_motor')
        hits=[]
        for node,b in source_boxes.items():
            overlap=np.minimum(m.bounds[1],b[1])-np.maximum(m.bounds[0],b[0])
            if np.all(overlap>0):
                hits.append({'source_mesh':node,'aabb_overlap_mm3':round(float(np.prod(overlap)),3)})
        cases.append({'joint':joint,'candidate_center_mm':center.tolist(),
          'nominal_box_xyz_mm':list(SERVO_BOX_MM),
          'clearance_result':'UNRESOLVED_REFERENCE_PLACEMENT',
          'aabb_overlap_source_count':len(hits),
          'AABB_BROADPHASE_ONLY_NOT_SOLID_INTERSECTION':hits})
    glb=output/'RevL_49PART_SCENE_MOTOR_ENVELOPES_REFERENCE_ONLY.glb'
    glb.write_bytes(new.export(file_type='glb'))
    r={'source_sha256':EXPECTED_SHA,'motor_model_type':'AXIS_CENTERED_BOX_ONLY','model_nominal_outer_dimensions_mm':list(SERVO_BOX_MM),
       'manufacturer_hole_patterns':'NOT_APPLIED','axis_to_housing_center':'UNVERIFIED','full_continuous_motion_collision':'NOT_CHECKED',
       'new_scene_geometry_count':len(list(new.graph.nodes_geometry)),'reference_cases':cases,
       'physical_release':'NO_GO'}
    (output/'MOTOR_ENVELOPE_AABB_SCREEN.json').write_text(json.dumps(r,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    return r

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('glb');p.add_argument('out');a=p.parse_args()
    r=build(a.glb,a.out)
    for x in r['reference_cases']:print(x['joint'], 'AABB contacts',x['aabb_overlap_source_count'])