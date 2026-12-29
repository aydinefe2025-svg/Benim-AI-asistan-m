"""Absolute irradiance/ambient-temperature guard; FHC retrospective, not independent certification."""
import json,pathlib
import numpy as np
import pandas as pd
from guard import classify
from evaluate_fhc_paired import PINS,power
from evaluate_fhc_transfer import download
from evaluate_fhc_temporal import smooth

def env(g,t):
    return np.isfinite(g)&np.isfinite(t)&(g>=200)&(g<=1400)&(t>=-40)&(t<=65)
def fit(g,t,p,q,mask):
    out={}
    for lo in range(200,1401,100):
        for temp in range(-40,66,5):
            m=mask&env(g,t)&(g>=lo)&(g<lo+100)&(t>=temp)&(t<temp+5)&np.isfinite(p)&np.isfinite(q)&(p>0)&(q>0)
            if m.sum()>=100:
                out[(lo,temp)]=(float(np.median(p[m]/g[m])),float(np.median(q[m]/g[m])))
    return out
def predict(model,g,t,p,q):
    v=env(g,t)&np.isfinite(p)&np.isfinite(q)&(p>=0)&(q>=0)
    x=np.full(len(g),np.nan);y=x.copy()
    for (lo,temp),(a,b) in model.items():
        m=v&(g>=lo)&(g<lo+100)&(t>=temp)&(t<temp+5)
        x[m]=a*g[m];y[m]=b*g[m]
    return x,y
def evaluate(train,test):
    for f in (train,test):
        f["timestamp"]=pd.to_datetime(f.timestamp,errors="raise")
        assert f.timestamp.is_monotonic_increasing and not f.timestamp.duplicated().any()
        assert "T_o" in f.columns
    assert set(train.anomaly_class)=={0}
    n=len(test);cut=n//5;ix=np.arange(n);ref=train.set_index("timestamp").reindex(test.timestamp)
    assert test.timestamp.isin(train.timestamp).all()
    normal=test.anomaly_class.to_numpy()==0;commission=(ix<cut)&normal;review=ix>=cut
    g=test.SolRad.to_numpy(float);t=test.T_o.to_numpy(float);h=ref.SolRad.to_numpy(float);u=ref.T_o.to_numpy(float)
    times=test.timestamp.astype("int64").to_numpy();cadence=int(pd.Series(np.diff(times[:cut])).mode().iloc[0]);assert cadence==30000000000
    result=[]
    for a,b in ((1,2),(3,4)):
        p,q=power(test,a),power(test,b);r,s=power(ref,a),power(ref,b)
        a1,b1=predict(fit(g,t,p,q,commission),g,t,p,q)
        a2,b2=predict(fit(h,u,r,s,ix<cut),h,u,r,s)
        valid=np.logical_and.reduce([np.isfinite(x) for x in (a1,b1,a2,b2)])&(a1>0)&(b1>0)&(a2>0)&(b2>0)
        eligible=review&normal&env(g,t)&env(h,u)&np.logical_and.reduce([np.isfinite(x)&(x>=0) for x in (p,q,r,s)])
        m=eligible&valid
        if not m.any():
            result.append({"pair":[a,b],"coverage":0,"all_gates":False,"reason":"no joint calibration support"});continue
        cases={}
        for tf,rf,expect in ((1.,1.,"NORMAL"),(.8,1.,"TARGET_LOW"),(1.,.8,"REFERENCE_LOW"),(.8,.8,"BOTH_LOW"),(.6,.6,"BOTH_LOW"),(0.,0.,"BOTH_LOW")):
            x=p.copy();y=q.copy();z=r.copy();w=s.copy()
            x[review]*=tf;y[review]*=tf;z[review]*=rf;w[review]*=rf
            # Each site's independent expected powers are frozen before review.
            with np.errstate(divide="ignore",invalid="ignore"):
                ts=np.maximum(x/a1,y/b1);rs=np.maximum(z/a2,w/b2)
            ts=smooth(ts,valid,times,cadence,cut);rs=smooth(rs,valid,times,cadence,cut)
            # Verify classifier and vectorized boundary agree on every supported review row.
            state=np.full(n,"UNAVAILABLE",dtype="<U13")
            state[valid]="NORMAL";state[valid&(ts<.9)]="TARGET_LOW";state[valid&(rs<.9)]="REFERENCE_LOW";state[valid&(ts<.9)&(rs<.9)]="BOTH_LOW"
            for k in np.flatnonzero(m):
                assert classify([ts[k]]*2,[rs[k]]*2,[1,1],[1,1])==state[k]
            cases[f"{tf},{rf}"]={"expected":expect,"correct_fraction":float(np.mean(state[m]==expect)),"counts":{c:int(np.sum(state[m]==c)) for c in ("NORMAL","TARGET_LOW","REFERENCE_LOW","BOTH_LOW","UNAVAILABLE")}}
        coverage=float(m.sum()/eligible.sum())
        gates={"normal_false_alarm_le_1_5pct":cases["1.0,1.0"]["correct_fraction"]>=.985,"both_20pct_ge_90pct":cases["0.8,0.8"]["correct_fraction"]>=.90,"both_40pct_ge_95pct":cases["0.6,0.6"]["correct_fraction"]>=.95,"both_total_100pct":cases["0.0,0.0"]["correct_fraction"]==1.,"joint_coverage_ge_95pct":coverage>=.95}
        result.append({"pair":[a,b],"eligible":int(eligible.sum()),"supported":int(m.sum()),"coverage":coverage,"cases":cases,"gates":gates,"all_gates":all(gates.values())})
    return {"pairs":result,"all_pairs_pass":all(x["all_gates"] for x in result),"deployment_authorized":False,"limits":"Previously inspected FHC. Fixed 0.9 threshold, 100 W/m2 and 5 C bins, minimum 100 positive commissioning observations. Temperature is ambient, not cell temperature. Both-site loss is synthetic; shared irradiance sensor bias, curtailment, sensor drift and weather/model error are not distinguishable by this guard alone. No physical control."}
if __name__=="__main__":
    frames,files=download()
    assert {k:v["sha256"] for k,v in files.items()}==PINS
    result=evaluate(*frames);result["source_sha256"]=PINS
    pathlib.Path("EPS_ABSOLUTE_GUARD.json").write_text(json.dumps(result,indent=2,allow_nan=False))
    print(json.dumps(result,indent=2,allow_nan=False))
