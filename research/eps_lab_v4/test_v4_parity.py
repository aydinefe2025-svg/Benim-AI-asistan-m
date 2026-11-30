"""Compare V4 JS detector to accepted Python filter using pinned FHC source, not a new blind test."""
import json,subprocess,pathlib
import numpy as np
import pandas as pd
from evaluate_fhc_paired import PINS,power,status
from evaluate_fhc_transfer import download
from evaluate_fhc_temporal import smooth
def main():
    (train,test),files=download()
    assert {k:v["sha256"] for k,v in files.items()}==PINS
    for f in (train,test):
        f["timestamp"]=pd.to_datetime(f.timestamp,errors="raise")
        assert f.timestamp.is_monotonic_increasing and not f.timestamp.duplicated().any()
    assert set(train.anomaly_class)=={0}
    n=len(test);cut=n//5;ix=np.arange(n)
    times=test.timestamp.astype("int64").to_numpy()
    cadence=int(pd.Series(np.diff(times[:cut])).mode().iloc[0]);assert cadence==30000000000
    ref=train.set_index("timestamp").reindex(test.timestamp)
    g=test.SolRad.to_numpy(float);h=ref.SolRad.to_numpy(float)
    def value(x):return float(x) if np.isfinite(x) else None
    count=0
    for a,b in ((1,2),(3,4)):
        p,q=power(test,a),power(test,b);r,s=power(ref,a),power(ref,b)
        valid,_,_=status(p,q,r,s,g,h,(1.,1.),.9)
        known=(ix<cut)&(test.anomaly_class.to_numpy()==0)&valid&(p>0)&(q>0)
        fit,cal=np.split(np.flatnonzero(known),[int(known.sum())//2])
        gains=(float(np.median(p[fit]/r[fit])),float(np.median(q[fit]/s[fit])))
        v,_,raw=status(p,q,r,s,g,h,gains,.9)
        med=smooth(raw,v,times,cadence,cut)
        cm=np.zeros(n,bool);cm[cal]=True;keep=np.zeros(n,bool);keep[4:]=np.lib.stride_tricks.sliding_window_view(cm,5).all(axis=1)
        threshold=min(.9,float(np.quantile(med[keep],.01,method="lower")));assert threshold==.9
        for factor in (1.,.8):
            x=p.copy();y=q.copy();x[cut:]*=factor;y[cut:]*=factor
            v,_,raw=status(x,y,r,s,g,h,gains,.9)
            med=smooth(raw,v,times,cadence,cut)
            expected=np.where(~v,"UNAVAILABLE",np.where(med<threshold,"COMMON_LOW","NO_COMMON_LOW"))
            rows=[[value(x[k]),value(y[k]),value(r[k]),value(s[k]),value(g[k]),value(h[k]),int(times[k]//1000000),expected[k],bool(k==cut)] for k in range(n)]
            subprocess.run(["node",str(pathlib.Path(__file__).with_name("test_v4_parity.cjs"))],input=json.dumps({"gains":gains,"rows":rows},allow_nan=False),text=True,check=True)
            count+=n
    print("PASS total source-derived parity",count)
if __name__=="__main__":main()
