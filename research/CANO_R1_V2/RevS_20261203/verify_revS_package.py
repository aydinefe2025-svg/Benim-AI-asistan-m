#!/usr/bin/env python3
"""Independent integrity and no-go check, no network and no robot actuation."""
import hashlib,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent
MAN=ROOT/'SHA256_MANIFEST.json'
def verify():
    manifest=json.loads(MAN.read_text(encoding='utf8'))
    for rel,sha in manifest['files_sha256'].items():
        p=ROOT/rel
        if not p.is_file() or hashlib.sha256(p.read_bytes()).hexdigest()!=sha:
            raise ValueError('missing, extra, or mutated source: '+rel)
    report=json.loads((ROOT/'output'/'REV_S_ORIENTATION_AND_TOLERANCE_AUDIT.json').read_text())
    gate=json.loads((ROOT/'PHYSICAL_RELEASE_GATE.json').read_text())
    assert gate['physical_release']=='NO_GO' and not gate['power_on_authorized']
    assert report['physical_release']=='NO_GO'
    assert report['nominal_6_orientations']['current_candidate_design_gate']=='REJECT_AS_ORIENTATION_UNCERTAIN'
    assert len(report['nominal_6_orientations']['orientation_cases'])==6
    return {'manifest_files':len(manifest['files_sha256']),'model_gate':'REJECT_AS_ORIENTATION_UNCERTAIN','physical_release':'NO_GO'}
if __name__=='__main__':
    try: print(json.dumps(verify(),indent=2))
    except Exception as e:print(f'FAIL: {e}',file=sys.stderr);sys.exit(2)