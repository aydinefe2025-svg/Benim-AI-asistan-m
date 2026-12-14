"""Research-only causal passive multi-timescale polarization model.
All coefficients fit on measured prefix only; future current is conditional input.
No independent cell identity/temperature/instrument or unknown-current certification.
"""
import pathlib,sys,hashlib,json,statistics,math
import numpy as np
from scipy.optimize import nnls
import replay as r
ROOT=pathlib.Path(sys.argv[1]); OUT=pathlib.Path(sys.argv[2])
def scores(p,v):
    e=1000*(p-v)
    if not len(e) or not np.isfinite(e).all():raise ValueError("invalid residual")
    return dict(mae=float(np.mean(abs(e))),max=float(np.max(abs(e))),n=len(e),over50=int(np.sum(abs(e)>50)))
def fit(A,y,mask,penalty):
    a=A[mask];b=y[mask]
    if not len(b):raise ValueError("empty fit")
    scale=np.linalg.norm(a,axis=0)
    active=scale>1e-12
    if not np.any(active):raise ValueError("rank zero")
    D=a[:,active]/scale[active]
    # Ridge in normalized column units suppresses large cancelling terms.
    X=np.vstack([D,math.sqrt(penalty)*np.eye(D.shape[1])])
    z=np.r_[b,np.zeros(D.shape[1])]
    w,_=nnls(X,z,maxiter=1000)
    coef=np.zeros(A.shape[1]);coef[active]=w/scale[active]
    if not np.isfinite(coef).all() or np.any(coef<0):raise ValueError("invalid fit")
    return coef
def matrices(t,i):
    neg=np.minimum(i,0);pos=np.maximum(i,0)
    q=r.integral(t,i);dq=r.integral(t,-neg)
    # q_ref fixed in Ah, not normalized using future total charge.
    d=dq/.01
    base=[pos,neg,q,r.rc(t,i,2.562132249982305),r.rc(t,i,30.)]
    out={}
    for fast,slow in ((.1,2.562132249982305),(.5,10.),(1.,30.)):
        basic=base+[r.rc(t,neg,fast),r.rc(t,neg*d,slow)]
        out[(fast,slow,0)]=np.column_stack(basic)
        out[(fast,slow,1)]=np.column_stack(basic+[r.rc(t,neg*d*d,slow)])
        out[(fast,slow,2)]=np.column_stack(basic+[r.rc(t,neg*d*d,fast),r.rc(t,neg*d*d,slow)])
    return out
def choose(t,i,v,cut):
    # Freeze selection on two validation windows strictly before the final cut.
    designs=matrices(t,i)
    candidates=[]
    for key,A in designs.items():
        for reg in (1e-8,1e-5,1e-3):
            errors=[]
            for start,end in ((cut-2,cut-1),(cut-1,cut)):
                tr=t<start;val=(t>=start)&(t<end)
                if val.sum()<40:raise ValueError("prefix validation gap")
                coef=fit(A,v,tr,reg)
                errors.extend((A[val]@coef-v[val]).tolist())
            e=np.abs(np.asarray(errors))*1000
            candidates.append((float(np.mean(e)+.15*np.max(e)),key,reg))
    _,key,reg=min(candidates)
    A=designs[key]
    coef=fit(A,v,t<cut,reg)
    return A@coef,dict(fast_s=key[0],slow_s=key[1],nonlinear=key[2],ridge=reg,coef=coef.tolist())
def selftest():
    t=np.arange(400)*.02;i=np.zeros_like(t);i[20:340]=-4.
    A=matrices(t,i)[(.1,2.562132249982305,1)]
    # Added nonlinear states have no discontinuous reset at current interruption.
    assert abs(A[340,-1])>0 and abs(A[341,-1])<abs(A[340,-1])
    assert np.allclose(A[:300],matrices(t[:300],i[:300])[(.1,2.562132249982305,1)])
    b=A@np.linspace(.001,.004,A.shape[1]);cut=5.
    p,k=choose(t,i,b,cut)
    altered=b.copy();altered[t>=cut]=100.
    q,l=choose(t,i,altered,cut)
    assert k==l and np.array_equal(p,q)
    assert np.isfinite(p).all() and min(k["coef"])>=0
    assert scores(np.array([.05]),np.array([0.]))["over50"]==0
    assert scores(np.array([.051]),np.array([0.]))["over50"]==1
    print("Causal prefix, passive coefficient, nonlinear state continuity and threshold checks passed")
