"""Candidate only: independent physical ADM momentum and curvature adjoint on exact t120 state."""
import os, pathlib, json, shutil
import numpy as np, h5py
from scipy.ndimage import gaussian_filter
from scipy.optimize import minimize
from coupled_projection import Geometry, source, d, contract, ricci_scalar, tests
D=pathlib.Path('evidence')
COMP=((0,0),(0,1),(0,2),(1,1),(1,2),(2,2))
def main():
    tests()
    src=D/'incoming/checkpoint.it_163840.h5'
    with h5py.File(src,'r') as f:
        names=[];f.visititems(lambda n,o:names.append(n) if isinstance(o,h5py.Dataset) else None)
        assert len(names)==860
        idx={n.split(' it=')[0].lower():n for n in names if n.endswith(' it=163840 tl=0 rl=2')}
        def get(k):return f[idx[k]][...]
        def tensor(prefix,keys):
            a=np.empty(get(prefix+keys[0]).shape+(3,3))
            for (i,j),k in zip(COMP,keys):a[...,i,j]=a[...,j,i]=get(prefix+k)
            return a
        nk=['xyz'[i]+'xyz'[j] for i,j in COMP];bk=[str(i+1)+str(j+1) for i,j in COMP]
        g=tensor('admbase::g',nk);K=tensor('admbase::k',nk)
        gt=tensor('ml_bssn::gt',bk);at=tensor('ml_bssn::at',bk)
        phi=get('ml_bssn::phi');tr=get('ml_bssn::trk')
        rho,eps,p=[get('hydrobase::'+k) for k in ('rho','eps','press')]
        v=np.stack([get(f'hydrobase::vel[{i}]') for i in range(3)],axis=-1)
        base=f[idx['ml_bssn::phi']];o=np.array(base.attrs['origin']);h=np.array(base.attrs['delta'])
        assert all(np.isfinite(a).all() for a in (g,K,gt,at,phi,tr,rho,eps,p,v))
        assert np.max(abs(K-np.exp(4*phi)[...,None,None]*at-g*tr[...,None,None]/3))<1e-10
        def native(k):
            nn=[n for n in names if n.endswith(' it=163840 tl=0 rl=2') and n.split(' it=')[0].split('::')[-1].lower()==k]
            assert len(nn)==1,(k,nn)
            return f[nn[0]][...]
        Hn=native('h');Mn=np.stack([native('m'+str(i)) for i in (1,2,3)],axis=-1)
    geo=Geometry(g,h);E,S,*_=source(g,rho,eps,p,v)
    q=np.einsum('...ij,...jk->...ik',geo.gi,K)
    terms={'div_K':sum(d(q[...,j,:],j,h) for j in range(3)),
           'grad_trace':-np.stack([d(np.trace(q,axis1=-2,axis2=-1),j,h) for j in range(3)],axis=-1),
           'connection_trace':np.einsum('...l,...li->...i',geo.tc,q),
           'connection_tensor':-np.einsum('...lji,...jl->...i',geo.ch,q),
           'matter':-8*np.pi*S}
    Mi=sum(terms.values());assert np.max(abs(Mi-(geo.mom(K)-8*np.pi*S)))<1e-12
    Hi=ricci_scalar(geo)+geo.hterm(K)-16*np.pi*E
    z,y,x=np.meshgrid(*[o[i]+h[i]*np.arange(rho.shape[2-i]) for i in (2,1,0)],indexing='ij')
    inside=np.zeros(rho.shape,bool);inside[4:-4,4:-4,4:-4]=True;inside&=z>=-1e-10
    dense=inside&(rho>=1e-4);assert dense.any()
    taper=np.maximum(1-(x*x+y*y+z*z)/81,0)**4
    masks={'interior':inside,'dense':dense}
    report={'terms':{},'scope':'physical covariant ADM decomposition and candidate checkpoint; not a native evolution or physical certificate'}
    for label,m in masks.items():
        report['terms'][label]={k:np.sqrt(np.mean(a[m]**2,axis=0)).tolist() for k,a in {**terms,'independent_M':Mi,'native_M':Mn}.items()}
    # Eight independent descent directions, each scaled in physical K units.
    def tf(a):return a-g*(contract(geo.gi,a)/3)[...,None,None]
    def smooth(a):
        a=gaussian_filter(a,sigma=(1.,1.,1.,0.,0.),mode='nearest')
        a=tf(a)*taper[...,None,None]
        # enforce equatorial reflection on negative ghost points where mirrored coordinate exists
        for iz in np.where(z[:,0,0]<-1e-10)[0]:
            j=int(round((-z[iz,0,0]-o[2])/h[2]))
            if 0<=j<a.shape[0]:
                sign=np.array([1,1,-1]);a[iz]=a[j]*sign[None,None,:,None]*sign[None,None,None,:]
        return a
    directions=[]
    for M,H in [(Mi,Hi),(Mn,Hn)]:
        for j in range(3):
            v0=np.zeros_like(M);v0[...,j]=M[...,j]*inside
            directions.append(-smooth(geo.mom_adj(v0)))
        directions.append(-smooth(geo.hgrad(K)*(H*inside)[...,None,None]))
    directions=np.stack([a*(1e-6/max(np.max(abs(a)),1e-30)) for a in directions])
    assert np.max(abs(contract(geo.gi,directions)))<1e-12
    dm=np.stack([geo.mom(a) for a in directions])
    dh=np.stack([contract(geo.hgrad(K),a) for a in directions])
    # Each quadratic ratio is computed on fixed masks, separately for native and independent residuals.
    qs=[]
    for label,m in masks.items():
        for typ,M,H in [('independent',Mi,Hi),('native_proxy',Mn,Hn)]:
            for k,base,change in [('H',H,dh)]+[(f'M{j+1}',M[...,j],dm[...,j]) for j in range(3)]:
                a=base[m];b=change[:,m];den=float(a@a);assert den>0
                qs.append((f'{label}_{typ}_{k}',b@a/den,b@b.T/den))
    def ratios(c):return np.array([1+2*u@c+c@Q@c for _,u,Q in qs])
    def obj(w):return -w[-1]
    opt=minimize(obj,np.zeros(9),method='SLSQP',bounds=[(-1,1)]*8+[(0,1)],constraints=[{'type':'ineq','fun':lambda w:1-ratios(w[:-1])-w[-1]}],options={'maxiter':250,'ftol':1e-12})
    report['optimizer']={'success':bool(opt.success),'message':str(opt.message),'linear_margin':float(opt.x[-1])}
    best=None
    for scale in (1,.5,.25,.125,.0625):
        c=opt.x[:-1]*scale
        delta=np.einsum('a,a...ij->...ij',c,directions)
        if not np.any(delta):continue
        deltaH=geo.hterm(K+delta)-geo.hterm(K);deltaM=geo.mom(delta)
        rr={}
        for label,m in masks.items():
            for typ,M,H in [('independent',Mi,Hi),('native_proxy',Mn,Hn)]:
                for k,a,b in [('H',H,deltaH)]+[(f'M{j+1}',M[...,j],deltaM[...,j]) for j in range(3)]:
                    rr[f'{label}_{typ}_{k}']=float(np.linalg.norm((a+b)[m])/np.linalg.norm(a[m]))
        if max(rr.values())<=1 and min(rr.values())<1-1e-8:
            best=(c,delta,rr);break
    if best is None:
        (D/'projection.json').write_text(json.dumps(report,allow_nan=False))
        raise SystemExit('No jointly improving local candidate; no native restart authorized')
    c,delta,rr=best
    assert np.max(abs(contract(geo.gi,delta)))<1e-12 and np.max(abs(delta))<8.1e-6
    report.update({'ratios':rr,'coefficients':c.tolist(),'max_K_delta':float(np.max(abs(delta)))})
    dst=D/'candidate.h5';shutil.copyfile(src,dst)
    with h5py.File(dst,'r+') as f:
        for (i,j),k,l in zip(COMP,nk,bk):
            for key,inc in [('admbase::k'+k,delta[...,i,j]),('ml_bssn::at'+l,np.exp(-4*phi)*delta[...,i,j])]:
                a=f[idx[key]][...];b=a+inc;assert np.isfinite(b).all();f[idx[key]][...]=b
    (D/'projection.json').write_text(json.dumps(report,allow_nan=False))
    print('T120_ADJOINT_CANDIDATE',json.dumps(report,allow_nan=False),flush=True)
if __name__=='__main__':main()
