"""Gauge-only candidate using immutable native data; no constraint fitting."""
import json,sys,pathlib,zipfile,hashlib
import numpy as np
from scipy.sparse.linalg import LinearOperator,gmres
from scipy.fft import dstn,idstn
from spatial_audit import load,partition
from z4c_term_replay import sym,deriv

def d(a,k):return deriv(a,k,4,.75)
def dd(a,k):
    return (-np.roll(a,2,k)+16*np.roll(a,1,k)-30*a+16*np.roll(a,-1,k)-np.roll(a,-2,k))/(12*.75**2)
def operator(a,gu,contract,pot):
    z=pot*a
    for i in range(3):
        z+=contract[...,i]*d(a,i)-gu[...,i,i]*dd(a,i)
        for j in range(i):z-=2*gu[...,i,j]*d(d(a,i),j)
    return z
def interior(a):return a[4:-4,4:-4,4:-4]
def digest(a):return hashlib.sha256(a).hexdigest()

def solve_delta(alpha,gu,contract,pot,res):
    shape=interior(alpha).shape; size=int(np.prod(shape))
    def unpack(x):
        b=np.zeros_like(alpha);interior(b)[:]=x.reshape(shape);return b
    def matvec(x):return interior(operator(unpack(x),gu,contract,pot)).ravel()
    L=LinearOperator((size,size),matvec=matvec,dtype=np.float64)
    # Approximate inverse of positive constant-coefficient Dirichlet Laplacian.
    lam=np.zeros(shape)
    for k,n in enumerate(shape):
        theta=np.pi*np.arange(1,n+1)/(n+1)
        scale=float(np.median(interior(gu[...,k,k])))
        assert np.isfinite(scale) and scale>0
        s=[1,1,1];s[k]=n
        lam+=scale*(4*np.sin(theta/2)**2/.75**2).reshape(s)
    lam+=max(0.,float(np.median(interior(pot))))
    def precondition(x):return idstn(dstn(x.reshape(shape),type=1,norm='ortho')/lam,type=1,norm='ortho').ravel()
    M=LinearOperator((size,size),matvec=precondition,dtype=np.float64)
    rhs=-interior(res).ravel();history=[]
    x,info=gmres(L,rhs,M=M,rtol=1e-9,atol=0,restart=40,maxiter=30,callback=history.append,callback_type='pr_norm')
    true_ratio=float(np.linalg.norm(L@x-rhs)/np.linalg.norm(rhs))
    print('MAXIMAL_SLICING_SOLVER',info,len(history),true_ratio,flush=True)
    if info!=0 or not np.isfinite(true_ratio) or true_ratio>1e-8:raise RuntimeError(f'elliptic solve failed: {info}, residual {true_ratio}')
    return unpack(x),info

def selftest():
    n=33; q=np.indices((n,)*3,dtype=float);r2=((q-(n-1)/2)**2).sum(0); shape=r2.shape
    a=np.ones(shape);g=np.broadcast_to(np.eye(3),shape+(3,3)).copy();g*= (1+.5*np.exp(-r2/50))[...,None,None];g[...,0,1]=g[...,1,0]=.03*np.exp(-r2/50)
    c=.005*(q-(n-1)/2).transpose(1,2,3,0)*np.exp(-r2/50)[...,None];p=.03*np.exp(-r2/50)
    target=np.zeros(shape);u=interior(target); xx=np.indices(u.shape);u[:]=.001*np.prod(np.sin(np.pi*(xx+1)/(u.shape[0]+1)),axis=0)
    rhs=-operator(target,g,c,p)
    delta,info=solve_delta(a,g,c,p,rhs)
    assert np.max(np.abs(delta-target))<1e-10
    assert np.all(delta[:4]==0) and np.all(delta[-4:]==0)
    print('manufactured variable-coefficient solution and fixed boundary PASS',np.max(np.abs(delta-target)))