def run(p):
    t,i,v,bv,n=r.records(p)
    dis=np.flatnonzero(i<-3)
    if not len(dis) or t[dis[-1]]<=t[dis[0]]+5:raise ValueError("ineligible protocol")
    old=r.gate(t,i,v,False);res=r.stable_gate(t,i,v,old,5.)
    X,Z=r.design(t,i);D=Z[:,:-1];dq=r.integral(t,np.maximum(-i,0))
    J=np.column_stack([D,np.minimum(i,0)*dq])
    legacy={"frozen":X,"local_2RC":X,"direction_curvature":Z}[old["choice"]]@np.array(old["params"])
    pred={"frozen":X,"local_2RC":X,"direction_only":D,"direction_charge_resistance":J}[res["choice"]]@np.array(res["params"])
    ww=np.clip((-i-3)/1,0,1);ww=ww*ww*(3-2*ww);blend=legacy+ww*(pred-legacy)
    cut=res["cut_s"];test=t>=cut
    new,choice=choose(t,i,v,cut)
    # Independently test same target denominator, not a later/smaller mask.
    return {"initial_V":bv,"raw_rows":n,"choice":choice,"base":scores(blend[test],v[test]),"candidate":scores(new[test],v[test]),"peak_time_s":float(t[np.flatnonzero(test)[np.argmax(abs(new[test]-v[test]))]])}
def main():
    selftest()
    files=sorted(ROOT.glob("HPPCs/Batch*/*.csv"));assert len(files)==254
    training=[p for p in files if p.parent.name=="Batch19"];assert len(training)==8
    lo=min(r.records(p,True) for p in training)
    low=[p for p in files if p not in training and r.records(p,True)<lo];assert len(low)==24
    transfer={20,27,28,29,30,31,32,34,35,37,38,40,41,43,45,47,48}
    prior=[p for p in files if int(p.parent.name[5:]) in transfer];assert len(prior)==135
    remainder=[p for p in files if p not in training and p not in low and p not in prior];assert len(remainder)==87
    rows=[]
    for group,paths in (("low_development",low),("prior_transfer",prior),("remaining_same_archive",remainder)):
        for p in paths:
            row={"group":group,"member":p.relative_to(ROOT).as_posix(),"sha256":hashlib.sha256(p.read_bytes()).hexdigest()}
            try:row.update(run(p));row["status"]="evaluated"
            except (AssertionError,ValueError,IndexError,RuntimeError,np.linalg.LinAlgError) as e:row.update(status="rejected",reason=type(e).__name__+": "+str(e)[:200])
            rows.append(row);print("TRACE",row["member"],row["status"],flush=True)
    summary={}
    for group in ("low_development","prior_transfer","remaining_same_archive"):
        allr=[x for x in rows if x["group"]==group];valid=[x for x in allr if x["status"]=="evaluated"]
        s={"expected":len(allr),"evaluated":len(valid),"rejected":len(allr)-len(valid)}
        if valid:
            for key in ("base","candidate"):
                a=[x[key] for x in valid]
                s[key]={"max_mV":max(z["max"] for z in a),"mean_MAE_mV":statistics.mean(z["mae"] for z in a),"points":sum(z["n"] for z in a),"over50":sum(z["over50"] for z in a)}
            s["worsened"]=sum(x["candidate"]["mae"]>x["base"]["mae"]+1e-9 for x in valid)
            s["research_gate_pass"]=bool(len(valid)==len(allr) and s["candidate"]["max_mV"]<=50 and s["candidate"]["mean_MAE_mV"]<=s["base"]["mean_MAE_mV"] and s["worsened"]==0)
        summary[group]=s
    output={"scope":"exploratory same-archive, causal per-trace prefix fitting, no independent instrument or physical certification; all rejections retained","summary":summary,"results":rows,"feedback_model_changed":False,"physical_release_allowed":False}
    OUT.mkdir(parents=True,exist_ok=True);p=OUT/"passive_nonlinear.json";p.write_text(json.dumps(output,indent=2,allow_nan=False))
    print("SUMMARY",json.dumps(summary),flush=True);print("SHA256",hashlib.sha256(p.read_bytes()).hexdigest())
if __name__=="__main__":main()
