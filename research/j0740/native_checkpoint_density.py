"""Per-patch native constraints matched to saved rest mass density."""
import json, pathlib, re, sys
import numpy as np
import h5py

CUTS=(0.,1e-9,1e-7,1e-5,1e-4,float('inf'))
def density_stats(a,rho,origin,delta,trim):
    a=np.asarray(a,dtype=float);rho=np.asarray(rho,dtype=float)
    if a.ndim!=3 or a.shape!=rho.shape or not np.isfinite(a).all() or not np.isfinite(rho).all() or np.min(rho)<0:
        raise ValueError('invalid field pairing')
    if trim<1 or min(a.shape)<=2*trim or len(origin)!=3 or len(delta)!=3 or min(delta)<=0:
        raise ValueError('invalid geometry')
    z=origin[2]+delta[2]*np.arange(a.shape[0])
    start=int(np.searchsorted(z,-1e-10))
    if start>=a.shape[0]-trim:raise ValueError('no physical half-space')
    sl=(slice(start,-trim),slice(trim,-trim),slice(trim,-trim))
    u=a[sl];r=rho[sl];sq=u*u
    bands=[]
    for lo,hi in zip(CUTS[:-1],CUTS[1:]):
        m=(r>=lo)&(r<hi)
        bands.append({'rho_min':lo,'rho_max':None if np.isinf(hi) else hi,'count':int(m.sum()),'sum2':float(sq[m].sum())})
    total=float(sq.sum())
    assert sum(b['count'] for b in bands)==u.size
    assert np.isclose(sum(b['sum2'] for b in bands),total,rtol=1e-12,atol=0)
    iz,iy,ix=np.unravel_index(np.argmax(abs(u)),u.shape)
    idx=np.array([ix+trim,iy+trim,iz+start])
    return {'sum2':total,'bands':bands,'peak_xyz':(np.asarray(origin)+np.asarray(delta)*idx).tolist(),'peak_rho':float(r[iz,iy,ix]),'peak_abs':float(abs(u[iz,iy,ix])),'count':int(u.size)}
def controls():
    a=np.zeros((11,13,15));r=np.full(a.shape,1e-10)
    a[0,6,7]=99
    a[5,6,7]=3;r[5,6,7]=1e-3
    a[4,7,7]=4
    s=density_stats(a,r,[-7,-6,-3],[1,1,1],2)
    assert s['sum2']==25 and s['bands'][0]['sum2']==16 and s['bands'][-1]['sum2']==9
    assert s['peak_xyz']==[0.,1.,1.] and s['peak_rho']==1e-10
    try:density_stats(a,r[:1],[-7,-6,-3],[1,1,1],2)
    except ValueError:pass
    else:raise AssertionError('shape mismatch accepted')
    print('DENSITY_LOCALIZATION_CONTROLS_PASS',flush=True)
def inspect(p):
    rows={}
    with h5py.File(p,'r') as h:
        found={}
        def visit(n,o):
            if not isinstance(o,h5py.Dataset) or o.ndim!=3:return
            m=re.search(r'::(H|M1|M2|M3|rho)(\s|$|\[)',n,re.I)
            l=re.search(r'\brl=(\d+)',n)
            if not m or not l or not re.search(r'\btl=0\b',n):return
            k=(int(l[1]),m[1].upper())
            assert k not in found,(k,n,found.get(k))
            found[k]=n
        h.visititems(visit)
        assert set(found)=={(l,q) for l in range(3) for q in ('H','M1','M2','M3','RHO')},found
        for l in range(3):
            d=h[found[l,'RHO']];rho=d[...]
            for q in ('H','M1','M2','M3'):
                a=h[found[l,q]]
                assert a.shape==d.shape and all(np.array_equal(a.attrs[k],d.attrs[k]) for k in ('origin','delta'))
                rows[f'{l}_{q}']={str(k):density_stats(a[...],rho,a.attrs['origin'],a.attrs['delta'],k) for k in (3,4,5)}
    return rows
def main():
    controls()
    if sys.argv[1:]==['--preflight']:return
    import os,zipfile,shutil
    it=int(os.environ['ITERATION'])
    result={}
    with zipfile.ZipFile('source.zip') as z:
        for label in ('baseline','corrected'):
            n=[n for n in z.namelist() if n.endswith(label+'/checkpoints/checkpoint.it_'+str(it)+'.h5')]
            assert len(n)==1,(label,n)
            with z.open(n[0]) as r,open('checkpoint.h5','wb') as w:shutil.copyfileobj(r,w,1024*1024)
            result[label]=inspect('checkpoint.h5')
            pathlib.Path('checkpoint.h5').unlink()
    assert result['baseline'].keys()==result['corrected'].keys()
    report={'iteration':it,'scope':'per-patch current timelevel density bins, physical z>=0 and interior x/y/upper-z trim; overlapping patches are not summed; density bins in code units, not certified stellar surface','fields':result,'physical_stability_certified':False}
    pathlib.Path('evidence/density_localization.json').write_text(json.dumps(report,indent=2,allow_nan=False))
    print('DENSITY_LOCALIZATION_RESULT',json.dumps(report,allow_nan=False),flush=True)
if __name__=='__main__':main()
