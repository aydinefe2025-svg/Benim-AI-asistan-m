"""New-cell transfer: fixed Batch6 model on every Batch3 cell, 1 A records only.
The measurement-only predictor never actuates hardware or consumes a capacity label.
"""
import argparse, collections, hashlib, io, json, math, pathlib, re, zipfile, zlib
import numpy as np
from scipy.io import loadmat
from gka_xjtu_batch6_transfer import Remote, require, target, features, met, M5, pred, controls
from gka_xjtu_timestamp_bridge import bridge
MODEL_SHA="3c5b1af0855d7d555611c3e4f011cbd74fe81cd0c677666152be0e8a7763f9ce"
def load_model():
    p=pathlib.Path(__file__).with_name("gka_xjtu_batch6_frozen_5min.json")
    raw=p.read_bytes()
    require(hashlib.sha256(raw).hexdigest()==MODEL_SHA,"frozen model identity")
    m=json.loads(raw)
    require(m["training_rows"]==1430 and len(m["training_cells"])==8 and all(x.startswith("Batch6:") for x in m["training_cells"]),"training population")
    return m
def local(x,m):
    return m["intercept"]+math.fsum((a-b)/s*w for a,b,s,w in zip(x,m["mean"],m["scale"],m["coef"]))
def predict_stream(samples,m):
    """Diagnostic only. Fail closed on malformed prefix; no future samples or label."""
    t=[];v=[];i=[];old_attempted=False
    for a,b,c in samples:
        require(all(math.isfinite(x) for x in (a,b,c)),"nonfinite sample")
        require(3.2<=b<=4.3,"voltage outside diagnostic domain")
        require(.9<=c<=1.1,"current outside diagnostic domain")
        require((not t and a==0) or (t and 0<a-t[-1]<=30.5),"clock/gap")
        require(a<=301.5,"endpoint latency")
        t.append(a);v.append(b);i.append(c)
        if a<299.5:continue
        tt,vv,ii=map(np.asarray,(t,v,i))
        x=None;route=None
        if not old_attempted:
            old_attempted=True
            try:x=features(tt,vv,ii,300);route="old"
            except ValueError:pass
        if x is None and a>=300:
            x,_=bridge(tt,vv,ii,300);route="bridge"
        if x is not None:
            require(.95<=float(np.median(ii))<=1.05,"median current")
            scalar=pred(x,M5);q=local([v[0],scalar],m)
            require(math.isfinite(q) and q>0,"invalid estimate")
            return {"estimated_ah":q,"nasa_scalar":scalar,"v0":v[0],"features":x,"route":route,"observed_s":a}
    raise ValueError("incomplete prefix")
def self_test():
    controls();m=load_model()
    t=np.arange(0,302,1.);v=4.16-t*.0002;i=np.ones(len(t))
    samples=list(zip(t,v,i))
    a=predict_stream(iter(samples),m)
    require(a["observed_s"]==300 and a["route"]=="old","exact grid")
    def forbid_future():
        yield from samples[:301]
        raise AssertionError("future sample accessed")
    require(predict_stream(forbid_future(),m)==a,"future samples untouched")
    t=np.arange(0,302,1.03)
    b=predict_stream(zip(t,4.16-t*.0002,np.ones(len(t))),m)
    require(b["observed_s"]<=301.5,"bounded interpolation")
    for name,bad in [
        ("missing",samples[:200]),
        ("nan",samples[:10]+[(10,float("nan"),1.)]+samples[11:]),
        ("overvoltage",samples[:10]+[(10,4.31,1.)]+samples[11:]),
        ("undervoltage",samples[:10]+[(10,3.1,1.)]+samples[11:]),
        ("overcurrent",samples[:10]+[(10,4.15,2.)]+samples[11:]),
        ("reverse",samples[:10]+[(10,4.15,-1.)]+samples[11:]),
        ("duplicate",samples[:10]+[samples[9]]+samples[10:]),
        ("gap",samples[:50]+samples[90:]),
        ("backwards",samples[:10]+[(8.,4.15,1.)]+samples[11:])]:
        try:predict_stream(iter(bad),m)
        except ValueError:continue
        raise AssertionError("invalid sample accepted: "+name)
    print("12 diagnostic controls + 8 original controls passed",flush=True)
