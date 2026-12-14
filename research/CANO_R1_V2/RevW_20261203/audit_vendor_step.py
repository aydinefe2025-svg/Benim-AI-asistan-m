#!/usr/bin/env python3
"""Offline authenticated-source screening only; never grants robot operation."""
import json,sys
from pathlib import Path
from revW_vendor_interface import audit_untrusted_step,parse_untrusted_step_circle_patterns

def inspect(filename: str):
    p=Path(filename)
    a=audit_untrusted_step(p.read_bytes())
    if not a['step_header_syntactically_plausible']:
        raise ValueError('Invalid STEP header')
    c=parse_untrusted_step_circle_patterns(p.read_bytes())
    a['unregistered_step_circle_count']=len(c)
    a['candidate_r0p8_centres'] = sorted({tuple(round(v,5) for v in x['centre_mm'])
                                           for x in c if abs(x['radius_mm']-.8)<1e-5})[:60]
    print(json.dumps(a,indent=2))
    return 0 if a['historical_digest_matches'] else 2
if __name__=='__main__':
    if len(sys.argv)!=2:
        print('Usage: python audit_vendor_step.py vendor_model.stp');sys.exit(2)
    sys.exit(inspect(sys.argv[1]))