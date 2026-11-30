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
    # Independent transverse directions; their signed native time response
    # is measured rather than assuming initial residual descent persists.
    labels=['x_tf','x_trace','y_tf','y_trace']
    directions=[]
    for k in (0,1):
        v0=np.zeros_like(Mn);v0[...,k]=Mn[...,k]*inside
        grad=geo.mom_adj(v0)
        for mode in ('tf','trace'):
            a=-smooth(grad,mode)
            mx=float(np.max(abs(a)));assert mx>1e-20
            directions.append(a*(2e-9/mx))
    # New directions are independent regional H gradients and dense-region
    # Hamiltonian gradients, with the original four left unchanged.
    for region,mask in [('interior',inside),('dense',dense)]:
        for mode in ('tf','trace'):
            grad=geo.hgrad(K)*(Hn*mask)[...,None,None]
            a=-smooth(grad,mode)
            mx=float(np.max(abs(a)));assert mx>1e-20
            directions.append(a*(2e-9/mx));labels.append('H_'+region+'_'+mode)
    directions=np.stack(directions)
    c=np.asarray(json.loads(os.environ['PROBE_VECTOR']),float)
    assert c.shape==(8,) and np.isfinite(c).all() and np.max(abs(c[:4]))<=1.00000001 and np.max(abs(c[4:]))<=4.00000001 and np.any(c!=0)
    delta=np.einsum('a,a...ij->...ij',c,directions)
    assert np.max(abs(delta))<=40.0000001e-9
    deltaH=geo.hterm(K+delta)-geo.hterm(K);deltaM=geo.mom(delta)
    rr={}
    for label,m in masks.items():
        for typ,M,H in [('independent',Mi,Hi),('native_proxy',Mn,Hn)]:
            for k,a,b in [('H',H,deltaH)]+[(f'M{j+1}',M[...,j],deltaM[...,j]) for j in range(3)]:
                rr[f'{label}_{typ}_{k}']=float(np.linalg.norm((a+b)[m])/np.linalg.norm(a[m]))
    report['direction_labels']=labels
    report['scope']='signed native response candidate; not accepted solely by independent residual proxy'
    scale=1.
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
    print('T25021875_VECTOR_CANDIDATE',json.dumps(report,allow_nan=False),flush=True)
if __name__=='__main__':main()
