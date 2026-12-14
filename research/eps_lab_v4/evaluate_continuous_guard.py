"""Continuous commissioning-only expected power; exploratory on already inspected FHC data."""
import json,pathlib
import numpy as np
import pandas as pd
from evaluate_fhc_transfer import download
from evaluate_fhc_paired import PINS,power
from evaluate_fhc_temporal import smooth
from evaluate_absolute_guard import env
def features(g,t,h):
    x=(g-600)/400;y=(t-25)/20;z=(h-12)/6
    return np.column_stack((np.ones(len(g)),x,y,z,x*x,z*z,x*z))
def fit(g,t,h,p,mask):
    m=mask&env(g,t)&np.isfinite(p)&(p>10)
    assert m.sum()>=200
    X=features(g[m],t[m],h[m]);Y=np.log(p[m]/g[m])
    # Frozen ridge penalty; robust residual trimming on commissioning only.
    reg=np.diag([0.,10.,10.,10.,10.,10.,10.])
    for k in range(3):
        b=np.linalg.solve(X.T@X+reg,X.T@Y)
        e=Y-X@b
        if k<2:
            keep=np.abs(e-np.median(e))<=max(.08,3*1.4826*np.median(np.abs(e-np.median(e))))
            X=X[keep];Y=Y[keep]
    return b
def expected(b,g,t,h):
    with np.errstate(over="ignore",invalid="ignore"):
        return g*np.exp(features(g,t,h)@b)
def evaluate(train,test):
    for f in (train,test):
        f["timestamp"]=pd.to_datetime(f.timestamp,errors="raise")
        assert f.timestamp.is_monotonic_increasing and not f.timestamp.duplicated().any()
    assert set(train.anomaly_class)=={0}
    n=len(test);cut=n//5;ix=np.arange(n);ref=train.set_index("timestamp").reindex(test.timestamp)
    assert test.timestamp.isin(train.timestamp).all()
    normal=test.anomaly_class.to_numpy()==0;review=ix>=cut
    # Earlier 10% fit, following 10% calibration, review untouched during fit.
    fitmask=(ix<cut//2)&normal;calmask=(ix>=cut//2)&(ix<cut)&normal
    g=test.SolRad.to_numpy(float);t=test.T_o.to_numpy(float);h=ref.SolRad.to_numpy(float);u=ref.T_o.to_numpy(float)
    hour=test.timestamp.dt.hour.to_numpy()+test.timestamp.dt.minute.to_numpy()/60
    times=test.timestamp.astype("int64").to_numpy();cadence=int(pd.Series(np.diff(times[:cut])).mode().iloc[0]);assert cadence==30000000000
    results=[]
    for a,b in ((1,2),(3,4)):
        p,q=power(test,a),power(test,b);r,s=power(ref,a),power(ref,b)
        eligible=env(g,t)&env(h,u)&np.logical_and.reduce([np.isfinite(x)&(x>=0) for x in (p,q,r,s)])
        powers=[p,q,r,s];pred=[]
        for k,(gg,tt) in enumerate(((g,t),(g,t),(h,u),(h,u))):
            pred.append(expected(fit(gg,tt,hour,powers[k],fitmask),gg,tt,hour))
        valid=eligible&np.logical_and.reduce([np.isfinite(x)&(x>0) for x in pred])
        def scores(tf,rf):
            x,y,z,w=[x.copy() for x in powers]
            x[review]*=tf;y[review]*=tf;z[review]*=rf;w[review]*=rf
            with np.errstate(divide="ignore",invalid="ignore"):
                a=np.maximum(x/pred[0],y/pred[1]);b=np.maximum(z/pred[2],w/pred[3])
            a[~valid]=np.nan;b[~valid]=np.nan
            return smooth(a,valid,times,cadence,cut),smooth(b,valid,times,cadence,cut)
        a0,b0=scores(1.,1.);cal=calmask&valid;assert cal.sum()>=100
        # 0.5% per-channel calibration budget, cap at 90% expected power.
        at=min(.9,float(np.quantile(a0[cal],.005,method="lower")));bt=min(.9,float(np.quantile(b0[cal],.005,method="lower")))
        m=review&normal&valid;assert m.any();cases={}
        for tf,rf in ((1.,1.),(.8,1.),(1.,.8),(.8,.8),(.6,.6),(0.,0.)):
            aa,bb=scores(tf,rf)
            ta=aa[m]<at;ra=bb[m]<bt
            cases[f"{tf},{rf}"]={"NORMAL":float(np.mean(~ta&~ra)),"TARGET_LOW":float(np.mean(ta&~ra)),"REFERENCE_LOW":float(np.mean(~ta&ra)),"BOTH_LOW":float(np.mean(ta&ra))}
        cov=float(m.sum()/(review&normal&eligible).sum())
        gates={"normal_false_alarm_le_1_5pct":cases["1.0,1.0"]["NORMAL"]>=.985,"both_20pct_ge_90pct":cases["0.8,0.8"]["BOTH_LOW"]>=.9,"both_40pct_ge_95pct":cases["0.6,0.6"]["BOTH_LOW"]>=.95,"both_total_100pct":cases["0.0,0.0"]["BOTH_LOW"]==1.,"joint_coverage_ge_95pct":cov>=.95}
        results.append({"pair":[a,b],"thresholds":[at,bt],"calibration_rows":int(cal.sum()),"supported":int(m.sum()),"coverage":cov,"cases":cases,"gates":gates,"all_gates":all(gates.values())})
    return {"pairs":results,"all_pairs_pass":all(x["all_gates"] for x in results),"deployment_authorized":False,"limits":"Retrospective FHC review reused; polynomial GHI/ambient temperature/clock hour model extrapolation not a certified physical reference, no independent irradiance sensor health evidence. Synthetic shared losses. Fixed penalty and calibration budget, not tuned on review; failures retained."}
if __name__=="__main__":
    frames,files=download()
    assert {k:v["sha256"] for k,v in files.items()}==PINS
    result=evaluate(*frames);result["source_sha256"]=PINS
    pathlib.Path("EPS_CONTINUOUS_GUARD.json").write_text(json.dumps(result,indent=2,allow_nan=False))
    print(json.dumps(result,indent=2,allow_nan=False))
