#!/usr/bin/env python3
from pathlib import Path
import hashlib,json
R=Path(__file__).resolve().parent
names=sorted(p for p in R.rglob('*') if p.is_file() and not any(s in p.parts for s in ('__pycache__','.pytest_cache')) and p.name not in ('SHA256_MANIFEST.json',))
out={'schema':'CANO Rev Y SHA-256 sealed evidence','files':{str(p.relative_to(R)):{'bytes':p.stat().st_size,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()} for p in names}}
(R/'SHA256_MANIFEST.json').write_text(json.dumps(out,indent=2,sort_keys=True)+'\n')
print('MANIFEST',len(names),'files')