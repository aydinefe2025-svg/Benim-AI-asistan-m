"""Longer-prefix feasibility and paired holdout audit, not a physical certificate.
The same target indices are scored for all durations. Duration-specific
coverage and calibration cost are reported separately; no hindsight selector.
"""
import pathlib,sys,json,hashlib,statistics
import numpy as np
import replay as r
import passive_nonlinear as pn
import feedback_identifiability as fi
ROOT=pathlib.Path(sys.argv[1]);OUT=pathlib.Path(sys.argv[2])
DURATIONS=(5,6,7,8,9)
def masks(t,start,end):
    common=t>=start+max(DURATIONS)
    if end<=start+max(DURATIONS) or not common.any():raise ValueError("insufficient pulse duration")
    return common
def selftest():
    t=np.arange(1000)*.1
    common=masks(t,20,29.98)
    assert np.flatnonzero(common)[0]==290
    assert all(np.all(t[common]>=20+d) for d in DURATIONS)
    assert np.sum(common)==710
    assert np.any(common & (t<29.98))
    try:masks(t,20,28)
    except ValueError:pass
    else:raise AssertionError("short pulse accepted")
    print("Matched target and insufficient pulse checks passed")
def score(p,v,mask):
    return pn.scores(p[mask],v[mask])
def run(p):
    t,i,v,bv,n=r.records(p)
    dis=np.flatnonzero(i<-3);start=float(t[dis[0]]);end=float(t[dis[-1]])
    common=masks(t,start,end)
    rest=common&(i>=-3);load=common&(i<-3)
    if not rest.any() or not load.any():raise ValueError("missing phase")
    old=r.gate(t,i,v,False);res=r.stable_gate(t,i,v,old,5.)
    X,Z=r.design(t,i);D=Z[:,:-1];dq=r.integral(t,np.maximum(-i,0));J=np.column_stack([D,np.minimum(i,0)*dq])
    legacy={"frozen":X,"local_2RC":X,"direction_curvature":Z}[old["choice"]]@np.array(old["params"])
    pred={"frozen":X,"local_2RC":X,"direction_only":D,"direction_charge_resistance":J}[res["choice"]]@np.array(res["params"])
    ww=np.clip((-i-3)/1,0,1);ww=ww*ww*(3-2*ww);blend=legacy+ww*(pred-legacy)
    A=pn.matrices(t,i)[(.5,10.,1)]
    target=min(int(dis[-1])+1,len(t)-1)
    o={"initial_V":bv,"raw_rows":n,"pulse_start_s":start,"pulse_end_s":end,"common_points":int(common.sum()),"original_5s_points":int((t>=start+5).sum()),"base":{"all":score(blend,v,common),"rest":score(blend,v,rest),"load":score(blend,v,load)},"duration":{}}
    for d in DURATIONS:
        cut=start+d
        pred,choice=pn.choose(t,i,v,cut)
        w=fi.interval_witness(A,v,np.flatnonzero(t<cut),target)
        own=t>=cut
        o["duration"][str(d)]={"choice":choice,"all":score(pred,v,common),"rest":score(pred,v,rest),"load":score(pred,v,load),"own_holdout":score(pred,v,own),"own_base":score(blend,v,own),"witness":w}
    return o
def main():
    selftest()
    files=sorted(ROOT.glob("HPPCs/Batch*/*.csv"));assert len(files)==254
    train=[p for p in files if p.parent.name=="Batch19"];assert len(train)==8
    lo=min(r.records(p,True) for p in train)
    low=[p for p in files if p not in train and r.records(p,True)<lo];assert len(low)==24
    # Batch20 was prior transfer; not a new blind physical holdout.
    controls=[p for p in files if p.parent.name=="Batch20"];assert len(controls)==8
    rows=[]
    for group,paths in (("low",low),("control",controls)):
        for p in paths:
            x={"group":group,"member":p.relative_to(ROOT).as_posix(),"sha256":hashlib.sha256(p.read_bytes()).hexdigest()}
            try:x.update(run(p));x["status"]="evaluated"
            except (ValueError,AssertionError,IndexError,RuntimeError,np.linalg.LinAlgError) as e:x.update(status="rejected",reason=type(e).__name__+": "+str(e)[:200])
            rows.append(x);print("TRACE",x["member"],x["status"],x.get("reason",""),flush=True)
    summary={}
    for group in ("low","control"):
        rr=[x for x in rows if x["group"]==group];valid=[x for x in rr if x["status"]=="evaluated"]
        s={"expected":len(rr),"evaluated":len(valid),"rejected":len(rr)-len(valid),"durations":{}}
        if valid:
            def agg(a):return {"max_mV":max(x["max"] for x in a),"mean_MAE_mV":statistics.mean(x["mae"] for x in a),"points":sum(x["n"] for x in a),"over50":sum(x["over50"] for x in a)}
            s["base"]={phase:agg([x["base"][phase] for x in valid]) for phase in ("all","rest","load")}
            s["original_5s_points"]=sum(x["original_5s_points"] for x in valid)
            for d in DURATIONS:
                q=[x["duration"][str(d)] for x in valid]
                z={phase:agg([x[phase] for x in q]) for phase in ("all","rest","load","own_holdout","own_base")}
                z["worsened_common"]=sum(a["all"]["mae"]>x["base"]["all"]["mae"]+1e-9 for a,x in zip(q,valid))
                z["worsened_own"]=sum(a["own_holdout"]["mae"]>a["own_base"]["mae"]+1e-9 for a in q)
                z["worsened_rest"]=sum(a["rest"]["mae"]>x["base"]["rest"]["mae"]+1e-9 for a,x in zip(q,valid))
                w=[a["witness"] for a in q];finite=[a for a in w if a["status"]=="finite"]
                z["witness"]={"finite":len(finite),"over100":sum(a["width_mV"]>100 for a in finite),"max_width_mV":max((a["width_mV"] for a in finite),default=None)}
                z["research_gate_pass"]=bool(len(valid)==len(rr) and z["all"]["max_mV"]<=50 and z["own_holdout"]["max_mV"]<=50 and z["worsened_common"]==0 and z["worsened_own"]==0 and z["worsened_rest"]==0)
                assert z["all"]["points"]==s["base"]["all"]["points"]
                s["durations"][str(d)]=z
        summary[group]=s
    coverage_ok=all(s["evaluated"]==s["expected"] for s in summary.values())
    accepted=[d for d in DURATIONS if all(s["durations"].get(str(d),{}).get("research_gate_pass",False) for s in summary.values())]
    report={"coverage_pass":coverage_ok,"research_gate_pass":bool(accepted),"accepted_durations_s":accepted,"scope":"exploratory 32 already observed same-archive traces; duration tradeoff on common target and own holdout; known current; physical release forbidden","summary":summary,"results":rows,"physical_release_allowed":False}
    OUT.mkdir(parents=True,exist_ok=True);p=OUT/"longer_prefix.json";p.write_text(json.dumps(report,indent=2,allow_nan=False))
    print("SUMMARY",json.dumps(summary),flush=True);print("SHA256",hashlib.sha256(p.read_bytes()).hexdigest(),flush=True)
    print("ACCEPTANCE",json.dumps({"coverage_pass":coverage_ok,"research_gate_pass":bool(accepted),"accepted_durations_s":accepted}),flush=True)
    if not coverage_ok:raise SystemExit("FAIL: incomplete experimental coverage")
    if not accepted:raise SystemExit("FAIL: no duration passes all research acceptance criteria")
if __name__=="__main__":main()
