"""Transfer the archived t96 candidate to an isolated native checkpoint."""
import pathlib,sys,json,shutil,re,os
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
def joint_at(phi,u,at,tr,Gref,Kref):
    return (Kref-Gref*tr[...,None,None]/3)*np.exp(-4*(phi+u))[...,None,None]

def joint_controls():
    p=np.array([.03,.04]);u=np.array([.001,-.002])
    gt=np.broadcast_to(np.eye(3),(2,3,3)).copy();at=gt*0
    at[:,0,0]=.01;at[:,1,1]=-.01;tr=np.array([.1,.2])
    g,K,G,oldK,oldAt=transform(p,gt,at,tr,u)
    Q=np.broadcast_to(np.diag([1.,1.,-2.]),g.shape)*1e-6
    Kref=oldK+np.exp(-2*u)[...,None,None]*Q
    aa=joint_at(p,u,at,tr,G,Kref)
    recon=np.exp(4*(p+u))[...,None,None]*aa+G*tr[...,None,None]/3
    assert np.max(abs(recon-Kref))<1e-14
    assert np.max(abs(np.einsum('...ij,...ij->...',np.linalg.inv(gt),aa)))<1e-14
    assert np.max(abs(oldK-Kref))>1e-6
    print('JOINT_NATIVE_TRANSFER_CONTROLS_PASS',flush=True)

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
def controls():
    metadata_controls()
    joint_controls()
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
    report=json.loads((d/'projection/t96_regional_projection.json').read_text())
    best=report['best'];assert best['candidate_gate'] and len(best['ratios'])==24 and max(best['ratios'].values())<=1
    assert report['iteration']==131072
    with np.load(d/'projection/accepted_projection.npz') as a:
        u,Gref,Kref,o,h=[a[k] for k in ('phi_delta','metric','curvature','origin','delta')]
    assert np.isfinite(u).all() and np.any(u!=0) and np.max(abs(u))==best['max_phi_change']
    src=d/'reference/incoming/checkpoint.it_131072.h5';dst=d/'projected/incoming/checkpoint.it_131072.h5'
    shutil.copyfile(src,dst)
    comp=((0,0),(0,1),(0,2),(1,1),(1,2),(2,2))
    z,y,x=np.meshgrid(*[o[i]+h[i]*np.arange(u.shape[2-i]) for i in (2,1,0)],indexing='ij')
    mask=x*x+y*y+z*z<81
    assert np.any(mask) and not np.any(u[~mask])
    changes={}
    with h5py.File(src,'r') as f,h5py.File(dst,'r+') as w:
        names=[]
        f.visititems(lambda n,obj:names.append(n) if isinstance(obj,h5py.Dataset) else None)
        assert len(names)==860
        idx={}
        for n in names:
            m=re.fullmatch(r'(.+) it=131072 tl=0 rl=2',n)
            if m:idx[m[1].lower()]=n
        def raw(k):return f[idx[k]][...]
        def get(k):return raw(k)[mask]
        base=f[idx['ml_bssn::phi']]
        assert base.shape==u.shape and np.array_equal(base.attrs['origin'],o) and np.array_equal(base.attrs['delta'],h)
        def tensor(prefix,keys):
            a=np.empty((int(mask.sum()),3,3))
            for (i,j),k in zip(comp,keys):a[:,i,j]=a[:,j,i]=get(prefix+k)
            return a
        nk=['xyz'[i]+'xyz'[j] for i,j in comp];bk=[str(i+1)+str(j+1) for i,j in comp]
        phi=get('ml_bssn::phi');gt=tensor('ml_bssn::gt',bk);at=tensor('ml_bssn::at',bk);tr=get('ml_bssn::trk')
        g,K,G,KK0,aa0=transform(phi,gt,at,tr,u[mask])
        gi=np.linalg.inv(g)
        q=np.broadcast_to(np.diag([1.,1.,-2.]),g.shape)
        Q=.01*(q-g*np.einsum('...ij,...ij->...',gi,q)[...,None,None]/3)
        inc=np.exp(2*u[mask])[...,None,None]*(Kref[mask]-KK0)
        coeff=np.einsum('...ij,...ij->...',inc,Q)/np.einsum('...ij,...ij->...',Q,Q)
        assert np.max(abs(inc-coeff[...,None,None]*Q))<1e-10
        assert abs(np.max(abs(inc))-best['max_tracefree_K_increment'])<1e-10
        aa=joint_at(phi,u[mask],at,tr,Gref[mask],Kref[mask])
        KK=Gref[mask]*tr[...,None,None]/3+aa*np.exp(4*(phi+u[mask]))[...,None,None]
        assert np.max(abs(np.einsum('...ij,...ij->...',np.linalg.inv(gt),aa)))<1e-8
        gorig=tensor('admbase::g',nk);Korig=tensor('admbase::k',nk)
        errors={'old_g':rel(g,gorig),'old_K':rel(K,Korig),'new_g':rel(G,Gref[mask]),'new_K':rel(KK,Kref[mask])}
        assert max(errors.values())<=1e-8,errors
        for (i,j),k in zip(comp,nk):
            assert np.array_equal(Gref[...,i,j][~mask],raw('admbase::g'+k)[~mask])
            assert rel(Kref[...,i,j][~mask],raw('admbase::k'+k)[~mask])<=1e-8
        rho,eps,p=[get('hydrobase::'+k) for k in ('rho','eps','press')]
        v=np.stack([get(f'hydrobase::vel[{i}]') for i in range(3)],axis=-1)
        old,new=hydro(gorig,rho,eps,p,v),hydro(Gref[mask],rho,eps,p,v)
        errors.update({k:rel(get(k),a) for k,a in old.items()})
        assert max(errors.values())<=1e-8,errors
        # Measure the true evolution response to independent signed directions.
        # Validate the exact archived joint candidate above before altering it.
        pscale=float(os.environ['PHI_SCALE']);kscale=float(os.environ['K_SCALE'])
        assert abs(pscale)<=1 and abs(kscale)<=1
        mode=os.environ['TENSOR_MODE']
        assert mode in ('plane','shear')
        xx,yy,zz=x[mask],y[mask],z[mask]
        T=np.zeros_like(inc)
        if mode=='plane':
            T[:,0,0]=xx*xx-yy*yy;T[:,1,1]=-T[:,0,0];T[:,0,1]=T[:,1,0]=2*xx*yy
        else:
            T[:,0,2]=T[:,2,0]=xx*zz;T[:,1,2]=T[:,2,1]=yy*zz
        T=.01*T/81
        T-=g*np.einsum('...ij,...ij->...',gi,T)[...,None,None]/3
        alt=coeff[...,None,None]*T
        assert np.max(abs(np.einsum('...ij,...ij->...',gi,alt)))<1e-12
        assert np.max(abs(alt))>0
        # pscale now selects the already measured positive curvature direction,
        # not a conformal perturbation. Metric remains identical.
        du=np.zeros_like(u[mask])
        G=g*np.exp(4*du)[...,None,None]
        KK=np.exp(-2*du)[...,None,None]*(K-g*tr[...,None,None]/3+pscale*inc+kscale*alt)+G*tr[...,None,None]/3
        aa=joint_at(phi,du,at,tr,G,KK)
        assert np.max(abs(np.einsum('...ij,...ij->...',np.linalg.inv(gt),aa)))<1e-8
        new=hydro(G,rho,eps,p,v)
        changes['ml_bssn::phi']=phi+du
        for (i,j),k,l in zip(comp,nk,bk):
            changes['admbase::g'+k]=G[:,i,j]
            changes['admbase::k'+k]=KK[:,i,j]
            changes['ml_bssn::at'+l]=aa[:,i,j]
        changes.update({k:get(k)+(a-old[k]) for k,a in new.items()})
        assert len(changes)==25
        for k,a in changes.items():
            n=idx[k];v0=raw(k);v0[mask]=a
            assert np.isfinite(v0).all();w[n][...]=v0
            assert np.array_equal(w[n][...],v0)
        changed={idx[k] for k in changes}
        for n in names:
            if n in changed:assert np.array_equal(f[n][...][~mask],w[n][...][~mask])
            else:assert same(f[n][...],w[n][...]),(n,str(f[n].dtype))
    receipt={'changed_fields':len(changes),'unchanged_datasets':860-len(changes),'changed_points':int(mask.sum()),'representation_errors':errors,'scope':'fine current timelevel only; unchanged old timelevels; native diagnostics not overwritten; not certified restart'}
    (d/'transfer.json').write_text(json.dumps(receipt,indent=2,allow_nan=False))
    print('NATIVE_TRANSFER',json.dumps(receipt),flush=True)
if __name__=='__main__':main()
