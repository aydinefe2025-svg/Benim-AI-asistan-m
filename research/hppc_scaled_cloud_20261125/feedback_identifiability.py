"""Conditional feedback extension and open-loop prefix identifiability diagnostic.
Research only: not a physical or instrument calibration certificate.
"""
import sys,pathlib,hashlib,statistics,json
import numpy as np
from scipy.optimize import linprog
import replay as r
import frozen_transfer as f
import passive_nonlinear as pn
ROOT=pathlib.Path(sys.argv[1]);OUT=pathlib.Path(sys.argv[2])

def interval_witness(A,y,fit_idx,target_idx,extra_mV=1.):
    """Two feasible coefficient vectors in the specified nonnegative linear family.
    Tolerance is best prefix uniform residual plus 1 mV, not sensor accuracy.
    Future target voltage is never used. Unbounded is not a finite witness.
    """
    B=A[fit_idx];z=y[fit_idx]
    scale=np.linalg.norm(B,axis=0)
    scale=np.where(scale>1e-12,scale,1.)
    B=B/scale;target=A[target_idx]/scale
    n=B.shape[1]
    G=np.r_[np.c_[B,-np.ones(len(z))],np.c_[-B,-np.ones(len(z))]]
    h=np.r_[z,-z]
    opt=linprog(np.r_[np.zeros(n),1.],A_ub=G,b_ub=h,bounds=(0,None),method="highs")
    if not opt.success:return {"status":"prefix_fit_failed","solver_status":int(opt.status)}
    tol=float(opt.x[-1])+extra_mV/1000.
    G=np.r_[B,-B];h=np.r_[z+tol,-z+tol]
    witnesses=[]
    for sign in (1.,-1.):
        opt=linprog(sign*target,A_ub=G,b_ub=h,bounds=(0,None),method="highs")
        if not opt.success:return {"status":"unbounded_or_solver_failed","solver_status":int(opt.status),"prefix_tolerance_mV":1000*tol}
        coef=opt.x/scale
        prefix=float(np.max(np.abs(A[fit_idx]@coef-z)))
        if np.min(coef)<-1e-10 or prefix>tol+1e-7:raise ValueError("infeasible witness")
        witnesses.append({"prediction_V":float(A[target_idx]@coef),"prefix_max_mV":1000*prefix,"coef":coef.tolist()})
    width=1000*(witnesses[1]["prediction_V"]-witnesses[0]["prediction_V"])
    if width < -1e-5:raise ValueError("reversed bounds")
    return {"status":"finite","prefix_tolerance_mV":1000*tol,"width_mV":max(0.,width),"two_predictions_separated_over_100mV":bool(width>100.),"witnesses":witnesses}

def check():
    A=np.array([[1.,0.],[1.,0.],[1.,1.]])
    y=np.array([.1,.1,100.])
    a=interval_witness(A,y,np.array([0,1]),2)
    assert a["status"]=="unbounded_or_solver_failed" and a["solver_status"]==3
    A=np.array([[1.],[1.],[2.]])
    a=interval_witness(A,y,np.array([0,1]),2)
    assert a["status"]=="finite" and abs(a["width_mV"]-4)<1e-5
    y[-1]=-100.
    assert a==interval_witness(A,y,np.array([0,1]),2)
    print("Three synthetic identifiability checks passed")

def feedback_and_witness(p,diagnose):
    t,i,v,bv,n=r.records(p)
    old=r.gate(t,i,v,False);res=r.stable_gate(t,i,v,old,5.)
    X,Z=r.design(t,i);D=Z[:,:-1];dq=r.integral(t,np.maximum(-i,0))
    J=np.column_stack([D,np.minimum(i,0)*dq])
    legacy={"frozen":X,"local_2RC":X,"direction_curvature":Z}[old["choice"]]@np.array(old["params"])
    pred={"frozen":X,"local_2RC":X,"direction_only":D,"direction_charge_resistance":J}[res["choice"]]@np.array(res["params"])
    ww=np.clip((-i-3)/1,0,1);ww=ww*ww*(3-2*ww);blend=legacy+ww*(pred-legacy)
    m=res["phase_guard"]["memory_open_loop"];neg=np.minimum(i,0);pos=np.maximum(i,0)
    M=np.column_stack([pos,r.integral(t,i),r.rc(t,i,r.TAUS[0]),r.rc(t,i,r.TAUS[1]),r.rc(t,neg,m["fast_s"]),r.rc(t,neg*dq,m["slow_s"])])
    memory=r.FROZEN[0]*neg+M@np.array(m["params"])
    z=blend+f.weight(t,i,1.)*(memory-blend)
    cut=res["cut_s"];test=t>=cut
    o={"initial_V":bv,"raw_rows":n,"feedback":{}}
    for h in (1,5,50):
        k=np.flatnonzero(test & (np.arange(len(t))>=h));j=k-h
        if len(k)!=int(test.sum()):raise ValueError("target denominator changed")
        b=v[j]+r.FROZEN[0]*(i[k]-i[j])
        a=v[j]+z[k]-z[j] if h==50 else b.copy()
        o["feedback"][str(h)]={"base":f.metrics(b,v[k]),"fixed":f.metrics(a,v[k]),"horizon_min_s":float(np.min(t[k]-t[j])),"horizon_max_s":float(np.max(t[k]-t[j]))}
    if diagnose:
        idx=np.flatnonzero(t<cut)
        # Fixed positive time constants, fixed charge scale, no future voltage.
        A=pn.matrices(t,i)[(.5,10.,1)]
        last=int(np.flatnonzero(i<-3)[-1])
        target=min(last+1,len(t)-1)
        if target<=idx[-1]:raise ValueError("transition within calibration")
        o["identifiability"]={"family":"nonnegative fixed (.5,10s) charge-dependent states","target_time_s":float(t[target]),"target_current_A":float(i[target]),"fit_points":len(idx),"at_transition":interval_witness(A,v,idx,target)}
    return o

