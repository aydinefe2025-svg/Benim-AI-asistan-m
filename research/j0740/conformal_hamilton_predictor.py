"""Nonlinear conformal Hamiltonian predictor; frozen projected matter only during solve."""
import sys,json,zipfile,hashlib,pathlib
import numpy as np
from scipy.sparse.linalg import LinearOperator,gmres
from scipy.fft import dstn,idstn
from spatial_audit import load,partition
from hamilton_source_replay import reconstruct,d,dd,tr,sym
def inner(a):return a[4:-4,4:-4,4:-4]
def gradient(a):return np.stack([d(a,i) for i in range(3)],axis=-1)
def norm(a):return float(np.linalg.norm(inner(a).ravel()))
def solve(chi0,u,contract,rt,A2,E,K):
    def lap(a):
        v=-np.sum(contract*gradient(a),axis=-1)
        for i in range(3):
            for j in range(i+1):v+=(1 if i==j else 2)*u[...,i,j]*dd(a,i,j)
        return v
    def dot(a,b):return np.einsum('...ij,...i,...j->...',u,a,b)
    def H(c):
        dc=gradient(c)
        return 2*lap(c)-2.5*dot(dc,dc)/c+c*rt-A2*(c/chi0)**3+2*K*K/3-16*np.pi*E
    c=chi0.copy();initial=norm(H(c));assert initial>0
    shape=inner(c).shape;n=int(np.prod(shape))
    def unpack(x):
        a=np.zeros_like(c);inner(a)[:]=x.reshape(shape);return a
    lam=np.zeros(shape)
    for k,N in enumerate(shape):
        q=np.arange(1,N+1)*np.pi/(N+1);sh=[1,1,1];sh[k]=N
        lam+=(8*np.sin(q/2)**2/.75**2*float(np.median(inner(u[...,k,k])))).reshape(sh)
    M=LinearOperator((n,n),matvec=lambda x:idstn(dstn(x.reshape(shape),type=1,norm='ortho')/lam,type=1,norm='ortho').ravel(),dtype=float)
    for iteration in range(10):
        h=H(c);r=norm(h)
        print('HAMILTON_NEWTON',iteration,r,r/initial,flush=True)
        if r/initial<1e-7:break
        dc=gradient(c);pot=2.5*dot(dc,dc)/c**2+rt-3*A2*c**2/chi0**3
        def matvec(x):
            a=unpack(x)
            return -inner(2*lap(a)-5*dot(dc,gradient(a))/c+pot*a).ravel()
        L=LinearOperator((n,n),matvec=matvec,dtype=float);rhs=inner(h).ravel();hist=[]
        x,info=gmres(L,rhs,M=M,rtol=1e-8,atol=0,restart=40,maxiter=20,callback=hist.append,callback_type='pr_norm')
        rel=float(np.linalg.norm(L@x-rhs)/np.linalg.norm(rhs))
        print('HAMILTON_LINEAR',info,len(hist),rel,flush=True)
        assert info==0 and rel<1e-7
        delta=unpack(x)
        for k in range(12):
            candidate=c+delta*2.**(-k)
            if candidate.min()>0 and norm(H(candidate))<r:
                c=candidate;break
        else:raise RuntimeError('nonlinear line search failed')
    assert norm(H(c))/initial<1e-5
    return c,H(chi0),H(c)
def selftest():
    n=17;shape=(n,)*3;q=np.indices(shape);a=np.ones(shape);z=np.zeros(shape);u=np.broadcast_to(np.eye(3),shape+(3,3)).copy();v=np.zeros(shape+(3,))
    w=inner(a);p=np.indices(w.shape)
    w[:]+=.001*np.prod(np.sin(np.pi*(p+1)/(w.shape[0]+1)),axis=0)
    c,h0,h1=solve(a,u,v,z,z,z,z)
    assert np.max(np.abs(c-1))<1e-8
    assert np.array_equal(c[:4],a[:4])
    print('manufactured conformal vacuum PASS',flush=True)
def main(path,out):
    selftest()
    with zipfile.ZipFile(path) as z:
        def v(name,n):return load(z,name,0,65,-24.,n)[0]
        g=sym(v('z4c-gamma_tilde',6))+np.eye(3);chi=1+v('z4c-chi',1)[...,0]
        A=sym(v('z4c-a_tilde',6));K=v('z4c-k_hat',1)[...,0]+2*v('z4c-theta',1)[...,0]
        G=v('z4c-gam_tilde',3);alpha=1+v('z4c-alphag',1)[...,0];beta=v('z4c-betag',3)
        Ttt=v('tmunubasex-ettt',1)[...,0];Tti=v('tmunubasex-etti',3);Tij=sym(v('tmunubasex-etij',6));H=v('z4c-hc',1)[...,0]
        assert hashlib.sha256(np.ascontiguousarray(alpha).tobytes()).hexdigest()=='b94bc715c7d74294660052ebd92df0c3c88decdfa27a9a1bdc0278d60b796efe'
        assert hashlib.sha256(np.ascontiguousarray(H).tobytes()).hexdigest()=='375d087e9dabfd865d1963ec5a0d15de4f49e492383ea3a272e278453619267d'
        ts=reconstruct(g,chi,A,K,G,alpha,beta,Ttt,Tti,Tij)
        err=norm(sum(ts.values())-H)/norm(H)
        assert err<1e-6,err
        u=np.linalg.inv(g)*np.linalg.det(g)[...,None,None]
        dg=np.stack([d(g,k) for k in range(3)],axis=-1)
        low=np.empty(chi.shape+(3,3,3))
        for a in range(3):
            for b in range(3):
                for c in range(3):low[...,a,b,c]=.5*(dg[...,a,b,c]+dg[...,a,c,b]-dg[...,b,c,a])
        contract=np.einsum('...ij,...ax,...xij->...a',u,u,low)
        rt=sum(ts[k] for k in ('R_metric_second','R_Gamt_geometric','R_Gamt_difference','R_connection'))/chi
        c,h0,h1=solve(chi,u,contract,rt,-ts['minus_A2'],-ts['minus_16pi_E']/(16*np.pi),K)
        assert norm(h0-H)/norm(H)<1e-6
        ratio=c/chi;metric_change=float(np.max(np.abs(1/ratio-1)))
        assert np.all(np.isfinite(ratio)) and metric_change<.02 and np.max(np.abs(K))<1e-12
        r=load(z,'hydrobasex-rho',0,64,-23.625,1)[0][...,0];p=np.pad(r,1,mode='edge')
        rho=sum(p[i:i+65,j:j+65,k:k+65] for i in (0,1) for j in (0,1) for k in (0,1))/8
        m=partition(rho,4)==2;env=float(np.linalg.norm(h1[m])/np.linalg.norm(h0[m]));assert env<1e-4
        # Output factors in original RNSID x-fastest layout.
        cell=np.exp(sum(np.log(ratio[i:i+64,j:j+64,k:k+64]) for i in (0,1) for j in (0,1) for k in (0,1))/8)
        data=np.concatenate([ratio.transpose(2,1,0).ravel(),cell.transpose(2,1,0).ravel()]).astype('<f8').tobytes()
        pathlib.Path(out).write_bytes(data)
        print(json.dumps({'predictor_relative_residual':norm(h1)/norm(h0),'envelope_ratio':env,'metric_max_change':metric_change,'native_replay_error':err,'factor_sha256':hashlib.sha256(data).hexdigest(),'frozen_matter_predictor_only':True,'physical_stability_certified':False},indent=2),flush=True)
if __name__=='__main__':
    if sys.argv[1]=='--selftest':selftest()
    else:main(*sys.argv[1:])
