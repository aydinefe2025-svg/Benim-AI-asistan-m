"""Single bounded, full-field curvature correction with exact native BSSN momentum tangent.
No evolution-source, primitive, conserved-field or stored diagnostic changes.
Checkpoint history increments remain an experimental approximation; native acceptance is mandatory.
"""
import pathlib,sys,json,shutil
import numpy as np,h5py
from scipy.sparse.linalg import LinearOperator,lsmr
B=np.zeros((6,3,3))
PAIRS=((0,0),(0,1),(0,2),(1,1),(1,2),(2,2))
for q,(i,j) in enumerate(PAIRS): B[q,i,j]=B[q,j,i]=1
BK=[str(i+1)+str(j+1) for i,j in PAIRS]
AK=['xyz'[i]+'xyz'[j] for i,j in PAIRS]
def d(a,j,h):
    ax=2-j
    return (-np.roll(a,-2,ax)+8*np.roll(a,-1,ax)-8*np.roll(a,1,ax)+np.roll(a,2,ax))/(12*h[j])
def six(a):return np.stack([a[...,i,j] for i,j in PAIRS],axis=-1)
def tensor(x):return np.einsum('...q,qij->...ij',x,B)
def coefficients(gt,phi,A,K,h):
    inv=np.linalg.inv(gt)
    # The archived native ConstraintsInterior uses detgt=1 in its inverse.
    gi=inv*np.linalg.det(gt)[...,None,None]
    dg=np.stack([d(gt,j,h) for j in range(3)],axis=-3)
    ch=np.zeros(phi.shape+(3,3,3))
    for i in range(3):
        for j in range(3):
            for k in range(3):
                ch[...,i,j,k]=.5*sum(gi[...,i,l]*(dg[...,j,l,k]+dg[...,k,l,j]-dg[...,l,j,k]) for l in range(3))
    ph=np.stack([d(phi,j,h) for j in range(3)],axis=-1)
    C=np.zeros(phi.shape+(3,7));D=np.zeros(phi.shape+(3,3,7))
    C[...,:6]=-np.einsum('...jk,...ljk,qli->...iq',gi,ch,B)-np.einsum('...jk,...lji,qkl->...iq',gi,ch,B)+6*np.einsum('...jk,qki,...j->...iq',gi,B,ph)
    D[...,:6]=np.einsum('...jk,qki->...jiq',gi,B)
    D[...,6]=-2/3*np.eye(3)
    H=np.zeros(phi.shape+(7,))
    H[...,:6]=-2*np.einsum('...ij,...jk,...kl,qli->...q',gi,A,gi,B)
    H[...,6]=4/3*K
    return C,D,H,inv,gi
def forward(C,D,x,h):
    return np.einsum('...iq,...q->...i',C,x)+sum(np.einsum('...iq,...q->...i',D[...,j,:,:],d(x,j,h)) for j in range(3))
def adjoint(C,D,y,h):
    return np.einsum('...iq,...i->...q',C,y)-sum(d(np.einsum('...iq,...i->...q',D[...,j,:,:],y),j,h) for j in range(3))
def operators(C,D,H,inv,gt,h,valid,active,mirror):
    shape=valid.shape;n=int(active.sum());p=int(valid.sum())
    assert n>0 and p>0
    inv6=np.einsum('...ij,qij->...q',inv,B);gt6=six(gt)
    signs=np.array([1,1,-1,1,-1,1,1])
    def project(x):
        y=x.copy();y[...,:6]-=gt6*(np.sum(inv6*x[...,:6],axis=-1)/3)[...,None];return y
    def project_adj(x):
        y=x.copy();y[...,:6]-=inv6*(np.sum(gt6*x[...,:6],axis=-1)/3)[...,None];return y
    def expand(v):
        x=np.zeros(shape+(7,));x[active]=v.reshape(n,7)
        for iz,jz in mirror:x[iz]=x[jz]*signs
        return project(x)
    def restrict(x):
        a=project_adj(x)
        for iz,jz in mirror:a[jz]+=a[iz]*signs
        return a[active].ravel()
    return expand,restrict,n,p
