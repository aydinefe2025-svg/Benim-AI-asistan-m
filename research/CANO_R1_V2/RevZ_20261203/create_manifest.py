#!/usr/bin/env python3
import hashlib,json
from pathlib import Path
r=Path(__file__).resolve().parent
files={str(p.relative_to(r)):hashlib.sha256(p.read_bytes()).hexdigest()
       for p in sorted(r.rglob('*')) if p.is_file() and p.name!='SHA256_MANIFEST.json'
       and '__pycache__' not in p.parts and '_tmp_revX' not in p.parts}
(r/'SHA256_MANIFEST.json').write_text(json.dumps({'files':files},sort_keys=True,indent=2)+'\n')
print('sealed',len(files))