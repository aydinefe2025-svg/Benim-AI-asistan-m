from pathlib import Path
import hashlib,json,sys
root=Path(__file__).resolve().parent
manifest=json.loads((root/'SHA256_MANIFEST.json').read_text())
fail=[]
for fn,digest in manifest.items():
    f=root/fn
    if not f.is_file() or hashlib.sha256(f.read_bytes()).hexdigest()!=digest:
        fail.append(fn)
result=json.loads((root/'REV_Q_RESULT.json').read_text())
if result.get('physical_release')!='NO_GO' or result.get('hardware_energization_authorized') is not False:
    fail.append('physical gate')
if result.get('model_solid_status')!='MODEL_SOLID_SEPARATION_CONDITIONALLY_SUPPORTED' or len(result.get('containment_reference_checks',[]))!=10:
    fail.append('model/receipt')
print(json.dumps({'checked_files':len(manifest),'invalid':fail,'physical_release':'NO_GO'},indent=2))
sys.exit(1 if fail else 0)