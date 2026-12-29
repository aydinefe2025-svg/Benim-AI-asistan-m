"""Candidate only: independent physical ADM momentum and curvature adjoint on exact t250.21875 state."""
import os, pathlib, json, shutil
import numpy as np, h5py
from scipy.ndimage import gaussian_filter
from scipy.optimize import minimize, linprog
from coupled_projection import Geometry, source, d, contract, ricci_scalar, tests
D=pathlib.Path('evidence')
COMP=((0,0),(0,1),(0,2),(1,1),(1,2),(2,2))
def main():
    tests()
    src=D/'incoming/checkpoint.it_341632.h5'
    with h5py.File(src,'r') as f:
        names=[];f.visititems(lambda n,o:names.append(n) if isinstance(o,h5py.Dataset) else None)
        assert len(names)==860
        idx={n.split(' it=')[0].lower():n for n in names if n.endswith(' it=341632 tl=0 rl=2')}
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
            nn=[n for n in names if n.endswith(' it=341632 tl=0 rl=2') and n.split(' it=')[0].split('::')[-1].lower()==k]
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
    # Expand only the failed eight-direction subspace: separate regional
    # gradients and isotropic trace from trace-free curvature directions.
    def tf(a):return a-g*(contract(geo.gi,a)/3)[...,None,None]
    def smooth(a,mode):
        a=gaussian_filter(a,sigma=(1.,1.,1.,0.,0.),mode='nearest')
        a=(tf(a) if mode=='tf' else g*(contract(geo.gi,a)/3)[...,None,None])*taper[...,None,None]
        for iz in np.where(z[:,0,0]<-1e-10)[0]:
            j=int(round((-z[iz,0,0]-o[2])/h[2]))
            if 0<=j<a.shape[0]:
                sign=np.array([1,1,-1]);a[iz]=a[j]*sign[None,None,:,None]*sign[None,None,None,:]
        return a
    directions=[];labels=[]
    for typ,M,H in [('independent',Mi,Hi),('native_proxy',Mn,Hn)]:
        for region,mask in masks.items():
            grads=[]
            for j in range(3):
                v0=np.zeros_like(M);v0[...,j]=M[...,j]*mask
                grads.append(geo.mom_adj(v0))
            grads.append(geo.hgrad(K)*(H*mask)[...,None,None])
            for j,grad in enumerate(grads):
                for mode in ('tf','trace'):
                    a=-smooth(grad,mode)
                    mx=float(np.max(abs(a)))
                    if mx>1e-20:
                        directions.append(a*(1e-6/mx));labels.append(f'{typ}_{region}_{j}_{mode}')
    directions=np.stack(directions);n=len(directions)
    assert n>8 and np.isfinite(directions).all()
    report['direction_labels']=labels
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
    # Linear max-min first, avoiding the zero initial point of SLSQP.
    A=np.stack([np.r_[2*u,1.] for _,u,Q in qs])
    # Scale each row by the same factor, retaining the common physical margin.
    scaleA=1e6
    lp=linprog(np.r_[np.zeros(n),-1.],A_ub=A*scaleA,b_ub=np.zeros(len(qs)),bounds=[(-1,1)]*n+[(0,1)],method='highs')
    assert lp.success,lp.message
    def obj(w):return -w[-1]
    opt=minimize(obj,lp.x,method='SLSQP',bounds=[(-1,1)]*n+[(0,1)],constraints=[{'type':'ineq','fun':lambda w:(1-ratios(w[:-1])-w[-1])*scaleA}],options={'maxiter':350,'ftol':1e-10})
    report['optimizer']={'success':bool(opt.success),'message':str(opt.message),'linear_margin':float(lp.x[-1]),'quadratic_margin':float(opt.x[-1]),'directions':n,'linear_response':{name:float(2*u@lp.x[:-1]) for name,u,Q in qs}}
    best=None
    for scale in (1,.5,.25,.125,.0625,.03125,.015625,.0078125):
        c=(opt.x[:-1] if opt.x[-1]>0 else lp.x[:-1])*scale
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
    # Use the selected joint descent, calibrated to the observed native
    # deficit rather than reusing a large arbitrary curvature perturbation.
    deficit=8.670225458e-7
    reduction=min(1-rr['interior_native_proxy_M1'],1-rr['interior_native_proxy_M2'])
    assert reduction>0
    scale=min(1.,2*deficit/reduction)*float(os.environ['PROBE_SCALE'])
    assert 0<scale<=4
    delta*=scale
    assert np.isfinite(delta).all() and np.max(abs(delta))<=n*4.000001e-6
    dst=D/'candidate.h5';shutil.copyfile(src,dst)
    levels=[]
    with h5py.File(src,'r') as f,h5py.File(dst,'r+') as out:
        index={n.lower():n for n in f}
        for rl in (0,1,2):
            for tl in (0,1,2):
                suffix=f' it=341632 tl={tl} rl={rl}'
                def ds(k):return f[index[k.lower()+suffix]]
                def raw(k):return ds(k)[...]
                target=ds('ml_bssn::phi');oo=np.asarray(target.attrs['origin']);hh=np.asarray(target.attrs['delta'])
                coords=[oo[k]+hh[k]*np.arange(target.shape[2-k]) for k in range(3)]
                inds=[];valid=[]
                for k,a in enumerate((coords[0],coords[1],abs(coords[2]))):
                    q=(a-o[k])/h[k];assert np.max(abs(q-np.rint(q)))<1e-9
                    q=np.rint(q).astype(int);valid.append((q>=0)&(q<rho.shape[2-k]));inds.append(np.clip(q,0,rho.shape[2-k]-1))
                dd=delta[np.ix_(inds[2],inds[1],inds[0])].copy()
                dd[~(valid[2][:,None,None]&valid[1][None,:,None]&valid[0][None,None,:])]=0
                sign=np.array([1,1,-1])
                dd[coords[2]<0]*=sign[None,None,None,:,None]*sign[None,None,None,None,:]
                if (rl,tl)==(2,0):dd=delta.copy()
                mask=np.any(dd!=0,axis=(-1,-2));assert mask.any()
                def tensor(prefix,keys):
                    a=np.empty((int(mask.sum()),3,3))
                    for (i,j),k in zip(COMP,keys):a[:,i,j]=a[:,j,i]=raw(prefix+k)[mask]
                    return a
                gg=tensor('admbase::g',nk);kk=tensor('admbase::k',nk)
                gt0=tensor('ml_bssn::gt',bk);at0=tensor('ml_bssn::at',bk)
                phi0=target[...][mask];tr0=raw('ml_bssn::trk')[mask]
                fac=np.exp(4*phi0)[:,None,None]
                assert np.max(abs(fac*gt0-gg))<1e-10
                assert np.max(abs(fac*at0+gg*tr0[:,None,None]/3-kk))<1e-10
                dk=dd[mask];dtr=contract(np.linalg.inv(gg),dk)
                dat=(dk-gg*dtr[:,None,None]/3)/fac
                assert np.max(abs(contract(np.linalg.inv(gt0),dat)))<1e-12
                assert np.max(abs(fac*dat+gg*dtr[:,None,None]/3-dk))<1e-12
                changes={'ml_bssn::trk':tr0+dtr}
                for (i,j),k,l in zip(COMP,nk,bk):
                    changes['admbase::k'+k]=kk[:,i,j]+dk[:,i,j]
                    changes['ml_bssn::at'+l]=at0[:,i,j]+dat[:,i,j]
                for k,a in changes.items():
                    n=index[k+suffix];v0=raw(k);v0[mask]=a
                    assert np.isfinite(v0).all();out[n][...]=v0
                    assert np.array_equal(out[n][...],v0)
                levels.append({'rl':rl,'tl':tl,'count':len(changes),'points':int(mask.sum()),'max_dK':float(np.max(abs(dk)))})
    assert len(levels)==9 and sum(x['count'] for x in levels)==117
    report.update({'coefficients':c.tolist(),'parent_ratios':rr,'scale':scale,'max_K_delta':float(np.max(abs(delta))),'levels':levels,'scope':'curvature-only joint candidate; metric, matter and stored diagnostics untouched; constant history increment experimental'})
    (D/'projection.json').write_text(json.dumps(report,allow_nan=False))
    print('T25021875_ADJOINT_CANDIDATE',json.dumps(report,allow_nan=False),flush=True)
if __name__=='__main__':main()
