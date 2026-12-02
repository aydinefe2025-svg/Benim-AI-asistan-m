#!/usr/bin/env python3
"""Run all Rev P conservative sweeps anew (computationally costly, ~minutes).

Warning: movement and hardware safety are outside scope.
"""
from pathlib import Path
import argparse,json
from revO_adjacent_gate import load_source
from revL_4dof import PIVOTS_MM
from revP_continuous import sweep_pair
from revP_report import SOURCE,build,WSEG_FILES

SIX=[(-90,-60),(-60,-30),(-30,0),(0,30),(30,60),(60,90)]

def recompute(source,outdir):
    outdir=Path(outdir);outdir.mkdir(parents=True,exist_ok=True)
    meshes=load_source(source)
    for a,b,j,lo,hi in (
        ('base','yaw',0,-120,120),('yaw','upper',1,-25,32),('upper','forearm',2,-145,0),('forearm','wrist',3,-90,90)):
        if a=='base':pairs=[('base','yaw')]
        elif a=='yaw':pairs=[('pin_shoulder','upper')]
        elif a=='upper':pairs=[('pin_elbow','forearm'),('upper_top_clamp_revB','forearm'),('upper_bottom_clamp_revB','forearm')]
        else:pairs=[('forearm','wrist_top_clamp_revB'),('forearm','wrist_bottom_clamp_revB'),
                    ('forearm_top_clamp_revB','wrist'),('forearm_bottom_clamp_revB','wrist'),('pin_wrist','wrist')]
        for pa,pb in pairs:
            arcs=SIX if (pa,pb)==('pin_wrist','wrist') else [(lo,hi)]
            for al,ah in arcs:
                r=sweep_pair(meshes[a][pa],meshes[b][pb],j,PIVOTS_MM[j],al,ah,max_depth=16,max_boxes=1000)
                if not r['whole_angle_model_proven_triangle_nonintersection']:
                    raise RuntimeError(f'Unknown or collision not excluded: {pa}/{pb} on {al}..{ah}')
                f=f'RESULT_{pa}__{pb}.json' if len(arcs)==1 else f'RESULT_{pa}__{pb}_{al}_{ah}.json'
                (outdir/f).write_text(json.dumps(r,indent=2)+'\n')
                print('PROVED MODEL-ONLY',pa,pb,al,ah,flush=True)
    return build(source,outdir,outdir/'REV_P_REPORT_RECOMPUTED.json')
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--source',default=SOURCE);p.add_argument('--out',default='recomputed_receipts')
    a=p.parse_args();recompute(a.source,a.out)