"""Bounded candidate correction, not a native restart or stability certificate."""
import pathlib,sys,re,json,zipfile,shutil
import numpy as np,h5py
from coupled_projection import Geometry,contract,direct_ricci,discrete_ricci_conformal_ops,discrete_conformal_momentum_ops,exact_hamiltonian_controls,exact_momentum_controls,source
def basis(x,y,z):
    r2=x*x+y*y+z*z
    # C3 support, equatorial parity, four radial scales, optional quadrupole.
    return np.stack([np.maximum(1-r2/R**2,0.)**4*a for R in (3.,5.,7.,9.) for a in (np.ones_like(r2),(3*z*z-r2)/R**2)],axis=-1)
def nullspace(C):
    _,s,v=np.linalg.svd(C,full_matrices=True)
    rank=int(np.count_nonzero(s>max(s[0],1e-30)*1e-10))
    return v[rank:].T
def preflight():
    exact_hamiltonian_controls()
    exact_momentum_controls()
    z,y,x=np.meshgrid(np.arange(-2,3.),np.arange(-10,11.),np.arange(-10,11.),indexing='ij')
    b=basis(x,y,z)
    assert np.array_equal(b,b[::-1])
    assert np.all(b[x*x+y*y+z*z>=81]==0)
    C=np.array([[1.,2.,3.,4.],[3.,1.,2.,0.]])
    N=nullspace(C)
    assert N.shape==(4,2) and np.max(abs(C@N))<1e-12
    print('REGIONAL_PROJECTION_PREFLIGHT_PASS',flush=True)
def load():
    req={'gxx','gxy','gxz','gyy','gyz','gzz','kxx','kxy','kxz','kyy','kyz','kzz','rho','eps','press','vel[0]','vel[1]','vel[2]','h','m1','m2','m3'}
    with zipfile.ZipFile('source.zip') as z:
        n=[n for n in z.namelist() if n.endswith('corrected/checkpoints/checkpoint.it_32768.h5')]
        assert len(n)==1,n
        with z.open(n[0]) as r,open('checkpoint.h5','wb') as w:shutil.copyfileobj(r,w,1024*1024)
    data={}
    with h5py.File('checkpoint.h5','r') as f:
        def visit(n,o):
            if not isinstance(o,h5py.Dataset) or o.ndim!=3 or not re.search(r'\brl=2\b',n) or not re.search(r'\btl=0\b',n):return
            m=re.search(r'::([^ ]+)',n)
            if not m or m[1].lower() not in req:return
            k=m[1].lower();assert k not in data,k
            data[k]=(o[...],np.asarray(o.attrs['origin']),np.asarray(o.attrs['delta']))
        f.visititems(visit)
    assert set(data)==req,(req-set(data),set(data)-req)
    rho,o,h=data['rho'];shape=rho.shape
    assert all(a.shape==shape and np.array_equal(oo,o) and np.array_equal(hh,h) and np.isfinite(a).all() for a,oo,hh in data.values())
    def get(k):return data[k][0]
    def tensor(prefix):
        a=np.empty(shape+(3,3))
        for i,j in ((0,0),(0,1),(0,2),(1,1),(1,2),(2,2)):a[...,i,j]=a[...,j,i]=get(prefix+'xyz'[i]+'xyz'[j])
        return a
    return tensor('g'),tensor('k'),rho,get('eps'),get('press'),np.stack([get('vel[%d]'%i) for i in range(3)],axis=-1),get('h'),np.stack([get('m%d'%i) for i in (1,2,3)],axis=-1),o,h
