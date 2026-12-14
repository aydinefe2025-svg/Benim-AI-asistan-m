#!/usr/bin/env python3
"""Rev P source-bound, fail-closed aggregation of conservative continuous sweeps.

Source mesh and source SHA are checked. Receipts have been produced by actual
sweep computations; repeat with revP_recompute.py for independent execution.
NO PHYSICAL robot or manufacturing clearance is approved here.
"""
from pathlib import Path
import argparse,hashlib,json
from revO_adjacent_gate import load_source,JOINT_SWEEPS
from revL_4dof import PIVOTS_MM
from revH_screen import EXPECTED_SHA
from revP_continuous_broad import continuum_box_gate

SOURCE='source/R1_V2_M2_BOLT_CORRECTED_45PART_DEMO.glb'
WSEG_FILES=('RESULT_pin_wrist__wrist_-90_-60.json',
            'RESULT_pin_wrist__wrist_-60_-30.json',
            'RESULT_pin_wrist__wrist_-30_0.json',
            'RESULT_pin_wrist__wrist_0_30.json',
            'RESULT_pin_wrist__wrist_30_60.json',
            'RESULT_pin_wrist__wrist_60_90.json')

def validate_receipt(r,expected):
    if r.get('angular_range_deg')!=list(expected):raise ValueError('Untrusted receipt: wrong angle coverage')
    if r.get('whole_angle_model_proven_triangle_nonintersection') is not True or r.get('unresolved_intervals')!=0:
        raise ValueError('Untrusted receipt: not a continuous model proof')
    if r.get('physical_release')!='NO_GO':raise ValueError('Untrusted receipt: physical release')
    if r.get('triangle_distance_checks',0)<0 or r.get('checked_intervals',0)<1:
        raise ValueError('Untrusted receipt: nonsensical algorithm counters')

def build(source,receipts_dir,out):
    source=Path(source);receipts_dir=Path(receipts_dir)
    if not source.is_file() or hashlib.sha256(source.read_bytes()).hexdigest()!=EXPECTED_SHA:
        raise ValueError('Untrusted Rev C source SHA')
    meshes=load_source(source)
    box_pass=[];needed=[]
    n=0
    for a,b,j,lo,hi in JOINT_SWEEPS:
        for an,ma in sorted(meshes[a].items()):
            for bn,mb in sorted(meshes[b].items()):
                n+=1
                r=continuum_box_gate(ma,mb,j,PIVOTS_MM[j],lo,hi)
                key=f'{an}__{bn}'
                if r['certified_aabb_separated']:
                    box_pass.append(dict(key=key,link_pair=f'{a}--{b}',angles_deg=[lo,hi],method='INTERVAL_SWEPT_AABB'))
                else:
                    needed.append(dict(key=key,link_pair=f'{a}--{b}',angles_deg=[lo,hi],interval_broadphase=r))
    if n!=210 or len(needed)!=10:
        raise ValueError(f'Rev C expected 210 adjacent part pairs with 10 unresolved swept boxes; got {n}/{len(needed)}')
    receipt_files=[];tri_pass=[];used=set()
    for x in needed:
        key=x['key'];lo,hi=x['angles_deg']
        if key=='pin_wrist__wrist':
            records=[]
            for fn in WSEG_FILES:
                r=json.loads((receipts_dir/fn).read_text());records.append(r)
                receipt_files.append(fn);used.add(fn)
            if records[0]['angular_range_deg'][0]!=lo or records[-1]['angular_range_deg'][1]!=hi:
                raise ValueError('Wrist segments fail to cover endpoints')
            for i,r in enumerate(records):
                st=r['angular_range_deg'];validate_receipt(r,st)
                if i and records[i-1]['angular_range_deg'][1]!=st[0]:
                    raise ValueError('Wrist segments fail continuous coverage')
            aggregate={'segments':[r['angular_range_deg'] for r in records],
                       'intervals_visited':sum(r['checked_intervals'] for r in records),
                       'triangle_distance_checks':sum(r['triangle_distance_checks'] for r in records)}
        else:
            fn='RESULT_'+key+'.json';r=json.loads((receipts_dir/fn).read_text())
            validate_receipt(r,[lo,hi]);receipt_files.append(fn);used.add(fn)
            aggregate={'segments':[r['angular_range_deg']],
                       'intervals_visited':r['checked_intervals'],
                       'triangle_distance_checks':r['triangle_distance_checks']}
        tri_pass.append({**x,'method':'INTERVAL_SWEPT_TRIANGLE_MIN_DISTANCE','receipt_coverage':aggregate})
    all_found={p.name for p in receipts_dir.glob('RESULT_*.json')}
    if used!=all_found:raise ValueError('Receipt inventory missing or extraneous')
    report={'revision':'Rev P','source_sha256':EXPECTED_SHA,'link_assignment':'REV_N_PROVISIONAL',
            'scope':'FOUR_ADJACENT_GROUP_PAIRS_ONLY_WITHIN_IDEALIZED_SOURCE_MESH_MODEL',
            'algorithm':'conservative angle-interval swept 3D AABB and triangle surface distances',
            'tested_group_pairs':[f'{a}--{b}' for a,b,*_ in JOINT_SWEEPS],
            'total_adjacent_source_part_pairs':n,'interval_box_separated_pairs':len(box_pass),
            'interval_triangle_separated_pairs':len(tri_pass),
            'all_210_adjacent_source_part_pairs_model_separated':len(box_pass)+len(tri_pass)==210,
            'box_pass':box_pass,'triangle_pass':tri_pass,
            'note':'Source mesh numerical geometry, nominal unmeasured link assignment and axes only; not a manufacturing/physical collision certificate.',
            'uncertainty':'Unmodeled motor bodies, fasteners, shims, cables, true tolerances, deflection and measured assembly remain unknown.',
            'tested_nonadjacent_pairs_in_this_report':False,
            'physical_release':'NO_GO','motor_command_allowed':False,
            'receipt_sha256':{fn:hashlib.sha256((receipts_dir/fn).read_bytes()).hexdigest() for fn in sorted(receipt_files)}}
    Path(out).write_text(json.dumps(report,sort_keys=True,indent=2)+'\n')
    return report

if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--source',default=SOURCE)
    ap.add_argument('--receipts',default='receipts');ap.add_argument('--out',default='REV_P_REPORT.json')
    args=ap.parse_args();r=build(args.source,args.receipts,args.out)
    print(json.dumps({k:r[k] for k in ('total_adjacent_source_part_pairs','interval_box_separated_pairs','interval_triangle_separated_pairs','all_210_adjacent_source_part_pairs_model_separated','physical_release')},indent=2))