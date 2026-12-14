"""Transfer the archived t24 candidate to an isolated native checkpoint."""
import pathlib,sys,json,shutil,re
import numpy as np,h5py

def hydro(g,rho,eps,p,v):
    cov=np.einsum('...ij,...j->...i',g,v)
    s=np.einsum('...i,...i->...',cov,v)
    assert np.all(s>=-1e-13) and np.all(s<1)
    det=np.linalg.det(g);assert np.all(det>0)
    W=1/np.sqrt(1-s);sg=np.sqrt(det);q=(rho*(1+eps)+p)*W**2
    return {'grhydro::dens':sg*rho*W,'grhydro::tau':sg*(q-p-rho*W),'hydrobase::w_lorentz':W,**{f'grhydro::scon[{i}]':sg*q*cov[...,i] for i in range(3)}}
def rel(a,b):return float(np.max(abs(a-b))/max(float(np.max(abs(b))),1e-30))
def transform(phi,gt,at,tr,u):
    fac=np.exp(4*phi)[...,None,None]
    g=fac*gt;K=fac*at+g*tr[...,None,None]/3
    G=g*np.exp(4*u)[...,None,None]
    aa=at*np.exp(-6*u)[...,None,None]
    KK=G*tr[...,None,None]/3+aa*np.exp(4*(phi+u))[...,None,None]
    return g,K,G,KK,aa
def same(a,b):
    a,b=np.asarray(a),np.asarray(b)
    if a.dtype!=b.dtype or a.shape!=b.shape:return False
    if a.dtype.names:return all(same(a[k],b[k]) for k in a.dtype.names)
    if not a.dtype.hasobject:return a.tobytes()==b.tobytes()
    for x,y in zip(a.flat,b.flat):
        if isinstance(x,np.ndarray) and isinstance(y,np.ndarray):
            if not same(x,y):return False
        elif isinstance(x,(str,bytes)) and type(x)==type(y):
            if x!=y:return False
        else:raise TypeError(f'unsupported metadata type: {type(x)}')
    return True
def metadata_controls():
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        with h5py.File(tmp+'/a.h5','w') as f:
            f['fixed']=np.array([b'abc',b'def'])
            f.create_dataset('vlen',data=['abc','def'],dtype=h5py.string_dtype())
            f['num']=np.array([np.nan,-0.,1.]);f['int']=np.array([1,2])
        with h5py.File(tmp+'/a.h5') as f:
            for k in f:
                a=f[k][...];assert same(a,a.copy()),k
            assert not same(f['num'][...],np.array([np.nan,0.,1.]))
            assert not same(f['fixed'][...],np.array([b'abc',b'xyz']))
            assert not same(f['vlen'][...],np.array([b'abc',b'xyz'],dtype=object))
            assert not same(f['int'][...],np.array([1,3]))
    print('CHECKPOINT_METADATA_CONTROLS_PASS',flush=True)
def sample(a,o,h,shape,oo,hh):
    coords=[oo[k]+hh[k]*np.arange(shape[2-k]) for k in range(3)]
    coords[2]=abs(coords[2])
    ii=[];valid=[]
    for k,c in enumerate(coords):
        q=(c-o[k])/h[k]
        assert np.max(abs(q-np.rint(q)))<1e-9,(k,o,h,oo,hh)
        q=np.rint(q).astype(int);valid.append((q>=0)&(q<a.shape[2-k]));ii.append(np.clip(q,0,a.shape[2-k]-1))
    out=a[np.ix_(ii[2],ii[1],ii[0])].copy()
    out[~(valid[2][:,None,None]&valid[1][None,:,None]&valid[0][None,None,:])]=0
    return out
def controls():
    z,y,x=np.meshgrid(np.arange(-2,5.),np.arange(-4,5.),np.arange(-4,5.),indexing='ij')
    a=x*x+y*y+z*z
    v=sample(a,[-4,-4,-2],[1,1,1],(3,5,5),[-4,-4,-2],[2,2,2])
    assert same(v,a[::2,::2,::2][:3])
    assert sample(a,[-4,-4,-2],[1,1,1],(1,1,1),[20,20,20],[1,1,1])[0,0,0]==0
    try:sample(a,[-4,-4,-2],[1,1,1],(1,1,1),[.5,0,0],[1,1,1])
    except AssertionError:pass
    else:raise AssertionError('unaligned coordinate must be rejected')

    metadata_controls()
    gt=np.broadcast_to(np.eye(3),(2,3,3)).copy()
    at=gt.copy()*0;at[:,0,0]=.01;at[:,1,1]=-.01
    tr=np.array([.1,.2]);p=np.array([.03,.04]);u=np.array([.001,-.002])
    g,K,G,KK,A=transform(p,gt,at,tr,u)
    assert rel(KK,np.exp(-2*u)[...,None,None]*(K-g*tr[...,None,None]/3)+G*tr[...,None,None]/3)<1e-14
    assert rel(np.einsum('...ij,...ij->...',np.linalg.inv(G),KK),tr)<1e-14
    assert np.max(abs(np.trace(A,axis1=-2,axis2=-1)))<1e-14
    _,_,G0,K0,_=transform(p,gt,at,tr,np.zeros(2))
    assert np.array_equal(g,G0) and np.array_equal(K,K0)
    assert rel(KK,np.exp(4*u)[...,None,None]*K)>1e-4 # reject stale conformal A
    rho=np.array([.001,.002]);eps=np.array([.1,.2]);pr=rho*.1;v=np.zeros((2,3))
    d=hydro(g,rho,eps,pr,v);e=hydro(G,rho,eps,pr,v)
    assert rel(e['grhydro::dens'],d['grhydro::dens']*np.exp(6*u))<1e-14
    print('NATIVE_TRANSFER_CONTROLS_PASS',flush=True)
