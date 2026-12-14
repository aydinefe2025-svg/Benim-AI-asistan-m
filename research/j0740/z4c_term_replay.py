"""Independent reconstruction of the five native Z4c momentum-constraint terms.
No evolution or field mutation; attribution only after native replay gate."""
import json,sys,zipfile
import numpy as np
from spatial_audit import load,partition

def sym(a):
    return a[..., [0,1,2,1,3,4,2,4,5]].reshape(a.shape[:-1]+(3,3))

def deriv(a,k,order,dx):
    weights={2:[.5],4:[2/3,-1/12],6:[3/4,-3/20,1/60]}[order]
    return sum(w*(np.roll(a,-j,axis=k)-np.roll(a,j,axis=k)) for j,w in enumerate(weights,1))/dx

def terms(g,A,K,chi,alpha,beta,Tti,Tij,order,dx):
    # Native calc_inv(g,1) assumes conformal determinant = 1.
    u=np.linalg.inv(g)*np.linalg.det(g)[...,None,None]
    Au=u@A@u
    dK=np.stack([deriv(K,k,order,dx) for k in range(3)],axis=-1)
    dc=np.stack([deriv(chi,k,order,dx) for k in range(3)],axis=-1)
    dg=np.stack([deriv(g,k,order,dx) for k in range(3)],axis=-1)
    div=np.zeros(K.shape+(3,))
    for k in range(3):
        du=-u@dg[...,k]@u
        dAu=du@A@u+u@deriv(A,k,order,dx)@u+u@A@du
        div+=dAu[..., :,k]
    gamma=np.zeros_like(div)
    for a in range(3):
        for b in range(3):
            for c in range(3):
                for l in range(3):
                    gamma[...,a]+=.5*u[...,a,l]*(dg[...,l,c,b]+dg[...,l,b,c]-dg[...,b,c,l])*Au[...,b,c]
    Si=-(Tti-np.einsum('...ij,...j->...i',Tij,beta))/alpha[...,None]
    return np.stack([div,gamma,-2/3*np.einsum('...ij,...j->...i',u,dK),-1.5*np.einsum('...ij,...j->...i',Au,dc)/(1+chi[...,None]),-8*np.pi*np.einsum('...ij,...j->...i',u,Si)],axis=-2)

def fields(z,it):
    def v(name,n):return load(z,name,it,65,-24.,n)[0]
    return (sym(v('z4c-gamma_tilde',6))+np.eye(3),sym(v('z4c-a_tilde',6)),v('z4c-k_hat',1)[...,0]+2*v('z4c-theta',1)[...,0],v('z4c-chi',1)[...,0],1+v('z4c-alphag',1)[...,0],v('z4c-betag',3),v('tmunubasex-etti',3),sym(v('tmunubasex-etij',6)))

def summarize(a,b,native0,native1,mask):
    names=['div_A','connection_A','trace_gradient','chi_gradient','matter']
    out={}
    for i,label in enumerate(['excluded_boundary','core','envelope','low_density']):
        if i==0:continue
        k=mask==i; delta=b[k]-a[k]; total=delta.sum(axis=-2)
        dn=native1[k]-native0[k]
        norm=float(np.sum(dn*dn))
        out[label]={'points':int(k.sum()),'native_increment_squared':norm,'terms_initial_rms':dict(zip(names,np.sqrt(np.mean(a[k]**2,axis=(0,2))).tolist())),'terms_final_rms':dict(zip(names,np.sqrt(np.mean(b[k]**2,axis=(0,2))).tolist())),'increment_cross_projection':dict(zip(names,(np.einsum('pti,pi->t',delta,dn)/norm).tolist())),'reconstructed_increment_squared':float(np.sum(total**2))}
    return out

def selftest():
    n=9; shape=(n,)*3; q=np.indices(shape,dtype=float)
    g=np.broadcast_to(np.eye(3),shape+(3,3)).copy()
    A=np.zeros_like(g); A[...,0,0]=q[0]; K=3*q[0]; chi=np.zeros(shape); alpha=np.ones(shape); beta=np.zeros(shape+(3,)); Tti=beta.copy(); Tti[...,0]=1/(8*np.pi)
    t=terms(g,A,K,chi,alpha,beta,Tti,np.zeros_like(g),4,1)
    assert np.max(np.abs(t[3:-3,3:-3,3:-3].sum(axis=-2)))<1e-12
    assert np.allclose(t[4,4,4,:,0],[1,0,-2,0,1])
    Tti[...,0]*=2
    t=terms(g,A,K,chi,alpha,beta,Tti,np.zeros_like(g),4,1)
    assert np.allclose(t[4,4,4].sum(axis=-2),[1,0,0])
    print('manufactured exact cancellation and matter perturbation PASS')

def main(path,final):
    with zipfile.ZipFile(path) as z:
        r=load(z,'hydrobasex-rho',0,64,-23.625,1)[0][...,0]
        p=np.pad(r,1,mode='edge')
        rho=sum(p[i:i+65,j:j+65,k:k+65] for i in (0,1) for j in (0,1) for k in (0,1))/8
        mask=partition(rho,4); interior=mask!=0
        native=[load(z,'z4c-mtc',it,65,-24.,3)[0] for it in (0,final)]
        f=[fields(z,it) for it in (0,final)]
        scores={}; best=None
        for order in (2,4,6):
            ts=[terms(*x,order,.75) for x in f]
            err=[float(np.linalg.norm((t.sum(axis=-2)-m)[interior])/np.linalg.norm(m[interior])) for t,m in zip(ts,native)]
            scores[str(order)]=err
            if best is None or max(err)<best[0]:best=(max(err),order,ts)
        out={'relative_replay_error':scores,'best_order':best[1],'replay_pass':best[0]<1e-6,'physical_stability_certified':False}
        if out['replay_pass']:
            out['regions']=summarize(*best[2],*native,mask)
        print(json.dumps(out,indent=2,allow_nan=False))
        if not out['replay_pass']:raise SystemExit('native replay failed; attribution forbidden')
if __name__=='__main__':
    if sys.argv[1]=='--selftest':selftest()
    else:main(sys.argv[1],int(sys.argv[2]))
