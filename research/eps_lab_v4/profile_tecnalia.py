"""Read verified publisher CSV headers and structural metadata without opening measurement values/labels."""
import csv,hashlib,io,json,pathlib,subprocess
from collections import Counter
p=pathlib.Path("TECNALIA.rar")
assert hashlib.sha256(p.read_bytes()).hexdigest()=="2bdf42ae6a151048d3f233e49909ff8f418eb2df10ed7a4ce9b2da3549963ac0"
names=[f"TECNALIA/data_{x}/data_{x}.csv" for x in ("Atersa","JaSolar3","NingboSolar","Photowatt","TrinaSolar")]+["TECNALIA/Electric_information_TECNALIA.csv","TECNALIA/Meteo_information_TECNALIA.csv"]
report={}
for name in names:
    b=subprocess.run(["7z","x","-so",str(p),name],check=True,capture_output=True).stdout
    assert 0<len(b)<7_000_000
    try: s=b.decode("utf-8-sig")
    except UnicodeDecodeError:s=b.decode("cp1252")
    dialect=csv.Sniffer().sniff(s[:8192],delimiters=",;\t")
    rows=csv.reader(io.StringIO(s),dialect)
    header=next(rows)
    widths=Counter(len(r) for r in rows)
    report[name]={"sha256":hashlib.sha256(b).hexdigest(),"header":header,"delimiter":dialect.delimiter,"row_width_counts":dict(widths),"rows":sum(widths.values())}
    if "/data_" not in name:report[name]["publisher_metadata"]=s
receipt={"files":report,"measurement_values_not_exported":True,"physical_acceptance":False}
pathlib.Path("EPS_TECNALIA_SCHEMA.json").write_text(json.dumps(receipt,indent=2,ensure_ascii=False))
print(json.dumps(receipt,indent=2,ensure_ascii=False))