def main(archive,initial,out):
    with zipfile.ZipFile(archive) as z:
        def v(name,n,it=0):return load(z,name,it,65,-24.,n)[0]
        chi=v('z4c-chi',1)[...,0]+1
        g=sym(v('z4c-gamma_tilde',6))+np.eye(3)
        u=np.linalg.inv(g)*np.linalg.det(g)[...,None,None]
        gu=chi[...,None,None]*u
        A=sym(v('z4c-a_tilde',6))
        Au=u@A@u
        K=v('z4c-k_hat',1)[...,0]+2*v('z4c-theta',1)[...,0]
        alpha=1+v('z4c-alphag',1)[...,0]
        beta=v('z4c-betag',3)
        Tti=v('tmunubasex-etti',3); Tij=sym(v('tmunubasex-etij',6));Ttt=v('tmunubasex-ettt',1)[...,0]
        E=(Ttt-2*np.sum(beta*Tti,axis=-1)+np.einsum('...i,...ij,...j->...',beta,Tij,beta))/alpha**2
        S=np.einsum('...ij,...ij->...',gu,Tij)
        pot=np.einsum('...ij,...ij->...',A,Au)+K*K/3+4*np.pi*(E+S)
        dg=np.stack([d(g,k)/chi[...,None,None]-g*d(chi,k)[...,None,None]/chi[...,None,None]**2 for k in range(3)],axis=-1)
        contract=np.zeros(alpha.shape+(3,))
        for l in range(3):
            for i in range(3):
                for j in range(3):
                    for k in range(3):contract[...,l]+=.5*gu[...,i,j]*gu[...,l,k]*(dg[...,k,j,i]+dg[...,k,i,j]-dg[...,i,j,k])
        hc=v('z4c-hc',1)[...,0]
        r=load(z,'hydrobasex-rho',0,64,-23.625,1)[0][...,0];p=np.pad(r,1,mode='edge')
        rho=sum(p[i:i+65,j:j+65,k:k+65] for i in (0,1) for j in (0,1) for k in (0,1))/8
        mask=partition(rho,4)==2
        m=v('z4c-mtc',3,4)-v('z4c-mtc',3,0)
        norm=np.sum(m[mask]**2)
        projections={}
        for name,factor in [('z4c-k_hat',1),('z4c-theta',2)]:
            vals=[]
            for it in (0,4):
                metric=sym(v('z4c-gamma_tilde',6,it))+np.eye(3)
                inv=np.linalg.inv(metric)*np.linalg.det(metric)[...,None,None]
                field=v(name,1,it)[...,0]
                vals.append(-2/3*factor*np.einsum('...ij,...j->...i',inv,np.stack([d(field,k) for k in range(3)],axis=-1)))
            projections[name]=float(np.sum((vals[1]-vals[0])[mask]*m[mask])/norm)
        res=operator(alpha,gu,contract,pot)
        print(json.dumps({'trace_split_projection':projections,'initial_maximal_slicing_residual_rms':float(np.sqrt(np.mean(res[mask]**2))),'initial_alpha_H_rms':float(np.sqrt(np.mean((alpha[mask]*hc[mask])**2))),'initial_K_max':float(np.max(np.abs(K[mask]))),'initial_Theta_max':float(np.max(np.abs(v('z4c-theta',1)[...,0][mask])))},indent=2),flush=True)
        # Exact fourth-order discrete maximal slicing, fixed outer four vertex layers.
        selftest()
        delta,info=solve_delta(alpha,gu,contract,pot,res)
        candidate=alpha+delta
        actual=operator(candidate,gu,contract,pot)
        ratio=np.linalg.norm(interior(actual))/np.linalg.norm(interior(res))
        envelope=np.linalg.norm(actual[mask])/np.linalg.norm(res[mask])
        rel=np.max(np.abs(delta)/alpha)
        assert ratio<1e-6 and envelope<1e-5 and rel<.02 and candidate.min()>0,(ratio,envelope,rel,candidate.min())
        # Do not tune against momentum; only the physical maximal slicing equation.
        raw=pathlib.Path(initial).read_bytes()
        assert digest(raw)=='0d74b8bfbe62b26a1fa2fe6fc5cdefb9698f00489e9ab2f09681159f3ba75587'
        data=np.frombuffer(raw,dtype='<f8').copy().reshape(23,536769)
        old=data.copy()
        assert np.max(np.abs(data[12,:65**3].reshape(65,65,65).transpose(2,1,0)-alpha))<1e-12
        cell=sum(delta[i:i+64,j:j+64,k:k+64] for i in (0,1) for j in (0,1) for k in (0,1))/8
        data[12,:65**3]+=delta.transpose(2,1,0).ravel()
        data[12,65**3:]+=cell.transpose(2,1,0).ravel()
        assert np.array_equal(data[:12],old[:12]) and np.array_equal(data[13:],old[13:])
        assert data[12].min()>0
        dst=pathlib.Path(out);dst.write_bytes(data.tobytes())
        result={'elliptic_solver_info':int(info),'interior_residual_ratio':float(ratio),'envelope_residual_ratio':float(envelope),'max_relative_lapse_change':float(rel),'candidate_sha256':digest(dst.read_bytes()),'non_lapse_fields_bit_identical':True,'physical_stability_certified':False}
        print(json.dumps(result,indent=2),flush=True)
if __name__=='__main__':main(*sys.argv[1:])
