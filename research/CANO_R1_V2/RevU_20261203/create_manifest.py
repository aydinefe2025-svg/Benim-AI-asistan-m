from pathlib import Path
import hashlib,json
ROOT=Path(__file__).resolve().parent
files={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(ROOT.rglob('*')) if p.is_file() and '__pycache__' not in p.parts and p.name!='SHA256_MANIFEST.json'}
(ROOT/'SHA256_MANIFEST.json').write_text(json.dumps({'revision':'Rev U reference CAD correction','source':'45-part Rev C GLB','files':files,'physical_release':'NO_GO'},indent=2,sort_keys=True)+'\n')
print('sealed',len(files),'files')