def evaluate(cell,out):
    m=load_model()
    with zipfile.ZipFile(Remote()) as z:
        names=sorted(n for n in z.namelist() if "/Batch-3/" in n and n.endswith(".mat"))
        require(len(names)==8 and len(set(names))==8,"Batch3 population")
        name=names[cell-1];info=z.getinfo(name);raw=z.read(name)
        require(len(raw)==info.file_size and zlib.crc32(raw)==info.CRC,"member CRC/size")
    sha=hashlib.sha256(raw).hexdigest()
    d=loadmat(io.BytesIO(raw),simplify_cells=True)["data"]
    tags=collections.Counter(str(s["description"]) for s in d)
    rows=[];reject=[];n=0
    # Published Batch3 cycles through 0.5,1,2,3,5C. Only explicit 0.5C discharge labels.
    for j,s in enumerate(d):
        desc=" ".join(str(s["description"]).lower().split())
        if not re.search(r"(?<![\d.])0\.5\s*c\s+discharge\b",desc):continue
        ident={"cell":cell,"cycle":j,"reference":n,"description":str(s["description"])};n+=1
        try:
            t,v,i,q,diag=target(np.asarray(s["relative_time_min"])*60,s["voltage_V"],s["current_A"])
        except ValueError as e:
            reject.append(ident|{"reason":str(e)});continue
        r=ident|{"q":q,"diagnostics":diag,"fixed_local":None,"nasa":None}
        try:
            result=predict_stream(zip(t,v,i),m)
            r.update(result);r["fixed_local"]=result["estimated_ah"];r["nasa"]=result["nasa_scalar"]
            require(abs(r["fixed_local"]-local([r["v0"],r["nasa"]],m))<1e-12,"arithmetic")
        except ValueError as e:r["prefix_rejection"]=str(e)
        rows.append(r)
    require(n>0,"no explicit 0.5C discharge labels")
    require(len(rows)+len(reject)==n,"population accounting")
    metrics={k:met(rows,k,n) for k in ("fixed_local","nasa")}
    a=metrics["fixed_local"];g=m["gate"]
    gate={"coverage":a["coverage"]>=g["coverage_min"],"tolerance":a["fraction"]>=g["per_cell_fraction_min"],"rmse":a["rmse_ah"] is not None and a["rmse_ah"]<=g["per_cell_rmse_ah_max"]}
    report={"status":"CELL_GATE_PASS" if all(gate.values()) else "CELL_GATE_NOT_MET","cell":cell,"member":name,"member_sha256":sha,"member_crc32":f"{info.CRC:08x}","member_bytes":len(raw),"cycles":len(d),"labels":dict(tags),"reference_total":n,"frozen_sha256":MODEL_SHA,"metrics":metrics,"gate":gate,"routes":dict(collections.Counter(r.get("route","reject") for r in rows)),"rejection_counts":dict(collections.Counter([x["reason"] for x in reject]+[x["prefix_rejection"] for x in rows if "prefix_rejection" in x])),"rows":rows,"rejected":reject,"limits":["New Batch3 cells, same laboratory and manufacturer, differing charge/load history. No Batch3 training or threshold change.","Capacity to 3.2 V at 1 A, not published full capacity. Retrospective target QC; diagnostic cannot identify a full reference waveform online.","Software fault rejection controls only, not BMS, physical metrology, or safety certification.","Selected member CRC verified; full archive publisher MD5 not checked."]}
    p=pathlib.Path(out);p.parent.mkdir(parents=True,exist_ok=True)
    with p.open("x") as f:json.dump(report,f,indent=2,allow_nan=False);f.write("\n")
    print(json.dumps({k:v for k,v in report.items() if k not in ("rows","rejected")}|{"report_sha256":hashlib.sha256(p.read_bytes()).hexdigest()}),flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--self-test",action="store_true");p.add_argument("--cell",type=int,choices=range(1,9));p.add_argument("--output");a=p.parse_args()
    self_test()
    if not a.self_test:
        require(a.cell is not None and a.output,"cell/output required");evaluate(a.cell,a.output)
