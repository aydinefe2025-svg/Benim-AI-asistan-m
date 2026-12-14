#!/usr/bin/env python3
"""Build reference-only 46-node GLB & generic STEPs to show orientation risk."""
from pathlib import Path
import json,hashlib
import numpy as np
import trimesh, cadquery as cq
from revH_screen import EXPECTED_SHA
from revS_orientation_gate import CANDIDATE_CENTER_MM

def build(source, output):
    source=Path(source);output=Path(output);output.mkdir(parents=True,exist_ok=True)
    if hashlib.sha256(source.read_bytes()).hexdigest()!=EXPECTED_SHA:
        raise ValueError('source CAD hash mismatch')
    out=[]
    for tag,dims in [('REV_R_SINGLE_ASSUMED',(20.,26.,34.)),('REV_S_ROTATED_ALTERNATIVE',(20.,34.,26.)),('REV_S_ROTATED_WITH_2MM_UNCERTAINTY',(24.,38.,30.))]:
        scene=trimesh.load(str(source),force='scene',process=False)
        if len(scene.graph.nodes_geometry)!=45:raise ValueError('Expected 45 source nodes')
        center=np.asarray(CANDIDATE_CENTER_MM,float)
        box=trimesh.creation.box(extents=dims)
        box.apply_translation(center)
        scene.add_geometry(box,node_name='MOTOR_REFERENCE_ENVELOPE_ONLY',geom_name='MOTOR_REFERENCE_ENVELOPE_ONLY')
        loc=output/(tag+'_46NODE_REFERENCE_ONLY.glb')
        loc.write_bytes(scene.export(file_type='glb'))
        b=cq.Workplane('XY').box(*dims).translate(tuple(center))
        step=output/(tag+'_NO_MOUNTING_DATA.step')
        cq.exporters.export(b,str(step))
        out.append({'label':tag,'center_mm':list(CANDIDATE_CENTER_MM),'dims_xyz_mm':dims,
          'scene_node_count':46,'glb':loc.name,'step':step.name,
          'reference_only_not_machining_geometry':True})
    (output/'PREVIEW_MANIFEST.json').write_text(json.dumps(out,indent=2)+'\n')
    return out
if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('source');p.add_argument('--out',default='output');a=p.parse_args();print(build(a.source,a.out))