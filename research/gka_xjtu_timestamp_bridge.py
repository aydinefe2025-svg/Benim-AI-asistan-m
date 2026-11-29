"""Post-hoc transfer of the cell-1 timestamp bridge to the remaining seven XJTU cells.
Frozen NASA coefficients and original target QC. Old results are independently replayed.
"""
import argparse, hashlib, io, json, pathlib, zipfile, zlib, math, collections
import numpy as np
from scipy.io import loadmat
from gka_xjtu_batch6_transfer import Remote, require, label, target, features, met, V4, M5, pred, controls
EXPECTED={
2:("b33f937a0a0bbe36d6b20afa7ee86c2cb0d5c914b7c0931cd676d213321a430a",212,154,187,186,.010416971645520181),
3:("25025752e587d45e3edf5d137a2692a6b4625fa2ab388d6fa52e16e4b551d0e6",157,133,150,149,.008437554917888224),
4:("50edbf0185b1f3a174feabf3faaa126b1a49187c8fa835abfb88cb987d638057",163,130,144,143,.0085999329413231),
5:("61c99e75663ba93df1217e0a6e6be6691d21a7cd68c052d12aaa86668a832fae",225,165,195,194,.009185877258883085),
6:("1327345c67da97fec9dd6b7dcf0764783493d04a66ec2f8015413754cf151bed",186,141,171,170,.010300935198559584),
7:("6ed034e3b5c145b29370aecaebfba66194d577c58b5800b6ca06e444856d2f5a",164,128,147,146,.008394210031760755),
8:("df55e977ca817c3bed762ac325b6b5ab5a56cbb72270328dfbb9645f28d31c6d",182,138,170,169,.009981336636613857)}
def bridge(t,v,i,w):
    j=int(np.searchsorted(t,w,side="left"))
    require(j<len(t) and t[j]-w<=1.5,"endpoint latency")
    t,v,i=t[:j+1],v[:j+1],i[:j+1]
    require(t[0]==0 and np.all(np.diff(t)>0) and max(np.diff(t))<=1.5,"bridge cadence")
    require(i.min()>=.9 and i.max()<=1.1 and .95<=np.median(i)<=1.05,"bridge current")
    return list(map(float,-np.diff(np.interp(np.arange(0,w+1,150),t,v)))),float(t[-1]-w)
def self_test():
    controls()
    t=np.arange(0,902,1.03);v=4.2-t/3600;i=np.ones(len(t))
    for w in (300,900):
        x,lat=bridge(t,v,i,w)
        require(np.allclose(x,[150/3600]*(w//150),rtol=0,atol=1e-12) and 0<=lat<=1.5,"analytic interpolation")
        vv=v.copy();vv[t>t[np.searchsorted(t,w)]]=999
        require(bridge(t,vv,i,w)==(x,lat),"future voltage independence")
    for a,b,c in [(t[::2],v[::2],i[::2]),(t[:100],v[:100],i[:100]),(t,v,2*i)]:
        try:bridge(a,b,c,300)
        except ValueError:pass
        else:raise AssertionError("invalid prefix accepted")
    print("7 bridge controls plus 8 original controls passed",flush=True)
def evaluate(cell,out):
    sha,n0,n15,n5,na,rmse=EXPECTED[cell]
    name=f"Battery Dataset/Batch-6/Sim_satellite_battery-{cell}.mat"
    with zipfile.ZipFile(Remote()) as z:
        info=z.getinfo(name);raw=z.read(name)
        require(len(raw)==info.file_size and zlib.crc32(raw)==info.CRC,"member CRC/size")
    require(hashlib.sha256(raw).hexdigest()==sha,"original member SHA")
    d=loadmat(io.BytesIO(raw),simplify_cells=True)["data"]
    rows=[];reject=[];prev0=None;prev1=None;n=0
    for k,s in enumerate(d):
        tag=label(s["description"])
        if tag in ("not_reference","initial_0p4A"):continue
        ident={"cell":cell,"cycle":k,"reference":n};n+=1
        try:
            require(tag=="reference_1A","label")
            t,v,i,q,diag=target(np.asarray(s["relative_time_min"])*60,s["voltage_V"],s["current_A"])
        except ValueError as e:
            reject.append(ident|{"reason":str(e)});continue
        a=ident|{"q":q,"old5":None,"new5":None,"old15":None,"new15":None,"old_adaptive":None,"new_adaptive":None,"last":None}
        for w,m in [(300,M5),(900,V4)]:
            k0="5" if w==300 else "15"
            try:
                x=features(t,v,i,w);a["old"+k0]=pred(x,m)
            except ValueError as e:a["old_reason"+k0]=str(e)
            try:
                x,lat=bridge(t,v,i,w);a["new"+k0]=pred(x,m);a["latency"+k0]=lat;a["features"+k0]=x
            except ValueError as e:a["new_reason"+k0]=str(e)
        if a["old5"] is not None:
            if prev0 is not None:
                require(prev0["cycle"]<k,"old chronology")
                a["old_adaptive"]=prev0["q"]+a["old5"]-prev0["old5"]
            prev0=a
        if a["new5"] is not None:
            if prev1 is not None:
                require(prev1["cycle"]<k,"new chronology")
                a["new_adaptive"]=prev1["q"]+a["new5"]-prev1["new5"];a["last"]=prev1["q"];a["previous_cycle"]=prev1["cycle"]
            prev1=a
        rows.append(a)
    require(n==n0 and len(rows)+len(reject)==n,"reference population")
    mm={k:met(rows,k,n-1 if k in ("old_adaptive","new_adaptive","last") else n) for k in ("old5","new5","old15","new15","old_adaptive","new_adaptive","last")}
    require(mm["old5"]["n"]==n5 and mm["old15"]["n"]==n15 and mm["old_adaptive"]["n"]==na and abs(mm["old_adaptive"]["rmse_ah"]-rmse)<1e-12,"old replay")
    diffs={w:max((abs(a["old"+w]-a["new"+w]) for a in rows if a["old"+w] is not None and a["new"+w] is not None),default=None) for w in ("5","15")}
    report={"status":"EXPLORATORY_XJTU_TIMESTAMP_BRIDGE","cell":cell,"source_sha256":sha,"member_bytes":len(raw),"member_crc32":f"{info.CRC:08x}","reference_total":n,"metrics":mm,"max_paired_prediction_change_ah":diffs,"max_latency_s":{w:max((a["latency"+w] for a in rows if "latency"+w in a),default=None) for w in ("5","15")},"rejection_counts":dict(collections.Counter(r["reason"] for r in reject)),"rejections":reject,"rows":rows,"limits":["Cell-1 bridge chosen after prior XJTU results; not new blind laboratory validation.","Actual bracketing samples, maximum 1.5 s gap and endpoint latency; no extrapolation.","Original target QC unchanged; retrospective full reference identification; prior complete capacity required for adaptive method.","Member SHA and CRC verified; whole archive MD5 not checked. No hardware safety certification."]}
    p=pathlib.Path(out);p.parent.mkdir(parents=True,exist_ok=True)
    with p.open("x") as f:json.dump(report,f,indent=2,allow_nan=False);f.write("\n")
    print(json.dumps({k:v for k,v in report.items() if k!="rows"}|{"report_sha256":hashlib.sha256(p.read_bytes()).hexdigest()}),flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--self-test",action="store_true");p.add_argument("--cell",type=int,choices=range(2,9));p.add_argument("--output");a=p.parse_args()
    self_test()
    if not a.self_test:
        require(a.cell is not None and a.output,"cell/output required");evaluate(a.cell,a.output)