def tests():
    rng=np.random.default_rng(42);sh=(9,11,13);h=(.4,.4,.4)
    g=np.broadcast_to(np.eye(3),sh+(3,3)).copy()
    g[...,0,0]+=rng.uniform(0,.01,sh);g[...,1,1]=1/g[...,0,0]
    ph=rng.normal(size=sh)*.01
    A=rng.normal(size=sh+(3,3))*.01;A=(A+np.swapaxes(A,-1,-2))/2
    K=rng.normal(size=sh)*.01
    C,D,H,inv,gi=coefficients(g,ph,A,K,h)
    valid=np.zeros(sh,bool);valid[2:-2,2:-2,2:-2]=True
    active=valid.copy();active[:4]=False
    ex,rs,n,p=operators(C,D,H,inv,g,h,valid,active,[(0,8),(1,7),(2,6),(3,5)])
    v=rng.normal(size=7*n);x=ex(v)
    y=rng.normal(size=sh+(3,));z=rng.normal(size=sh)
    lhs=np.sum(forward(C,D,x,h)*y)+np.sum(np.sum(H*x,axis=-1)*z)
    rhs=np.dot(rs(adjoint(C,D,y,h)+H*z[...,None]),v)
    assert np.isclose(lhs,rhs,rtol=1e-12,atol=1e-10)
    assert np.max(abs(np.einsum('...ij,...ij->...',inv,tensor(x[...,:6]))))<1e-12
    g=np.broadcast_to(np.eye(3),sh+(3,3)).copy();ph=np.zeros(sh);K=ph.copy();A=g*0
    C,D,H,inv,gi=coefficients(g,ph,A,K,h)
    x=np.zeros(sh+(7,));x[...,0]=np.arange(sh[2])*h[0]
    assert np.allclose(forward(C,D,x,h)[2:-2,2:-2,2:-2],np.array([1,0,0]))
    print('NATIVE_DISCRETE_OPERATOR_TESTS_PASS',flush=True)