def main():
    controls()
    if sys.argv[1:]==['--preflight']:return
    d=pathlib.Path('evidence')
    report=json.loads((d/'projection/t24_regional_projection.json').read_text())
    best=report['best'];assert best['candidate_gate'] and len(best['ratios'])==24 and max(best['ratios'].values())<=1
    assert report['iteration']==32768
    with np.load(d/'projection/accepted_projection.npz') as a:
        u,Gref,Kref,o,h=[a[k] for k in ('phi_delta','metric','curvature','origin','delta')]
    assert np.isfinite(u).all() and np.any(u!=0) and np.max(abs(u))==best['max_phi_change']
    src=d/'reference/incoming/checkpoint.it_32768.h5';dst=d/'projected/incoming/checkpoint.it_32768.h5'
    shutil.copyfile(src,dst)
    comp=((0,0),(0,1),(0,2),(1,1),(1,2),(2,2))
    changed={};rows=[]
    with h5py.File(src,'r') as f,h5py.File(dst,'r+') as w:
        names=[]
        f.visititems(lambda n,obj:names.append(n) if isinstance(obj,h5py.Dataset) else None)
        assert len(names)==860
        idx={}
        for n in names:
            m=re.fullmatch(r'(.+) it=32768 tl=(\d+) rl=(\d+)',n)
            if m and f[n].ndim==3:
                key=(m[1].lower(),int(m[2]),int(m[3]));assert key not in idx;idx[key]=n
        base=f[idx['ml_bssn::phi',0,2]]
        assert base.shape==u.shape and np.array_equal(base.attrs['origin'],o) and np.array_equal(base.attrs['delta'],h)
        nk=['xyz'[i]+'xyz'[j] for i,j in comp];bk=[str(i+1)+str(j+1) for i,j in comp]
        for rl in (0,1,2):
            for tl in (0,1,2):
                def native(k):return f[idx[k,tl,rl]]
                def raw(k):return native(k)[...]
                target=native('ml_bssn::phi')
                du=u if (tl,rl)==(0,2) else sample(u,o,h,target.shape,target.attrs['origin'],target.attrs['delta'])
                mask=du!=0;assert mask.any(),(tl,rl)
                def get(k):return raw(k)[mask]
                def tensor(prefix,keys):
                    a=np.empty((int(mask.sum()),3,3))
                    for (i,j),k in zip(comp,keys):a[:,i,j]=a[:,j,i]=get(prefix+k)
                    return a
                phi=get('ml_bssn::phi');gt=tensor('ml_bssn::gt',bk);at=tensor('ml_bssn::at',bk);tr=get('ml_bssn::trk')
                g,K,G,KK,aa=transform(phi,gt,at,tr,du[mask])
                gorig=tensor('admbase::g',nk);Korig=tensor('admbase::k',nk)
                errors={'old_g':rel(g,gorig),'old_K':rel(K,Korig)}
                if (tl,rl)==(0,2):
                    errors.update(new_g=rel(G,Gref[mask]),new_K=rel(KK,Kref[mask]))
                    assert max(errors.values())<=1e-8,errors
                    G,KK=Gref[mask],Kref[mask]
                assert max(errors.values())<=1e-8,(tl,rl,errors)
                rho,eps,p=[get('hydrobase::'+k) for k in ('rho','eps','press')]
                v=np.stack([get(f'hydrobase::vel[{i}]') for i in range(3)],axis=-1)
                old,new=hydro(gorig,rho,eps,p,v),hydro(G,rho,eps,p,v)
                errors.update({k:rel(get(k),a) for k,a in old.items()})
                assert max(errors.values())<=1e-8,(tl,rl,errors)
                changes={'ml_bssn::phi':phi+du[mask]}
                for (i,j),k,l in zip(comp,nk,bk):
                    changes['admbase::g'+k]=G[:,i,j];changes['admbase::k'+k]=KK[:,i,j];changes['ml_bssn::at'+l]=aa[:,i,j]
                changes.update({k:get(k)+(a-old[k]) for k,a in new.items()})
                assert len(changes)==25
                for k,a in changes.items():
                    n=idx[k,tl,rl];v0=raw(k);v0[mask]=a
                    assert np.isfinite(v0).all() and n not in changed
                    w[n][...]=v0
                    assert same(w[n][...],v0)
                    changed[n]=mask
                rows.append({'tl':tl,'rl':rl,'points':int(mask.sum()),'fields':25,'representation_errors':errors})
                print('TRANSFER_LEVEL',json.dumps(rows[-1]),flush=True)
        assert len(changed)==225
        for n in names:
            if n in changed:
                mask=changed[n];assert same(f[n][...][~mask],w[n][...][~mask]),n
            else:assert same(f[n][...],w[n][...]),(n,str(f[n].dtype))
    receipt={'changed_fields':len(changed),'unchanged_datasets':860-len(changed),'levels':rows,'scope':'same conformal perturbation on all aligned spatial and temporal levels; experimental constant increment, not solved temporal history; native diagnostics untouched'}
    (d/'transfer.json').write_text(json.dumps(receipt,indent=2,allow_nan=False))
    print('NATIVE_TRANSFER',json.dumps(receipt),flush=True)
if __name__=='__main__':main()
