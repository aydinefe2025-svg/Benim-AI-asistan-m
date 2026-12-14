"""Controlled partition of the exact #1184 curvature update. Diagnostic only."""
import hashlib,json,pathlib,sys,tempfile
import h5py,numpy as np
ARMS=('all','present','history','fine','coarse')
LEVELS=tuple((rl,tl) for rl in range(3) for tl in range(3))
KEYS=tuple(['ml_bssn::trk']+['ml_bssn::at'+k for k in ('11','12','13','22','23','33')]+
           ['admbase::k'+k for k in ('xx','xy','xz','yy','yz','zz')])
def keeps(arm,rl,tl):
    assert arm in ARMS
    return arm=='all' or (arm=='present' and tl==0) or (arm=='history' and tl!=0) or (arm=='fine' and rl==2) or (arm=='coarse' and rl!=2)
def partition(original,candidate,arm):
    groups=[];checked=0
    with h5py.File(original,'r') as src,h5py.File(candidate,'r+') as out:
        idx={n.lower():n for n in src};assert set(src)==set(out)
        wanted={idx[k+f' it=344064 tl={tl} rl={rl}'] for rl,tl in LEVELS for k in KEYS}
        assert len(wanted)==117
        # Audit every other numeric grid dataset before touching the candidate.
        for name in src:
            a,b=src[name],out[name]
            if name not in wanted and isinstance(a,h5py.Dataset) and a.dtype.kind in 'biufc':
                assert np.array_equal(a[...],b[...]),('unexpected modification',name)
                checked+=1
        for rl,tl in LEVELS:
            suffix=f' it=344064 tl={tl} rl={rl}'
            keep=keeps(arm,rl,tl)
            sha=hashlib.sha256();saved=hashlib.sha256();mx=0.;changed=0
            for k in KEYS:
                name=idx[k+suffix];a=src[name][...];b=out[name][...]
                d=b-a;assert np.isfinite(d).all()
                sha.update(name.encode());sha.update(np.ascontiguousarray(d).tobytes())
                mx=max(mx,float(np.max(abs(d))))
                changed+=int(np.count_nonzero(d))
                if not keep:out[name][...]=a
                actual=out[name][...]
                assert np.array_equal(actual,b if keep else a)
                saved.update(name.encode());saved.update(np.ascontiguousarray(actual-a).tobytes())
            assert changed>0
            groups.append({'rl':rl,'tl':tl,'keep':keep,'full_delta_sha256':sha.hexdigest(),
                           'applied_delta_sha256':saved.hexdigest(),'full_changed_values':changed,
                           'max_abs_full_update':mx})
    return {'arm':arm,'groups':groups,'untouched_numeric_datasets_verified':checked,
            'kept_groups':sum(g['keep'] for g in groups),'physical_stability_certified':False}
def split_response(full,left,right):
    f,l,r=map(np.asarray,(full,left,right))
    assert f.shape==l.shape==r.shape
    e=f-l-r
    return {'relative_nonadditivity':float(np.linalg.norm(e)/max(np.linalg.norm(f),1e-30)),
            'max_absolute_nonadditivity':float(np.max(abs(e))),
            'full':f.tolist(),'left':l.tolist(),'right':r.tolist(),'interaction':e.tolist()}
def tests():
    import shutil
    assert [sum(keeps(a,*q) for q in LEVELS) for a in ARMS]==[9,3,6,3,6]
    for rl,tl in LEVELS:
        assert keeps('present',rl,tl)!=keeps('history',rl,tl)
        assert keeps('fine',rl,tl)!=keeps('coarse',rl,tl)
    with tempfile.TemporaryDirectory() as tmp:
        p=pathlib.Path(tmp);original=p/'original.h5';full=p/'full.h5'
        with h5py.File(original,'w') as f:
            for rl,tl in LEVELS:
                for k in KEYS:
                    f[k+f' it=344064 tl={tl} rl={rl}']=np.full((3,3,3),rl+tl+1.,float)
            f['hydrobase::rho it=344064 tl=0 rl=2']=np.ones((3,3,3))
        shutil.copyfile(original,full)
        with h5py.File(full,'r+') as f:
            for rl,tl in LEVELS:
                for k in KEYS:
                    ds=f[k+f' it=344064 tl={tl} rl={rl}'];ds[...]=ds[...]+(rl+1)*(tl+1)*1e-9
        reports=[]
        for arm in ARMS:
            dst=p/(arm+'.h5');shutil.copyfile(full,dst) if dst!=full else None
            reports.append(partition(original,dst,arm))
        assert all(r['untouched_numeric_datasets_verified']==1 for r in reports)
        assert all([g['full_delta_sha256'] for g in r['groups']]==[g['full_delta_sha256'] for g in reports[0]['groups']] for r in reports)
        # Negative control: an unexpected matter change must be rejected.
        bad=p/'bad.h5';shutil.copyfile(full,bad)
        with h5py.File(bad,'r+') as f:f['hydrobase::rho it=344064 tl=0 rl=2'][...]=2
        try:partition(original,bad,'all')
        except AssertionError as exc:assert 'unexpected modification' in str(exc)
        else:raise AssertionError('matter mutation accepted')
    x=np.array([[1.,-2.,3.],[4.,5.,6.]])
    a=split_response(x,x*.25,x*.75);assert a['relative_nonadditivity']==0
    assert split_response(x,x*.25,x*.5)['relative_nonadditivity']==.25
    print('CHECKPOINT_PARTITION_CONTROLS_PASS: 5 arms, 117 curvature datasets, complement masks, unexpected matter mutation rejected, response interaction checks',flush=True)
if __name__=='__main__':
    if sys.argv[1:]==['--test']:tests()
    else:
        assert len(sys.argv)==5
        result=partition(pathlib.Path(sys.argv[1]),pathlib.Path(sys.argv[2]),sys.argv[3])
        pathlib.Path(sys.argv[4]).write_text(json.dumps(result,indent=2,allow_nan=False))
        print('CHECKPOINT_PARTITION',json.dumps(result,allow_nan=False),flush=True)
