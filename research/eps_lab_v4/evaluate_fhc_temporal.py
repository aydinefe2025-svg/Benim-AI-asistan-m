"""Causal five-sample twin-reference filter; retrospective research, not field qualification."""
import json,pathlib
import numpy as np
import pandas as pd
from evaluate_fhc_paired import PINS,power,status
from evaluate_fhc_transfer import download
import common_loss_calibrated as calibrated

def smooth(score,valid,times,cadence,cut):
    # Median uses only current/past samples; never bridge a gap or split.
    out=score.copy()
    if len(score)<5:return out
    w=np.lib.stride_tricks.sliding_window_view(score,5)
    good=np.lib.stride_tricks.sliding_window_view(valid,5).all(axis=1)
    gaps=np.diff(times)==cadence
    good&=np.lib.stride_tricks.sliding_window_view(gaps,4).all(axis=1)
    end=np.arange(4,len(score))
    good&=~((end-4<cut)&(end>=cut))
    idx=end[good]
    out[idx]=np.median(w[good],axis=1)
    # An observed complete loss must never be delayed by filtering.
    out[valid&(score==0)]=0.
    return out

def tests():
    t=np.arange(8)*15;v=np.ones(8,dtype=bool)
    x=np.array([1.,1.,1.,.6,1.,0.,.8,.8])
    y=smooth(x,v,t,15,8)
    assert y[4]==1. and y[5]==0.
    z=smooth(x,v,t,15,4)
    assert z[4]==x[4] and z[6]==x[6]
    v[3]=False;x[3]=np.nan
    assert smooth(x,v,t,15,8)[6]==x[6]
    assert np.isnan(smooth(x,v,t,15,8)[3])
    t[4:]+=15
    assert smooth(x,v,t,15,8)[4]==x[4]
    print("PASS causal filter: transient, zero power, split and missing sample")

def evaluate(train,test):
    for f in (train,test):
        f["timestamp"]=pd.to_datetime(f.timestamp,errors="raise")
        assert f.timestamp.is_monotonic_increasing and not f.timestamp.duplicated().any()
    assert set(train.anomaly_class)=={0}
    n=len(test);cut=n//5;idx=np.arange(n)
    ref=train.set_index("timestamp").reindex(test.timestamp)
    times=test.timestamp.astype("int64").to_numpy()
    dt=np.diff(times[:cut]);cadence=int(pd.Series(dt).mode().iloc[0]);assert cadence>0
    g=test.SolRad.to_numpy(float);h=ref.SolRad.to_numpy(float)
    normal=test.anomaly_class.to_numpy()==0
    commissioning=(idx<cut)&normal
    review=idx>=cut
    out=[]
    for a,b in ((1,2),(3,4)):
        p,q=power(test,a),power(test,b);r,s=power(ref,a),power(ref,b)
        valid,_,_=status(p,q,r,s,g,h,(1.,1.),.9)
        eligible=review&normal&calibrated.valid(g,p,q)
        known=commissioning&valid&(p>0)&(q>0)
        fit_ix,cal_ix=np.split(np.flatnonzero(known),[int(known.sum())//2])
        assert len(fit_ix)>=100 and len(cal_ix)>=100 and eligible.any()
        gains=(float(np.median(p[fit_ix]/r[fit_ix])),float(np.median(q[fit_ix]/s[fit_ix])))
        def scores(x,y):
            v,_,raw=status(x,y,r,s,g,h,gains,.9)
            assert np.array_equal(v,valid)
            return smooth(raw,v,times,cadence,cut),raw
        med,raw=scores(p,q)
        # Calibration only on windows entirely within known normal calibration,
        # or the original instantaneous fallback where history is missing.
        cal_mask=np.zeros(n,dtype=bool);cal_mask[cal_ix]=True
        windows=np.lib.stride_tricks.sliding_window_view(cal_mask,5).all(axis=1)
        keep=np.zeros(n,dtype=bool);keep[4:]=windows
        assert keep.sum()>=100
        threshold=min(.9,float(np.quantile(med[keep],.01,method="lower")))
        original_threshold=min(.9,float(np.quantile(raw[cal_ix],.01,method="lower")))
        m=eligible&valid;assert m.any()
        cases={}
        # Stress injection starts after commissioning, never changes reference or fit.
        for f in (1.,.9,.8,.6,.4,0.):
            x=p.copy();y=q.copy();x[review]*=f;y[review]*=f
            z,o=scores(x,y);alarm=valid&(z<threshold)
            cases[str(f)]={"rate":float(alarm[m].mean()),"count":int(alarm[m].sum()),"original_same_rows":float((o[m]<original_threshold).mean())}
        c=float(m.sum()/eligible.sum())
        gates={"normal_false_alarm_le_1_5pct":cases["1.0"]["rate"]<=.015,"synthetic_20pct_ge_90pct":cases["0.8"]["rate"]>=.90,"synthetic_40pct_ge_95pct":cases["0.6"]["rate"]>=.95,"synthetic_total_100pct":cases["0.0"]["rate"]==1.,"daylight_coverage_ge_95pct":c>=.95}
        # Diagnostic bounds only: do not select or deploy threshold on review.
        normal_scores=med[m]
        low=np.sort(normal_scores)
        max_fp_threshold=float(low[int(np.floor(.015*len(low)))])
        x=p.copy();y=q.copy();x[review]*=.8;y[review]*=.8
        loss,_=scores(x,y)
        attainable=float(np.mean(loss[m]<max_fp_threshold))
        out.append({"pair":[a,b],"threshold":threshold,"original_threshold":original_threshold,"calibration_rows":int(keep.sum()),"coverage":c,"supported":int(m.sum()),"cases":cases,"gates":gates,"all_gates":all(gates.values()),"retrospective_roc_diagnostic":{"threshold_at_max_1_5pct_false_alarm":max_fp_threshold,"strict_20pct_loss_rate_at_that_threshold":attainable,"not_a_deployment_threshold":True}})
    return {"pairs":out,"all_pairs_pass":all(x["all_gates"] for x in out),"cadence_ns":cadence,"deployment_authorized":False,"limits":"Previously inspected dataset; commissioning only calibration, causal five-sample median (instantaneous fallback at gap), sustained synthetic loss, not detection latency for isolated faults. Diagnostic ROC uses review labels and is not a model fit. Both-plant faults remain a limitation."}

if __name__=="__main__":
    tests()
    frames,files=download()
    assert {k:v["sha256"] for k,v in files.items()}==PINS
    result=evaluate(*frames);result["source_sha256"]=PINS
    pathlib.Path("EPS_FHC_TEMPORAL.json").write_text(json.dumps(result,indent=2,allow_nan=False))
    print(json.dumps(result,indent=2,allow_nan=False))
