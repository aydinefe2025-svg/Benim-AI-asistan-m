"""Synchronized healthy reference candidate. Retrospective target commissioning, not blind validation."""
import json,pathlib
import numpy as np
import pandas as pd
from evaluate_fhc_transfer import download
import common_loss as fixed
import common_loss_calibrated as calibrated

PINS={"train.csv":"fc51a4b05436ce439c4971fe0520953ddfc5c34da964e9e8c86a559f16c11735","test.csv":"d609b670337f80f7e3e2df31363acba8e650ccabae3f8b52332bdb4636977760"}

def power(frame,k):
    v=frame[f"S{k}_V"].to_numpy(float);i=frame[f"S{k}_A"].to_numpy(float)
    ok=np.isfinite(v)&np.isfinite(i)&(v>=0)&(i>=0)
    with np.errstate(over="ignore",invalid="ignore"):
        p=v*i
    return np.where(ok&np.isfinite(p),p,np.nan)

def status(p,q,r,s,g,h,gains,threshold):
    valid=np.logical_and.reduce([np.isfinite(x) for x in (p,q,r,s,g,h)])
    valid&=(p>=0)&(q>=0)&(r>=10)&(s>=10)&(g>=200)&(g<=1400)&(h>=200)&(h<=1400)
    score=np.full(len(g),np.nan)
    score[valid]=np.maximum(p[valid]/r[valid]/gains[0],q[valid]/s[valid]/gains[1])
    return valid,valid&(score<threshold),score

def evaluate(train,test):
    for frame in (train,test):
        frame["timestamp"]=pd.to_datetime(frame.timestamp,errors="raise")
        assert frame.timestamp.is_monotonic_increasing and not frame.timestamp.duplicated().any()
    assert set(train.anomaly_class)=={0}
    n=len(test);cut=n//5
    ref=train.set_index("timestamp").reindex(test.timestamp)
    paired=test.timestamp.isin(train.timestamp).to_numpy()
    g=test.SolRad.to_numpy(float);h=ref.SolRad.to_numpy(float)
    normal=test.anomaly_class.to_numpy()==0
    commission=(np.arange(n)<cut)&normal;review=np.arange(n)>=cut
    out=[]
    for a,b in ((1,2),(3,4)):
        p,q=power(test,a),power(test,b);r,s=power(ref,a),power(ref,b)
        base_valid,_,_=status(p,q,r,s,g,h,(1.,1.),.9)
        known=commission&base_valid&(p>0)&(q>0)
        ix=np.flatnonzero(known);fit_ix,cal_ix=np.split(ix,[len(ix)//2])
        eligible=review&normal&calibrated.valid(g,p,q)
        if len(fit_ix)<100 or len(cal_ix)<100 or not eligible.any():
            out.append({"pair":[a,b],"status":"INSUFFICIENT_SYNCHRONIZED_COMMISSIONING","commissioning_rows":int(known.sum()),"eligible_normal_rows":int(eligible.sum()),"all_gates":False})
            continue
        gains=(float(np.median(p[fit_ix]/r[fit_ix])),float(np.median(q[fit_ix]/s[fit_ix])))
        _,_,cal_score=status(p,q,r,s,g,h,gains,.9)
        threshold=min(.9,float(np.quantile(cal_score[cal_ix],.01,method="lower")))
        valid,alarm,_=status(p,q,r,s,g,h,gains,threshold)
        m=eligible&valid
        if not m.any():
            out.append({"pair":[a,b],"status":"NO_SUPPORTED_REVIEW","all_gates":False});continue
        train_g=train.SolRad.to_numpy(float)
        b0=fixed.fit(train_g,power(train,a),power(train,b))
        b1=calibrated.fit(train_g,power(train,a),power(train,b))
        cases={}
        for f in (1.,.9,.8,.6,.4,0.):
            v,z,_=status(p*f,q*f,r,s,g,h,gains,threshold)
            assert np.array_equal(v,valid)
            x=fixed.predict(b0,g,p*f,q*f);y=calibrated.predict(b1,g,p*f,q*f)
            common=m&((x!="UNAVAILABLE")|(y!="UNAVAILABLE"))
            cases[str(f)]={"rate":float(z[m].mean()),"count":int(z[m].sum()),"baseline_rate_same_rows":float(((x=="COMMON_LOW")|(y=="COMMON_LOW"))[common].mean()) if common.any() else None,"baseline_comparable_rows":int(common.sum())}
        c=float(m.sum()/eligible.sum())
        gates={"normal_false_alarm_le_1_5pct":cases["1.0"]["rate"]<=.015,"synthetic_20pct_ge_90pct":cases["0.8"]["rate"]>=.90,"synthetic_40pct_ge_95pct":cases["0.6"]["rate"]>=.95,"synthetic_total_100pct":cases["0.0"]["rate"]==1.,"daylight_coverage_ge_95pct":c>=.95}
        actual={}
        for k in sorted(set(test.anomaly_class)):
            mask=review&(test.anomaly_class.to_numpy()==k);supported=mask&valid
            actual[str(k)]={"rows":int(mask.sum()),"supported":int(supported.sum()),"alarms":int((supported&alarm).sum())}
        out.append({"pair":[a,b],"gains":gains,"threshold":threshold,"commissioning_fit":len(fit_ix),"commissioning_cal":len(cal_ix),"eligible_normal":int(eligible.sum()),"supported_normal":int(m.sum()),"coverage":c,"cases":cases,"actual_labels":actual,"gates":gates,"all_gates":all(gates.values())})
    return {"matched_timestamps":int(paired.sum()),"test_rows":n,"commissioning_cut_row":cut,"pairs":out,"all_pairs_pass":all(x["all_gates"] for x in out),"deployment_authorized":False,"limits":"Exact timestamp healthy twin required, minimum 10 W each reference and daylight. Target first 20 percent normal-labelled commissioning only; no target review labels in fit. Previously viewed dataset, not fresh blind site. Synthetic equal loss targets not actual physical fault classification; simultaneous faults in both plants can be missed."}

def tests():
    a=np.array
    p=a([100.,80.,0.,100.,100.,100.]);q=a([100.,80.,0.,80.,100.,100.])
    r=a([100.,100.,100.,100.,0.,np.nan]);s=np.full(6,100.);g=np.full(6,800.)
    valid,alarm,_=status(p,q,r,s,g,g,(1.,1.),.9)
    assert valid.tolist()==[True,True,True,True,False,False]
    assert alarm.tolist()==[False,True,True,False,False,False]
    print("Paired reference boundary checks passed")

if __name__=="__main__":
    tests()
    frames,files=download()
    assert {k:v["sha256"] for k,v in files.items()}==PINS
    result=evaluate(*frames);result["source_sha256"]=PINS
    pathlib.Path("EPS_FHC_PAIRED.json").write_text(json.dumps(result,indent=2,allow_nan=False))
    print(json.dumps(result,indent=2,allow_nan=False))
