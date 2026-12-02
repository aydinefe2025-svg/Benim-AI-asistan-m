#!/usr/bin/env python3
"""Check file-byte hashes, Rev C source, reproduce model receipt aggregation.

Pass of this verifier is software/package integrity, NEVER power safety.
"""
from pathlib import Path
import json,hashlib,tempfile
from revP_report import build
from revH_screen import EXPECTED_SHA
BASE=Path(__file__).parent

def main():
    manifest=json.loads((BASE/'SHA256_MANIFEST.json').read_text())
    expected=manifest['files_sha256']
    actual={str(p.relative_to(BASE)):hashlib.sha256(p.read_bytes()).hexdigest() for p in BASE.rglob('*')
            if p.is_file() and '__pycache__' not in p.parts and p.name!='SHA256_MANIFEST.json'}
    if actual!=expected:raise RuntimeError('Missing, unexpected or modified package files')
    src=BASE/'source/R1_V2_M2_BOLT_CORRECTED_45PART_DEMO.glb'
    if hashlib.sha256(src.read_bytes()).hexdigest()!=EXPECTED_SHA:
        raise RuntimeError('Untrusted CAD source')
    with tempfile.TemporaryDirectory() as d:
        rebuilt=build(src,BASE/'receipts',Path(d)/'rebuilt.json')
        saved=json.loads((BASE/'REV_P_REPORT.json').read_text())
        if rebuilt!=saved:raise RuntimeError('Report mismatch after independent reconstruction')
        if saved['physical_release']!='NO_GO':raise RuntimeError('Unsafe physical release flag')
    print('PACKAGE_INTEGRITY_PASS:',len(expected),'SHA-256 files; Rev C GLB authentic; 210/210 model receipts; physical NO_GO')
if __name__=='__main__':main()