def main():
    check()
    files=sorted(ROOT.glob("HPPCs/Batch*/*.csv"));assert len(files)==254
    training=[p for p in files if p.parent.name=="Batch19"];assert len(training)==8
    lo=min(r.records(p,True) for p in training)
    low=[p for p in files if p not in training and r.records(p,True)<lo];assert len(low)==24
    prior_batches={20,27,28,29,30,31,32,34,35,37,38,40,41,43,45,47,48}
    prior=[p for p in files if int(p.parent.name[5:]) in prior_batches];assert len(prior)==135
    remainder=[p for p in files if p not in training and p not in low and p not in prior];assert len(remainder)==87
    rows=[]
    for group,paths in (("low",low),("prior_transfer",prior),("remainder",remainder)):
        for p in paths:
            row={"group":group,"member":p.relative_to(ROOT).as_posix(),"sha256":hashlib.sha256(p.read_bytes()).hexdigest()}
            try:row.update(feedback_and_witness(p,group=="low"));row["status"]="evaluated"
            except (ValueError,AssertionError,IndexError,RuntimeError,np.linalg.LinAlgError) as e:row.update(status="rejected",reason=type(e).__name__+": "+str(e)[:200])
            rows.append(row);print("TRACE",row["member"],row["status"],flush=True)
    summary={}
    for group in ("low","prior_transfer","remainder","all"):
        rr=[x for x in rows if group=="all" or x["group"]==group]
        valid=[x for x in rr if x["status"]=="evaluated"]
        s={"expected":len(rr),"evaluated":len(valid),"rejected":len(rr)-len(valid)}
        for h in ("1","5","50"):
            if not valid:continue
            q=[x["feedback"][h] for x in valid]
            m={}
            for key in ("base","fixed"):
                a=[x[key] for x in q]
                m[key]={"max_mV":max(x["max"] for x in a),"mean_MAE_mV":statistics.mean(x["mae"] for x in a),"points":sum(x["n"] for x in a),"over50":sum(x["over50"] for x in a)}
            m["worsened"]=sum(x["fixed"]["mae"]>x["base"]["mae"]+1e-9 for x in q)
            m["horizon_min_s"]=min(x["horizon_min_s"] for x in q)
            m["horizon_max_s"]=max(x["horizon_max_s"] for x in q)
            m["research_gate_pass"]=bool(len(valid)==len(rr) and m["fixed"]["max_mV"]<=50 and m["worsened"]==0)
            s[h]=m
        summary[group]=s
    w=[x["identifiability"]["at_transition"] for x in rows if "identifiability" in x]
    finite=[x for x in w if x["status"]=="finite"]
    ident={"expected":24,"computed":len(w),"finite":len(finite),"nonfinite_or_solver_failure":len(w)-len(finite),"finite_separation_over100mV":sum(x["two_predictions_separated_over_100mV"] for x in finite),"largest_finite_width_mV":max((x["width_mV"] for x in finite),default=None)}
    report={"scope":"same archive; 20/100/1000 ms nominal bins; known current through target, measured voltage at past origin; low cohort development, not independent physical cells; witness separation is within specified model family, not proof no possible model succeeds","summary":summary,"identifiability":ident,"results":rows,"physical_release_allowed":False}
    OUT.mkdir(parents=True,exist_ok=True);p=OUT/"feedback_identifiability.json";p.write_text(json.dumps(report,indent=2,allow_nan=False))
    print("SUMMARY",json.dumps({"feedback":summary,"identifiability":ident}),flush=True)
    print("SHA256",hashlib.sha256(p.read_bytes()).hexdigest(),flush=True)
if __name__=="__main__":main()
