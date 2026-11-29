"""FHC independent-site evaluation; fit only on healthy plant, no test tuning."""
import hashlib,io,json,pathlib,urllib.request,zipfile
import numpy as np
import pandas as pd
import common_loss as fixed
import common_loss_calibrated as calibrated

RECORD="18979877"
ROOT="https://zenodo.org/api/records/"+RECORD
def get(url):
    with urllib.request.urlopen(url,timeout=120) as r:return r.read()
def download():
    meta=json.loads(get(ROOT));assert str(meta["id"])==RECORD
    assert "Twin-Plant" in meta["metadata"]["title"]
    raw={};evidence={}
    for f in meta["files"]:
        name=f["key"]
        assert f["size"]<=100_000_000
        if not (name.lower().endswith(".csv") or name.lower().endswith(".zip")):continue
        url=f["links"]["self"];assert url.startswith("https://zenodo.org/")
        b=get(url);algorithm,digest=f["checksum"].split(":",1)
        assert len(b)==f["size"] and hashlib.new(algorithm,b).hexdigest()==digest
        evidence[name]={"publisher_checksum":f["checksum"],"sha256":hashlib.sha256(b).hexdigest(),"size":len(b)}
        if name.lower().endswith(".zip"):
            with zipfile.ZipFile(io.BytesIO(b)) as z:
                for member in z.infolist():
                    n=pathlib.PurePosixPath(member.filename).name
                    if n in ("train.csv","test.csv"):
                        assert n not in raw and member.file_size<=100_000_000
                        raw[n]=z.read(member)
        else:
            n=pathlib.PurePosixPath(name).name
            if n in ("train.csv","test.csv"):
                assert n not in raw;raw[n]=b
    assert set(raw)=={"train.csv","test.csv"}
    return [pd.read_csv(io.BytesIO(raw[n]),sep=None,engine="python") for n in ("train.csv","test.csv")],evidence
def evaluate(train,test):
    required={"timestamp","SolRad","anomaly_class"}|{f"S{k}_{x}" for k in range(1,5) for x in ("A","V")}
    for f in (train,test):
        assert required<=set(f.columns)
        t=pd.to_datetime(f["timestamp"],errors="raise")
        assert t.notna().all() and t.is_monotonic_increasing and not t.duplicated().any()
    assert set(train.anomaly_class.unique())=={0}
    assert set(test.anomaly_class.unique())<={0,1,2,3,4,5,6,7,8,9}
    assert {0,1,2,3}<=set(test.anomaly_class.unique())
    def inputs(f,a,b):
        g=f.SolRad.to_numpy(float);p=[]
        for k in (a,b):
            v=f[f"S{k}_V"].to_numpy(float);i=f[f"S{k}_A"].to_numpy(float)
            ok=np.isfinite(v)&np.isfinite(i)&(v>=0)&(i>=0)
            p.append(np.where(ok,v*i,np.nan))
        return g,*p
    results=[]
    for a,b in ((1,2),(3,4)):
        x=inputs(train,a,b);g,p,q=inputs(test,a,b)
        f0=fixed.fit(*x);f1=calibrated.fit(*x)
        assert f0 and f1
        def fusion(p,q):
            u=fixed.predict(f0,g,p,q);v=calibrated.predict(f1,g,p,q)
            return (u!="UNAVAILABLE")|(v!="UNAVAILABLE"),(u=="COMMON_LOW")|(v=="COMMON_LOW")
        valid,alarm=fusion(p,q)
        labels=test.anomaly_class.to_numpy();normal=labels==0
        eligible=calibrated.valid(g,p,q)
        cls={}
        for k in sorted(set(labels)):
            m=labels==k;n=int((m&valid).sum())
            cls[str(k)]={"rows":int(m.sum()),"supported":n,"common_low":int((m&valid&alarm).sum()),"rate":float(alarm[m&valid].mean()) if n else None}
        stress={}
        for factor in (1.,.9,.8,.6,.4,0.):
            s,z=fusion(p*factor,q*factor);assert np.array_equal(s,valid)
            m=normal&s;assert m.any()
            stress[str(factor)]=float(z[m].mean())
        cov=float((normal&valid).sum()/(normal&eligible).sum())
        gates={"normal_false_alarm_le_1_5pct":stress["1.0"]<=.015,"synthetic_20pct_ge_90pct":stress["0.8"]>=.90,"synthetic_40pct_ge_95pct":stress["0.6"]>=.95,"synthetic_total_100pct":stress["0.0"]==1.,"daylight_coverage_ge_95pct":cov>=.95}
        results.append({"pair":[a,b],"normal_daylight_coverage":cov,"normal_daylight_supported":int((normal&valid).sum()),"actual_labels":cls,"synthetic_shared_loss":stress,"gates":gates,"all_gates":all(gates.values())})
    return {"train_rows":len(train),"test_rows":len(test),"pairs":results,"all_pairs_pass":all(x["all_gates"] for x in results),"deployment_authorized":False,"limits":"New independent site; normal reference fit locally. Physical labels 1–3 describe plant-level faults, not necessarily the selected pair or shared power loss. Classes 4–9 are synthetic signal anomalies. Equal power loss injections remain synthetic. No selection of favorable pair, no test calibration."}
if __name__=="__main__":
    frames,files=download();result=evaluate(*frames)
    result.update(record=RECORD,files=files)
    pathlib.Path("EPS_FHC_TRANSFER.json").write_text(json.dumps(result,indent=2,allow_nan=False));print(json.dumps(result,indent=2))
