"""Frozen research transfer, with calibration-prefix residual anchor diagnostics.
No future voltage in predictions; current through target is conditional input.
No physical certification. All rejected files remain in the denominator.
"""
import pathlib,sys,hashlib,json,statistics,math
import numpy as np
import replay as r
ROOT=pathlib.Path(sys.argv[1]); OUT=pathlib.Path(sys.argv[2])
USED={19,21,22,23,24,25,26,33,36,39,42,44,46,49,50}
TRANSFER={20,27,28,29}
NEW={30,31,32,34,35,37,38,40,41,43,45,47,48}
assert not (USED&NEW or TRANSFER&NEW)
def metrics(p,v):
    e=1000*(p-v)
    if not len(e) or not np.isfinite(e).all():raise ValueError("invalid residual")
    return dict(mae=float(np.mean(abs(e))),max=float(np.max(abs(e))),n=len(e),over50=int(np.sum(abs(e)>50)))
def weight(t,i,tau):
    w=np.zeros_like(i)
    for k in range(1,len(i)):
        w[k]=1. if i[k]<-3 else w[k-1]*math.exp(-(t[k]-t[k-1])/tau)
    return w
def anchor(t,v,p,cut,tau):
    # Uses strictly earlier calibration observations, never holdout voltage.
    a=(t<cut)&(t>=cut-.25)
    if a.sum()<5:raise ValueError("anchor prefix")
    offset=float(np.median((v-p)[a]))
    return p+offset*np.exp(-np.maximum(0.,t-cut)/tau)
def selftest():
    t=np.arange(100)*.02;i=np.zeros(100);i[10:20]=-4
    w=weight(t,i,1.)
    assert w[19]==1 and 0<w[20]<1 and w[21]<w[20]
    assert np.array_equal(w[:20],weight(t[:20],i[:20],1.))
    v=np.ones(100)*.1;p=np.zeros(100)
    a=anchor(t,v,p,1.,10.)
    v[t>=1.]=99
    assert np.array_equal(a,anchor(t,v,p,1.,10.))
    assert abs(a[50]-.1)<1e-12 and a[51]<a[50]
    assert metrics(np.array([.02]),np.array([0.]))["max"]==20
    print("six focused causal/metric assertions passed")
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
    m=res["phase_guard"]["memory_open_loop"];neg=np.minimum(i,0);pos=np.maximum(i,0)
    M=np.column_stack([pos,r.integral(t,i),r.rc(t,i,r.TAUS[0]),r.rc(t,i,r.TAUS[1]),r.rc(t,neg,m["fast_s"]),r.rc(t,neg*dq,m["slow_s"])])
    memory=r.FROZEN[0]*neg+M@np.array(m["params"])
    cut=res["cut_s"];test=t>=cut;k=np.flatnonzero(test & (np.arange(len(t))>=50));j=k-50
    z=blend+weight(t,i,1.)*(memory-blend)
    g=blend+.5*weight(t,i,3.)*(memory-blend)
    b=v[j]+r.FROZEN[0]*(i[k]-i[j]);a=v[j]+z[k]-z[j]
    result={"initial_V":bv,"raw_rows":n,"horizon_min_s":float(np.min(t[k]-t[j])),"horizon_max_s":float(np.max(t[k]-t[j])),"feedback_base":metrics(b,v[k]),"feedback_fixed":metrics(a,v[k]),"open_base":metrics(blend[test],v[test]),"open_guard":metrics(g[test],v[test]),"open_memory":metrics(memory[test],v[test])}
    for name,base in (("guard",g),("memory",memory)):
        for tau in (10.,30.):
            q=anchor(t,v,base,cut,tau)
            result[f"open_{name}_anchor_{int(tau)}"]=metrics(q[test],v[test])
    return result
def main():
    selftest()
    files=sorted(ROOT.glob("HPPCs/Batch*/*.csv"))
    assert len(files)==254
    training=[p for p in files if p.parent.name=="Batch19"]
    assert len(training)==8
    lo=min(r.records(p,True) for p in training)
    low=[p for p in files if p not in training and r.records(p,True)<lo]
    assert len(low)==24
    groups={"low_development":low,"windows_transfer":[p for p in files if int(p.parent.name[5:]) in TRANSFER],"new_batch_transfer":[p for p in files if int(p.parent.name[5:]) in NEW]}
    assert len(groups["windows_transfer"])==32
    assert len(groups["new_batch_transfer"])==103
    rows=[]
    for group,paths in groups.items():
        for p in paths:
            row={"group":group,"member":p.relative_to(ROOT).as_posix(),"sha256":hashlib.sha256(p.read_bytes()).hexdigest()}
            try:row.update(run(p));row["status"]="evaluated"
            except (AssertionError,ValueError,IndexError,np.linalg.LinAlgError) as e:row.update(status="rejected",reason=type(e).__name__+": "+str(e)[:200])
            rows.append(row);print("TRACE",row["member"],row["status"],flush=True)
    report={}
    for group,paths in groups.items():
        valid=[x for x in rows if x["group"]==group and x["status"]=="evaluated"]
        s={"expected":len(paths),"evaluated":len(valid),"rejected":len(paths)-len(valid)}
        if valid:
            for key in [k for k in valid[0] if k.startswith(("open_","feedback_"))]:
                a=[x[key] for x in valid];base="feedback_base" if key.startswith("feedback") else "open_base"
                s[key]={"max_mV":max(z["max"] for z in a),"mean_MAE_mV":statistics.mean(z["mae"] for z in a),"points":sum(z["n"] for z in a),"over50":sum(z["over50"] for z in a),"worsened":sum(x[key]["mae"]>x[base]["mae"]+1e-9 for x in valid)}
        report[group]=s
    # Anchor models are exploration only, not retrospective winner certification.
    output={"scope":"same source archive; grouped transfer, not independent instrument or prospective lab test; anchors exploratory; 50-bin conditional feedback not unknown-current forecast","summary":report,"results":rows,"physical_release_allowed":False}
    OUT.mkdir(parents=True,exist_ok=True);p=OUT/"full_transfer.json";p.write_text(json.dumps(output,indent=2,allow_nan=False))
    print("SUMMARY",json.dumps(report),flush=True);print("SHA256",hashlib.sha256(p.read_bytes()).hexdigest())
if __name__=="__main__":main()
