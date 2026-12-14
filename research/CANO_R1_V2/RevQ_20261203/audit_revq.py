"""Rev Q: add an independent solid-volume containment test to Rev P's
boundary-surface separation certificate. No physical fabrication authorization.
"""
from pathlib import Path
import hashlib,json,math,sys
import numpy as np

from solid_winding import solid_pair_midpoint_test
from revP_continuous import rotation,rotate_points
from revO_adjacent_gate import load_source,JOINT_SWEEPS
from revL_4dof import PIVOTS_MM
from revH_screen import EXPECTED_SHA


def build(source,rev_p_report,out):
    source=Path(source); rev_p_report=Path(rev_p_report)
    if hashlib.sha256(source.read_bytes()).hexdigest()!=EXPECTED_SHA:raise ValueError('Bad source SHA')
    old=json.loads(rev_p_report.read_text())
    if hashlib.sha256(rev_p_report.read_bytes()).hexdigest()!="2761c8def3f70da726d34de382ce7d40d1ba8e94727b0275124be91588d9787d":
        raise ValueError("Original Rev P receipt/report SHA mismatch: fail closed")
    if old.get('all_210_adjacent_source_part_pairs_model_separated') is not True:
        raise ValueError('Rev P surface proof missing')
    meshes=load_source(source)
    sweeps={f'{a}--{b}':(j,lo,hi) for a,b,j,lo,hi in JOINT_SWEEPS}
    details=[]
    for case in old['triangle_pass']:
        group=case['link_pair']
        a,b=group.split('--');name_a,name_b=case['key'].split('__')
        j,lo,hi=sweeps[group]
        angle=(lo+hi)*0.5
        pivot=PIVOTS_MM[j];rot=rotation(j,math.radians(angle))
        A=meshes[a][name_a];B=meshes[b][name_b].copy()
        B.vertices=rotate_points(B.vertices,pivot,rot)
        r=solid_pair_midpoint_test(A,B)
        details.append({'pair':case['key'],'link_pair':group,
                        'angle_deg':angle,'result':r['status'],'reason':r.get('reason'),
                        'checks':r.get('checks')})
    status=('MODEL_SOLID_SEPARATION_CONDITIONALLY_SUPPORTED'
            if len(details)==10 and all(x['result']=='NO_NESTING_AT_REFERENCE_POSE' for x in details)
            else 'UNRESOLVED_MODEL_SOLID_SEPARATION')
    result={'revision':'Rev Q','source_sha256':EXPECTED_SHA,
            'old_surface_only_claim_reinterpreted':True,'model_solid_status':status,
            'revP_surface_boundary_pairs':210,'interval_aabb_disjoint':200,
            'interval_triangle_surface_disjoint':10,
            'containment_reference_checks':details,
            'assumptions':['Rev P continuous boundary separation remains valid',
                           'watertight meshes represent embedded, non-self-intersecting solids',
                           'model links/pivots are only provisional',
                           'IEEE floating-point numerical checks, not a formal proof',
                           'reference winding classification and no topology change within angle interval'],
            'physical_release':'NO_GO','hardware_energization_authorized':False}
    Path(out).write_text(json.dumps(result,indent=2,sort_keys=True)+'\n')
    return result

if __name__=='__main__':
    src=Path(sys.argv[1]); report=Path(sys.argv[2]);dest=Path(sys.argv[3]);r=build(src,report,dest)
    for c in r['containment_reference_checks']:print(c['pair'],c['result'])
    print('model_solid_status=',r['model_solid_status']);sys.exit(0 if r['model_solid_status']=='MODEL_SOLID_SEPARATION_CONDITIONALLY_SUPPORTED' else 2)