def main():
    preflight()
    if sys.argv[1:]==['--preflight']:return
    g,K,rho,eps,p,v,Hn,Mn,o,h=load();sh=rho.shape
    z,y,x=np.meshgrid(*[o[i]+h[i]*np.arange(sh[2-i]) for i in (2,1,0)],indexing='ij')
    geo=Geometry(g,h);assert np.linalg.eigvalsh(g).min()>0
    tr=contract(geo.gi,K);A=K-g*tr[...,None,None]/3
    E,S,q,v2=source(g,rho,eps,p,v)
    R=direct_ricci(geo);H=R+geo.hterm(K)-16*np.pi*E;M=geo.mom(K)-8*np.pi*S
    B=basis(x,y,z)
    assert np.all(B[:,-4:]==0) and np.all(B[:,:,-4:]==0) and np.all(B[-4:]==0)
    valid=np.zeros(sh,bool);valid[4:-4,4:-4,4:-4]=True;valid&=z>=-1e-10
    masks=[valid&(rho>=1e-4),valid&(rho>=1e-5)&(rho<1e-4),valid&(rho<1e-5)]
    assert all(m.any() for m in masks)
    Fh,_=discrete_ricci_conformal_ops(geo,R)
    Fm,_=discrete_conformal_momentum_ops(geo,K,A,S,v2)
    A2=contract(geo.gi@A@geo.gi,A)
    Hcols=np.stack([Fh(B[...,i])+(12*A2-64*np.pi*q*v2/(1-v2))*B[...,i] for i in range(B.shape[-1])],axis=-1)
    Mcols=np.stack([Fm(B[...,i]) for i in range(B.shape[-1])],axis=-1)
    # Linearized conservation of the change confined to the finest patch;
    # no global mass or ADM angular-momentum claim.
    D=np.sqrt(np.linalg.det(g))*rho/np.sqrt(1-v2)
    J=np.sqrt(np.linalg.det(g))*(x*S[...,1]-y*S[...,0])
    w=np.where(z>1e-10,2.,np.where(abs(z)<=1e-10,1.,0.))*np.prod(h)
    C=np.stack([np.sum((w*D*(6+2*v2/(1-v2)))[...,None]*B,axis=(0,1,2)),np.sum((w*J*(10+4*v2/(1-v2)))[...,None]*B,axis=(0,1,2))])
    C/=np.maximum(np.linalg.norm(C,axis=1)[:,None],1e-30)
    N=nullspace(C);assert N.shape[1]>=2 and np.max(abs(C@N))<1e-10
    def rows(hweight):
        arr=[];rhs=[]
        # Weight each region/component by its measured initial RMS.
        # Native plus independent-delta is explicitly a proxy, never edited H/M.
        for j,m in enumerate(masks):
            for a,b,c in [(H,Hcols,hweight if j==0 else 1.),(Hn,Hcols,hweight if j==0 else 1.)]+[(a[...,k],Mcols[...,k,:],1.) for a in (M,Mn) for k in range(3)]:
                scale=c/max(np.linalg.norm(a[m]),1e-20)
                arr.append(b[m]*scale);rhs.append(-a[m]*scale)
        return np.concatenate(arr),np.concatenate(rhs)
    def diagnostics(H1,M1):
        result={}
        for i,m in enumerate(masks):
            for label,a,b in [('H',H,H1),('H_native_delta_proxy',Hn,Hn+H1-H)]+[(label+str(k+1),base[...,k],new[...,k]) for label,base,new in [('M',M,M1),('M_native_delta_proxy',Mn,Mn+M1-M)] for k in range(3)]:
                result[str(i)+'_'+label]=float(np.linalg.norm(b[m])/max(np.linalg.norm(a[m]),1e-30))
        return result
    results=[];best=None
    for weight in (1.,3.,10.):
        L,t=rows(weight)
        c=N@np.linalg.lstsq(L@N,t,rcond=1e-10)[0]
        u0=B@c
        assert np.isfinite(u0).all()
        # Bound amplitude, never accept a large arbitrary field change.
        u0*=min(1.,.002/max(np.max(abs(u0)),1e-30))
        for step in (.125,.25,.5,1.):
            u=u0*step;G=g*np.exp(4*u)[...,None,None]
            KK=np.exp(-2*u)[...,None,None]*A+G*tr[...,None,None]/3
            gg=Geometry(G,h);EE,SS,_,vv=source(G,rho,eps,p,v)
            HH=direct_ricci(gg)+gg.hterm(KK)-16*np.pi*EE;MM=gg.mom(KK)-8*np.pi*SS
            DD=np.sqrt(np.linalg.det(G))*rho/np.sqrt(1-vv)
            JJ=np.sqrt(np.linalg.det(G))*(x*SS[...,1]-y*SS[...,0])
            dm=float(np.sum(w*(DD-D))/max(abs(np.sum(w*D)),1e-30))
            dj=float(np.sum(w*(JJ-J))/max(abs(np.sum(w*J)),1e-30))
            ratios=diagnostics(HH,MM)
            ok=bool(max(ratios.values())<=1 and ratios['0_H']<1 and ratios['0_H_native_delta_proxy']<1 and max(abs(dm),abs(dj))<=1e-5)
            r={'dense_weight':weight,'step':step,'max_phi_change':float(np.max(abs(u))),'relative_fine_patch_baryon_change':dm,'relative_fine_patch_matter_J_change':dj,'ratios':ratios,'candidate_gate':ok}
            results.append(r);print('T24_CORRECTION_CANDIDATE',json.dumps(r,allow_nan=False),flush=True)
            if ok and (best is None or ratios['0_H']<best['ratios']['0_H']):
                best=r
                np.savez_compressed('evidence/accepted_projection.npz',phi_delta=u,metric=G,curvature=KK,origin=o,delta=h)
            del gg,G,KK,HH,MM,EE,SS,DD,JJ,vv
    report={'scope':'t24 corrected checkpoint bounded independent nonlinear ADM candidate; native residual plus independent delta is proxy, not native constraint evaluation; fine-patch conservation only','iteration':32768,'candidates':results,'best':best,'physical_stability_certified':False}
    pathlib.Path('evidence/t24_regional_projection.json').write_text(json.dumps(report,indent=2,allow_nan=False))
    print('T24_PROJECTION_RESULT',json.dumps({'best':best,'candidate_count':len(results)},allow_nan=False),flush=True)
if __name__=='__main__':main()