def main(src,dst):
    tests()
    Dp=pathlib.Path('evidence')
    report={'scope':'bounded native-discrete curvature-only trial; original history increment limitation remains','physical_stability_certified':False}
    def record():
        (Dp/'native_projection.json').write_text(json.dumps(report,allow_nan=False,indent=2))
    with h5py.File(src,'r') as f:
        idx={n.lower():n for n in f}
        suffix=' it=344064 tl=0 rl=2'
        def ds(k):return f[idx[k.lower()+suffix]]
        def get(k):return ds(k)[...]
        gt=tensor(np.stack([get('ml_bssn::gt'+k) for k in BK],-1))
        A=tensor(np.stack([get('ml_bssn::at'+k) for k in BK],-1))
        phi=get('ml_bssn::phi');K=get('ml_bssn::trk')
        rho,eps,press=[get('hydrobase::'+k) for k in ('rho','eps','press')]
        v=np.stack([get('hydrobase::vel['+str(i)+']') for i in range(3)],-1)
        h=np.asarray(ds('ml_bssn::phi').attrs['delta']);o=np.asarray(ds('ml_bssn::phi').attrs['origin'])
        def native(k):
            names=[n for n in idx if n.endswith(suffix) and n.split(' it=')[0].split('::')[-1]==k]
            assert len(names)==1,(k,names)
            return f[idx[names[0]]][...]
        M=np.stack([native('m'+str(i)) for i in (1,2,3)],-1);Hn=native('h')
    assert np.allclose(h,.375,rtol=0,atol=1e-12)
    zline=o[2]+h[2]*np.arange(phi.shape[0])
    z,y,x=np.meshgrid(zline,o[1]+h[1]*np.arange(phi.shape[1]),o[0]+h[0]*np.arange(phi.shape[2]),indexing='ij')
    valid=np.zeros(phi.shape,bool);valid[4:-4,4:-4,4:-4]=True;valid&=z>=-1e-10
    active=valid&(x*x+y*y+z*z<8.5**2)&(z>1e-10)
    dense=valid&(rho>=1e-4)
    assert dense.any() and active.any()
    mirror=[]
    for iz in np.flatnonzero(zline < -1e-10):
        q=(-zline[iz]-o[2])/h[2];jz=int(round(q))
        assert abs(q-jz)<1e-9
        if 0<=jz<len(zline):mirror.append((int(iz),jz))
    C,D,H,inv,gi=coefficients(gt,phi,A,K,h)
    physical_g=np.exp(4*phi)[...,None,None]*gt
    vc=np.einsum('...ij,...j->...i',physical_g,v)
    v2=np.einsum('...i,...i->...',vc,v)
    assert np.all(v2[dense]<1) and np.all(v2[dense]>=0)
    S=np.zeros_like(v);S[dense]=(rho[dense]*(1+eps[dense])+press[dense])[:,None]*vc[dense]/(1-v2[dense,None])
    base=np.concatenate([six(A),K[...,None]],axis=-1)
    reconstructed=forward(C,D,base,h)-8*np.pi*S
    mismatch=float(np.linalg.norm((reconstructed-M)[dense])/max(np.linalg.norm(M[dense]),1e-30))
    report.update({'dense_points':int(dense.sum()),'active_points':int(active.sum()),'native_dense_relative_mismatch':mismatch,
                   'max_detgt_error':float(np.max(abs(np.linalg.det(gt)[valid]-1)))})
    record()
    assert mismatch<=1e-5,('native dense momentum reconstruction mismatch; no candidate written',mismatch)
    ex,rs,n,p=operators(C,D,H,inv,gt,h,valid,active,mirror)
    norms=np.linalg.norm(M[valid],axis=0);hn=float(np.linalg.norm(Hn[valid]))
    assert np.all(norms>0) and hn>0
    wm=1/norms;wh=1000/hn
    def mat(v):
        a=ex(v);return np.r_[(forward(C,D,a,h)[valid]*wm).ravel(),wh*np.sum(H*a,axis=-1)[valid]]
    def rmat(v):
        m=np.zeros(phi.shape+(3,));q=np.zeros(phi.shape)
        m[valid]=v[:3*p].reshape(p,3)*wm;q[valid]=v[3*p:]*wh
        return rs(adjoint(C,D,m,h)+H*q[...,None])
    rng=np.random.default_rng(413)
    a=rng.normal(size=7*n);b=rng.normal(size=4*p)
    aa=float(np.dot(mat(a),b));bb=float(np.dot(a,rmat(b)))
    adj_error=abs(aa-bb)/max(abs(aa),abs(bb),1)
    report['adjoint_relative_error']=adj_error;record()
    assert adj_error<=1e-10
    O=LinearOperator((4*p,7*n),matvec=mat,rmatvec=rmat,dtype=float)
    # Fixed desired residual reduction, not fitted coefficients or time-response sweep.
    target=np.r_[(-.01*M[valid]*wm).ravel(),-1e-6*Hn[valid]*wh]
    sol=lsmr(O,target,atol=1e-8,btol=1e-8,maxiter=400)
    u=ex(sol[0]);dA=tensor(u[...,:6]);dKtrace=u[...,6]
    delta=np.exp(4*phi)[...,None,None]*(dA+gt*dKtrace[...,None,None]/3)
    mx=float(np.max(abs(delta)));assert np.isfinite(mx) and mx>0
    scale=min(1.,4e-8/mx)
    u*=scale;delta*=scale
    dA=tensor(u[...,:6]);dKtrace=u[...,6]
    assert np.max(abs(delta-np.exp(4*phi)[...,None,None]*(dA+gt*dKtrace[...,None,None]/3)))<1e-15
    Q=np.einsum('...ij,...jk->...ik',gi,dA)
    dh=np.sum(H*u,axis=-1)+(2/3)*dKtrace**2-np.einsum('...ij,...ji->...',Q,Q)
    dm=forward(C,D,u,h)
    ratios=(np.linalg.norm((M+dm)[valid],axis=0)/norms).tolist()
    hr=float(np.linalg.norm((Hn+dh)[valid])/hn)
    report.update({'lsmr_stop':int(sol[1]),'iterations':int(sol[2]),'scale':scale,'max_abs_delta_physical_K':float(np.max(abs(delta))),
                   'predicted_local_native_M_ratios':ratios,'predicted_local_native_H_ratio':hr})
    record()
    assert all(r<1 for r in ratios) and hr<1,('local predicted constraints did not all decrease',ratios,hr)
    # The original file is immutable; write a separate candidate.  The same
    # small physical K increment is sampled on each existing time level,
    # as a documented approximation, not a claim of solved history dynamics.
    shutil.copyfile(src,dst)
    counts=[]
    with h5py.File(src,'r') as f,h5py.File(dst,'r+') as out:
        idx={n.lower():n for n in f}
        for rl in (0,1,2):
            for tl in (0,1,2):
                suffix=f' it=344064 tl={tl} rl={rl}'
                def ds(k):return f[idx[k.lower()+suffix]]
                def get(k):return ds(k)[...]
                p0=get('ml_bssn::phi');oo=np.asarray(ds('ml_bssn::phi').attrs['origin']);hh=np.asarray(ds('ml_bssn::phi').attrs['delta'])
                coords=[oo[k]+hh[k]*np.arange(p0.shape[2-k]) for k in range(3)]
                inds=[];good=[]
                for k,a in enumerate((coords[0],coords[1],abs(coords[2]))):
                    q=(a-o[k])/h[k];assert np.max(abs(q-np.rint(q)))<1e-9
                    q=np.rint(q).astype(int);good.append((q>=0)&(q<phi.shape[2-k]));inds.append(np.clip(q,0,phi.shape[2-k]-1))
                dd=delta[np.ix_(inds[2],inds[1],inds[0])].copy()
                dd[~(good[2][:,None,None]&good[1][None,:,None]&good[0][None,None,:])]=0
                sign=np.array([1,1,-1])
                dd[coords[2]<0]*=sign[None,None,None,:,None]*sign[None,None,None,None,:]
                if (rl,tl)==(2,0):dd=delta.copy()
                mask=np.any(dd!=0,axis=(-1,-2));assert mask.any()
                g=tensor(np.stack([get('admbase::g'+k)[mask] for k in AK],-1))
                gt0=tensor(np.stack([get('ml_bssn::gt'+k)[mask] for k in BK],-1))
                fac=np.exp(4*p0[mask])[:,None,None]
                assert np.max(abs(fac*gt0-g))<1e-10
                dk=dd[mask];dtr=np.einsum('...ij,...ij->...',np.linalg.inv(g),dk)
                da=(dk-g*dtr[:,None,None]/3)/fac
                assert np.max(abs(np.einsum('...ij,...ij->...',np.linalg.inv(gt0),da)))<1e-12
                assert np.max(abs(fac*da+g*dtr[:,None,None]/3-dk))<1e-12
                inc={'ml_bssn::trk':dtr}
                for (i,j),k,l in zip(PAIRS,AK,BK):
                    inc['admbase::k'+k]=dk[:,i,j];inc['ml_bssn::at'+l]=da[:,i,j]
                for k,v in inc.items():
                    a=get(k);a[mask]+=v
                    assert np.isfinite(a).all()
                    out[idx[k+suffix]][...]=a
                    assert np.array_equal(out[idx[k+suffix]][...],a)
                counts.append({'rl':rl,'tl':tl,'datasets':len(inc),'points':int(mask.sum())})
    assert len(counts)==9 and sum(x['datasets'] for x in counts)==117
    report['modified']=counts;report['stored_diagnostics_unchanged']=True
    record()
    print('NATIVE_DISCRETE_PROJECTION',json.dumps(report,allow_nan=False),flush=True)
if __name__=='__main__':
    if sys.argv[1:]==['--test']:tests()
    else:
        assert len(sys.argv)==3
        main(pathlib.Path(sys.argv[1]),pathlib.Path(sys.argv[2]))
