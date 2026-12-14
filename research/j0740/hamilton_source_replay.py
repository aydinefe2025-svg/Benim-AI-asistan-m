"""Independent reconstruction of initial native HC; reject attribution unless replay passes."""
import sys,json,zipfile,hashlib
import numpy as np
from spatial_audit import load,partition
from z4c_term_replay import sym,deriv
def d(a,k):return deriv(a,k,4,.75)
def dd(a,i,j):
    if i!=j:return d(d(a,i),j)
    return (-np.roll(a,2,i)+16*np.roll(a,1,i)-30*a+16*np.roll(a,-1,i)-np.roll(a,-2,i))/(12*.75**2)
def tr(a,b):return np.einsum('...ij,...ij->...',a,b)
def reconstruct(g,chi,A,K,G,alpha,beta,Ttt,Tti,Tij):
    u=np.linalg.inv(g)*np.linalg.det(g)[...,None,None]
    dg=np.stack([d(g,k) for k in range(3)],axis=-1)
    low=np.empty(chi.shape+(3,3,3))
    for a in range(3):
        for b in range(3):
            for c in range(3):low[...,a,b,c]=.5*(dg[...,a,b,c]+dg[...,a,c,b]-dg[...,b,c,a])
    conn=np.einsum('...ax,...xbc->...abc',u,low)
    upperlast=np.einsum('...abx,...xc->...abc',low,u)
    gd=np.einsum('...xy,...axy->...a',u,conn)
    dc=np.stack([d(chi,k) for k in range(3)],axis=-1)
    hess=np.stack([np.stack([dd(chi,i,j) for j in range(3)],axis=-1) for i in range(3)],axis=-2)-np.einsum('...xab,...x->...ab',conn,dc)
    # Scalar trace of native conformal-factor Ricci tensor.
    Rchi=2*tr(u,hess)-2.5*np.einsum('...ij,...i,...j->...',u,dc,dc)/chi
    R2=np.zeros_like(chi)
    for x in range(3):
        for y in range(3):R2-=.5*u[...,x,y]*tr(u,dd(g,x,y))
    dG=np.stack([d(G,k) for k in range(3)],axis=-1)
    dgd=np.stack([d(gd,k) for k in range(3)],axis=-1)
    Rgamma=chi*tr(u,np.einsum('...xa,...xb->...ab',g,dG))
    Rgamma_geom=chi*tr(u,np.einsum('...xa,...xb->...ab',g,dgd))
    Rconn=chi*(np.einsum('...ab,...x,...abx->...',u,gd,low)+np.einsum('...ab,...xay,...bxy->...',u,conn,upperlast)+np.einsum('...ab,...xby,...axy->...',u,conn,upperlast)+np.einsum('...ab,...xay,...xby->...',u,conn,upperlast))
    E=(Ttt-2*np.sum(beta*Tti,axis=-1)+np.einsum('...i,...ij,...j->...',beta,Tij,beta))/alpha**2
    return {'R_chi':Rchi,'R_metric_second':chi*R2,'R_Gamt_geometric':Rgamma_geom,'R_Gamt_difference':Rgamma-Rgamma_geom,'R_connection':Rconn,'minus_A2':-tr(A,u@A@u),'K_trace':2*K*K/3,'minus_16pi_E':-16*np.pi*E}
def selftest():
    shape=(13,)*3;z=np.zeros(shape);g=np.broadcast_to(np.eye(3),shape+(3,3)).copy();v=np.zeros(shape+(3,));a=np.zeros_like(g)
    for E in (0.,.001):
        ts=reconstruct(g,z+1,a,z,v,z+1,v,z+E,v,a)
        H=sum(ts.values())
        assert np.max(np.abs(H+16*np.pi*E))<1e-12
    print('flat vacuum and constant matter PASS',flush=True)
def main(path):
    selftest()
    with zipfile.ZipFile(path) as z:
        def v(name,n):return load(z,name,0,65,-24.,n)[0]
        g=sym(v('z4c-gamma_tilde',6))+np.eye(3);chi=1+v('z4c-chi',1)[...,0]
        A=sym(v('z4c-a_tilde',6));K=v('z4c-k_hat',1)[...,0]+2*v('z4c-theta',1)[...,0]
        G=v('z4c-gam_tilde',3);alpha=1+v('z4c-alphag',1)[...,0];beta=v('z4c-betag',3)
        H=v('z4c-hc',1)[...,0]
        Ttt=v('tmunubasex-ettt',1)[...,0];Tti=v('tmunubasex-etti',3);Tij=sym(v('tmunubasex-etij',6))
        rho=load(z,'hydrobasex-rho',0,64,-23.625,1)[0][...,0];p=np.pad(rho,1,mode='edge')
        rho=sum(p[i:i+65,j:j+65,k:k+65] for i in (0,1) for j in (0,1) for k in (0,1))/8
        mask=partition(rho,4);keep=mask!=0
        # Native conformal det=1 assumption; retain exact trace of inverse*metric rather than silently normalizing if not exact.
        det=np.linalg.det(g)
        assert np.all(np.isfinite(det)) and np.min(det[keep])>0 and np.min(alpha[keep])>0 and np.min(chi[keep])>0
        print(json.dumps({'numpy':np.__version__,'field_hashes':{n:hashlib.sha256(np.ascontiguousarray(a).tobytes()).hexdigest() for n,a in [('alpha',alpha),('H',H),('chi',chi),('g',g),('Ttt',Ttt)]},'alpha_H_envelope_RMS':float(np.sqrt(np.mean((alpha[mask==2]*H[mask==2])**2))),'alpha_range':[float(alpha[keep].min()),float(alpha[keep].max())],'max_det_deviation':float(np.max(np.abs(det[keep]-1)))},indent=2),flush=True)
        ts=reconstruct(g,chi,A,K,G,alpha,beta,Ttt,Tti,Tij)
        err=float(np.linalg.norm((sum(ts.values())-H)[keep])/np.linalg.norm(H[keep]))
        print('HC_NATIVE_REPLAY_RELATIVE_L2',err,flush=True)
        if not np.isfinite(err) or err>=1e-6:raise RuntimeError('native HC replay failed; no attribution')
        out={'replay_pass':True,'relative_L2':err,'regions':{},'physical_stability_certified':False}
        for i,name in [(1,'core'),(2,'envelope'),(3,'low_density')]:
            m=mask==i;h=H[m];den=np.sum(h*h)
            out['regions'][name]={'points':int(m.sum()),'H_rms':float(np.sqrt(np.mean(h*h))),'terms':{k:{'rms':float(np.sqrt(np.mean(a[m]**2))),'signed_projection':float(np.sum(a[m]*h)/den)} for k,a in ts.items()}}
        print(json.dumps(out,indent=2,allow_nan=False),flush=True)
if __name__=='__main__':
    if sys.argv[1]=='--selftest':selftest()
    else:main(sys.argv[1])
