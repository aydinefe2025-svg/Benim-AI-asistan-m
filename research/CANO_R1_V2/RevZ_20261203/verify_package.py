#!/usr/bin/env python3
import hashlib,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent
manifest=json.loads((ROOT/'SHA256_MANIFEST.json').read_text())
assert isinstance(manifest.get('files'),dict) and len(manifest['files'])>=12
for name,expected in manifest['files'].items():
    p=ROOT/name
    if not p.is_file() or hashlib.sha256(p.read_bytes()).hexdigest()!=expected:
        print('FAIL: missing/changed '+name,file=sys.stderr);sys.exit(1)
report=json.loads((ROOT/'output/REV_Z_KEYED_HUB_GATE.json').read_text())
if report.get('physical_robot_release')!='NO_GO' or report.get('energization_authorized') is not False:
    print('FAIL: unsafe release',file=sys.stderr);sys.exit(1)
print(f'PASS: {len(manifest["files"])} pinned files; physical NO_GO')