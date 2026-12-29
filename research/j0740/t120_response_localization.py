"""Paired native endpoint constraint budgets on identical cells; no new evolution."""
import os,sys,re,json,pathlib,zipfile,shutil
import numpy as np,h5py
Q=('H','M1','M2','M3')
def read(path,it):
    out={}
    with h5py.File(path,'r') as f:
        names={}
        def visit(n,o):
            if not isinstance(o,h5py.Dataset) or o.ndim!=3:return
            m=re.search(r'::(H|M1|M2|M3|rho)\s',n,re.I);r=re.search(r'\brl=(\d+)',n)
            if m and r and re.search(r'\bit='+str(it)+r'\b',n) and re.search(r'\btl=0\b',n):
                k=(int(r[1]),m[1].upper());assert k not in names;names[k]=n
        f.visititems(visit)
        assert set(names)=={(l,q) for l in range(3) for q in (*Q,'RHO')},names
        for k,n in names.items():
            d=f[n];a=d[...].astype(np.float64)
            assert np.isfinite(a).all()
            out[k]=(a,np.asarray(d.attrs['origin']),np.asarray(d.attrs['delta']))
    return out
def load(zipname,it):
    with zipfile.ZipFile(zipname) as z:
        n=[n for n in z.namelist() if pathlib.PurePosixPath(n).name==f'checkpoint.it_{it}.h5'];assert len(n)==1,n
        with z.open(n[0]) as r,open('checkpoint.h5','wb') as w:shutil.copyfileobj(r,w,1024*1024)
    out=read('checkpoint.h5',it);pathlib.Path('checkpoint.h5').unlink();return out
def partition(rho,o,h,trim):
    z,y,x=np.meshgrid(*[o[i]+h[i]*np.arange(rho.shape[2-i]) for i in (2,1,0)],indexing='ij')
    valid=np.zeros(rho.shape,bool);valid[:,trim:-trim,trim:-trim]=True;valid[-trim:]=False;valid &= z>=-1e-10
    # Fixed reference density masks, exclusive partition; do not add overlapping AMR levels.
    bins=[0,1e-9,1e-7,1e-5,1e-4,np.inf]
    masks={f'density_{i}':valid&(rho>=a)&(rho<b) for i,(a,b) in enumerate(zip(bins[:-1],bins[1:]))}
    assert sum(int(m.sum()) for m in masks.values())==int(valid.sum())
    return valid,masks,(x,y,z)
def budget(a,b,valid,masks,xyz):
    diff=b-a;delta=diff*(b+a)
    v=float(np.sum(delta[valid]));old=float(np.sum(a[valid]**2));new=float(np.sum(b[valid]**2))
    assert np.isclose(new-old,v,rtol=1e-8,atol=1e-20)
    out={}
    for label,m in masks.items():
        out[label]={'count':int(m.sum()),'reference_sum2':float(np.sum(a[m]**2)),'candidate_sum2':float(np.sum(b[m]**2)),'signed_change':float(np.sum(delta[m])),'positive_change':float(np.sum(np.maximum(delta[m],0))),'negative_change':float(np.sum(np.minimum(delta[m],0)))}
    assert np.isclose(sum(x['signed_change'] for x in out.values()),v,rtol=1e-10,atol=1e-20)
    idx=np.unravel_index(np.argmax(np.where(valid,abs(delta),-1)),a.shape)
    return {'reference_sum2':old,'candidate_sum2':new,'signed_change':v,'bands':out,'largest_change_xyz':[float(t[idx]) for t in xyz],'largest_signed_cell_change':float(delta[idx])}
def preflight():
    a=np.ones((13,13,13));b=a.copy();rho=np.full(a.shape,1e-8);rho[6,6,6]=1e-3;b[6,6,6]=2;b[7,6,6]=0
    v,m,xyz=partition(rho,[-6,-6,-6],[1,1,1],3)
    r=budget(a,b,v,m,xyz);assert r['signed_change']==2 and r['bands']['density_4']['signed_change']==3 and r['bands']['density_1']['signed_change']==-1
    print('PAIRED_BUDGET_CONTROL_PASS',flush=True)
def main():
    preflight()
    if sys.argv[1:]==['--preflight']:return
    a=load('reference.zip',165888);b=load('candidate.zip',int(os.environ['CANDIDATE_IT']))
    out={}
    for l in range(3):
        rho,o,h=a[l,'RHO']
        for q in Q:
            x,ox,hx=a[l,q];y,oy,hy=b[l,q]
            assert x.shape==y.shape==rho.shape and np.array_equal(o,ox) and np.array_equal(o,oy) and np.array_equal(h,hx) and np.array_equal(h,hy)
            for t in (3,4,5):
                valid,masks,xyz=partition(rho,o,h,t)
                out[f'{l}_{q}_{t}']=budget(x,y,valid,masks,xyz)
    result={'label':os.environ['LABEL'],'scope':'paired signed squared-native-constraint changes by fixed reference density, separately for each AMR patch; not causal source attribution or physical certification','fields':out,'physical_stability_certified':False}
    pathlib.Path('budget.json').write_text(json.dumps(result,allow_nan=False,indent=2))
    print('PAIRED_RESPONSE_BUDGET',json.dumps({k:v for k,v in out.items() if k.startswith('2_') and k.endswith('_4')}),flush=True)
if __name__=='__main__':main()
