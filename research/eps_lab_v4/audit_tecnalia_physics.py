"""TECNALIA physical consistency audit; no fault labels or assumed healthy intervals."""
import csv,hashlib,io,json,pathlib,subprocess
import numpy as np
import pandas as pd
PINS={"Atersa":"47955089675afa06311032fdc3c0c6312069dc18cacf1a18ca3ebc7179926d05","JaSolar3":"1ddb5da7751da83096f43155f18b8a7505f6bf9952c48feab3e719e9d45d4a19","NingboSolar":"78729672b8d31889abf682dad2ec220eb515b5db7f697908434767b9f314bcd6","Photowatt":"05465d10a047e9fb0bf1a0ba51bad277ff65b39773764d5225b9edf6126b6bfb","TrinaSolar":"2923fd080049867efe506cd9d1501cd83f7207a288f79256f2a1b9cd8dec87cd"}
PARAM={"Atersa":(330,-.0038),"JaSolar3":(315,-.0038),"NingboSolar":(175,-.0045),"Photowatt":(155,-.0045),"TrinaSolar":(185,-.0045)}
ARCHIVE=pathlib.Path("TECNALIA.rar")
def read(name,pin):
    b=subprocess.run(["7z","x","-so",str(ARCHIVE),name],check=True,capture_output=True).stdout
    assert hashlib.sha256(b).hexdigest()==pin
    try:s=b.decode("utf-8-sig")
    except UnicodeDecodeError:s=b.decode("cp1252")
    return pd.read_csv(io.StringIO(s),sep=";",dtype=str,keep_default_na=False)
def number(s):
    return pd.to_numeric(s.str.strip().str.replace(",",".",regex=False),errors="coerce").to_numpy(float)
def quant(x):
    x=x[np.isfinite(x)]
    return dict(zip(["p01","p05","median","p95","p99"],map(float,np.quantile(x,[.01,.05,.5,.95,.99])))) if x.size else None
def audit(name,frame):
    assert len(frame)==51921
    ts=pd.to_datetime(frame.Fecha,format="mixed",dayfirst=True,errors="coerce")
    # Ambiguous dates are not silently certified. Retain raw first/last strings.
    unique=ts.dropna().drop_duplicates().sort_values()
    delta=unique.diff().dropna().dt.total_seconds()
    v,i,p,g,t=[number(frame[k]) for k in ("Vmpp(V)","Impp(A)","Pmpp (W)","Front GPOA (W/m²)","Temp. Mod (°C)")]
    pmax,gamma=PARAM[name]
    finite=np.logical_and.reduce([np.isfinite(x) for x in (v,i,p,g,t)])
    valid=finite&(v>=0)&(i>=0)&(p>=0)&(g>=200)&(g<=1400)&(t>=-40)&(t<=100)
    measured=v*i
    comparable=valid&(p>1)
    rel=np.abs(measured[comparable]-p[comparable])/p[comparable]
    expected=pmax*g/1000*(1+gamma*(t-25))
    supported=valid&(expected>0)&np.isfinite(expected)
    ratios=p[supported]/expected[supported]
    consistency=valid&(np.abs(p-measured)<=np.maximum(1,.02*p))
    return {"rows":len(frame),"raw_date_first":frame.Fecha.iloc[0],"raw_date_last":frame.Fecha.iloc[-1],"parsed_timestamp_rows":int(ts.notna().sum()),"duplicate_timestamp_rows":int(ts.notna().sum()-unique.size),"unique_timestamps":int(unique.size),"parsed_first":str(unique.iloc[0]) if len(unique) else None,"parsed_last":str(unique.iloc[-1]) if len(unique) else None,"top_cadence_seconds":{str(k):int(v) for k,v in delta.value_counts().head(6).items()},"five_minute_metadata_expected_november_rows":8640,"daylight_valid_rows":int(valid.sum()),"power_identity_comparable_rows":int(comparable.sum()),"power_identity_rel_error":quant(rel),"daylight_power_consistent_rows":int(consistency.sum()),"stc_model_supported":int(supported.sum()),"stc_ratio_distribution":quant(ratios),"fraction_below_0_9":float(np.mean(ratios<.9)) if ratios.size else None,"fault_ground_truth_available":False}
if __name__=="__main__":
    assert hashlib.sha256(ARCHIVE.read_bytes()).hexdigest()=="2bdf42ae6a151048d3f233e49909ff8f418eb2df10ed7a4ce9b2da3549963ac0"
    meta=read("TECNALIA/Electric_information_TECNALIA.csv","be4ae2ce905fdf44a1d4387837995ce87befa057b5bffb9add9e5661e03365c3")
    assert len(meta)==5
    out={name:audit(name,read(f"TECNALIA/data_{name}/data_{name}.csv",pin)) for name,pin in PINS.items()}
    report={"modules":out,"total_rows":sum(x["rows"] for x in out.values()),"metadata_conflicts":["electric Bilbao vs meteorology coordinates 4.60971,-74.08175","declared five-minute November 2024 period vs 51921 rows per module","Voc(A) header dimensional ambiguity","no fault ground truth in measurement headers"],"physical_acceptance":False,"limits":"STC model uses manufacturer rated power and temperature coefficient with measured plane-of-array irradiance and module temperature. No fitted threshold, no assumption of healthy data, no classification of deviations as faults. Parsed date format tentative until publisher format verified."}
    pathlib.Path("EPS_TECNALIA_PHYSICS.json").write_text(json.dumps(report,indent=2,allow_nan=False))
    print(json.dumps(report,indent=2,allow_nan=False))
