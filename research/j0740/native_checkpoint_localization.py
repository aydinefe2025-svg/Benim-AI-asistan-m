import numpy as np
import h5py, pathlib, sys, re, json, zipfile, shutil, os
def stats(a,k):
    a=np.asarray(a,dtype=np.float64)
    if a.ndim!=3 or k<1 or min(a.shape)<=2*k or not np.isfinite(a).all():
        raise ValueError('invalid field or trim')
    inner=a[k:-k,k:-k,k:-k]
    sq=a*a; mask=np.ones(a.shape,dtype=bool);mask[k:-k,k:-k,k:-k]=False
    edge=float(sq[mask].sum()); core=float(np.sum(inner*inner));total=float(sq.sum())
    assert np.isclose(edge+core,total,rtol=1e-12,atol=0)
    return dict(edge_sum2=edge,interior_sum2=core,sum2=total,peak_index=[int(x) for x in np.unravel_index(np.argmax(abs(a)),a.shape)],max_abs=float(np.max(abs(a))),shape=list(a.shape),edge_fraction=edge/total if total else 0.)
def controls():
    x=np.zeros((11,13,15)); x[0,6,7]=3; x[5,6,7]=4
    s=stats(x,2)
    assert s['edge_sum2']==9 and s['interior_sum2']==16 and s['sum2']==25
    assert s['peak_index']==[5,6,7]
    try: stats(np.ones((4,5,6)),2)
    except ValueError: pass
    else: raise AssertionError('invalid trim accepted')
    print('LOCALIZATION_CONTROLS_PASS',flush=True)
def inspect(p):
    rows={}
    with h5py.File(p,'r') as h:
        def visit(n,o):
            if not isinstance(o,h5py.Dataset):return
            q=re.search(r'::(H|M1|M2|M3)(\s|$|\[)',n,re.I)
            if not q:return
            a=o[...]
            key=re.sub(r'\bit=\d+', 'it=TIME',n)
            assert key not in rows
            rows[key]={'component':q[1].upper(),'name':n,'attrs':{k:np.asarray(o.attrs[k]).tolist() for k in ('origin','delta','iorigin') if k in o.attrs},'bands':{str(k):stats(a,k) for k in (1,2,3,4) if a.ndim==3 and min(a.shape)>2*k}}
            assert rows[key]['bands'],(n,a.shape)
        h.visititems(visit)
    assert all(sum(x['component']==q for x in rows.values())==9 for q in ('H','M1','M2','M3'))
    return rows
def main():
    controls()
    if sys.argv[1:]==['--preflight']:return
    iteration=int(os.environ['ITERATION'])
    result={}
    with zipfile.ZipFile('source.zip') as z:
        for label in ('baseline','corrected'):
            n=[n for n in z.namelist() if n.endswith(label+'/checkpoints/checkpoint.it_'+str(iteration)+'.h5')]
            assert len(n)==1,(label,n)
            with z.open(n[0]) as r,open('checkpoint.h5','wb') as w:shutil.copyfileobj(r,w,1024*1024)
            result[label]=inspect('checkpoint.h5')
            pathlib.Path('checkpoint.h5').unlink()
    assert result['baseline'].keys()==result['corrected'].keys()
    for key,b in result['baseline'].items():
        c=result['corrected'][key]
        assert b['attrs']==c['attrs'] and b['bands'].keys()==c['bands'].keys()
        for k in b['bands']:assert b['bands'][k]['shape']==c['bands'][k]['shape']
    report={'iteration':iteration,'scope':'unweighted per-dataset index bands; includes saved timelevels and overlapping patches; not physical surface, AMR composite norm or certification','fields':result,'physical_stability_certified':False}
    pathlib.Path('evidence/localization.json').write_text(json.dumps(report,indent=2,allow_nan=False))
    print('LOCALIZATION_FIELDS',len(result['baseline']),len(result['corrected']),flush=True)
if __name__=='__main__':main()
