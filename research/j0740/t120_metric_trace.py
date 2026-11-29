"""Bounded candidate correction, not a native restart or stability certificate."""
import pathlib,sys,re,json,zipfile,shutil
import numpy as np,h5py
from coupled_projection import Geometry,contract,direct_ricci,discrete_ricci_conformal_ops,discrete_conformal_momentum_ops,exact_hamiltonian_controls,exact_momentum_controls,source
from scipy.optimize import minimize, linprog

def constrained(a,Q,dense,all_margin=False):
    a=np.asarray(a,float);Q=np.asarray(Q,float)
    m,n=a.shape
    mark=np.zeros(m);mark[list(dense)]=1
    if all_margin:mark[:]=1
    assert Q.shape==(m,n,n) and np.allclose(Q,Q.transpose(0,2,1))
    G=np.c_[a,mark];obj=np.r_[np.zeros(n),-1.]
    lp=linprog(obj,A_ub=G,b_ub=np.zeros(m),bounds=[(-1,1)]*n+[(0,1)],method='highs')
    assert lp.success,lp.message
    def slack(x):
        v=x[:-1];return -a@v-np.einsum('i,kij,j->k',v,Q,v)-mark*x[-1]
    def jac(x):return np.c_[-a-2*np.einsum('kij,j->ki',Q,x[:-1]),-mark]
    starts=[np.zeros(n+1),lp.x*.01]
    sol=[minimize(lambda x:-x[-1],x,jac=lambda x:obj,bounds=[(-1,1)]*n+[(0,1)],constraints=[{'type':'ineq','fun':slack,'jac':jac}],method='SLSQP',options={'maxiter':300,'ftol':1e-13}) for x in starts]
    good=[s for s in sol if np.isfinite(s.x).all() and min(slack(s.x))>=-1e-11]
    x=max([np.zeros(n+1),*[s.x for s in good]],key=lambda x:x[-1])
    return {'x':x[:-1].tolist(),'margin':float(x[-1]),'slack':slack(x).tolist(),'linear_margin':float(lp.x[-1]),'solver_status':[int(s.status) for s in sol]}

def optimization_controls():
    a=np.array([[.2,0.],[-.1,.2]])
    Q=np.array([np.eye(2)*.01,np.eye(2)*.01])
    r=constrained(a,Q,[0],True)
    assert r['margin']>0.1 and min(r['slack'])>=-1e-9,r
    a=np.array([[.2],[-.2]])
    Q=np.array([[[.01]],[[.01]]])
    r=constrained(a,Q,[0],False)
    assert r['margin']<1e-9 and min(r['slack'])>=-1e-9,r
    print('CONSTRAINED_CONTROLS_PASS',flush=True)

def basis(x,y,z):
    r2=x*x+y*y+z*z
    # C3 support, equatorial parity, seven radial scales and even angular modes.
    return np.stack([np.maximum(1-r2/R**2,0.)**4*a for R in (2.,3.,4.,5.,6.,7.,9.) for a in (np.ones_like(r2),(3*z*z-r2)/R**2,(35*z**4-30*z*z*r2+3*r2*r2)/(8*R**4))],axis=-1)
def nullspace(C):
    _,s,v=np.linalg.svd(C,full_matrices=True)
    rank=int(np.count_nonzero(s>max(s[0],1e-30)*1e-10))
    return v[rank:].T
def curvature_direction(g,gi):
    q=np.broadcast_to(np.diag([1.,1.,-2.]),g.shape)
    return .01*(q-g*contract(gi,q)[...,None,None]/3)

def curvature_control():
    rng=np.random.default_rng(960)
    shape=(9,9,9)
    g=np.broadcast_to(np.eye(3),shape+(3,3)).copy()
    g[...,0,0]+= .03*rng.random(shape)
    geo=Geometry(g,np.array([.375]*3))
    K=.01*rng.normal(size=g.shape);K=(K+K.swapaxes(-1,-2))/2
    Q=curvature_direction(g,geo.gi)
    q=rng.normal(size=shape)*.001
    A=q[...,None,None]*Q
    assert np.max(abs(contract(geo.gi,A)))<1e-14
    e=1e-4
    Hfd=(geo.hterm(K+e*A)-geo.hterm(K-e*A))/(2*e)
    Mfd=(geo.mom(K+e*A)-geo.mom(K-e*A))/(2*e)
    assert np.linalg.norm(Hfd-contract(geo.hgrad(K),A))/np.linalg.norm(Hfd)<1e-7
    assert np.linalg.norm(Mfd-geo.mom(A))/np.linalg.norm(Mfd)<1e-7
    print('JOINT_CURVATURE_CONTROL_PASS',flush=True)

def preflight():
    curvature_control()
    optimization_controls()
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
    data={}
    with h5py.File('evidence/incoming/checkpoint.it_163840.h5','r') as f:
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
    B0=basis(x,y,z);nphi=B0.shape[-1]
    Z=np.zeros_like(B0)
    B=np.concatenate([B0,Z,Z],axis=-1)
    Bq=np.concatenate([Z,B0,Z],axis=-1)
    Bt=np.concatenate([Z,Z,B0],axis=-1)
    Tdir=.01*g/3
    Q=curvature_direction(g,geo.gi)
    assert np.max(abs(contract(geo.gi,Q)))<1e-12
    assert np.all(B[:,-4:]==0) and np.all(B[:,:,-4:]==0) and np.all(B[-4:]==0)
    valid=np.zeros(sh,bool);valid[4:-4,4:-4,4:-4]=True;valid&=z>=-1e-10
    masks=[valid&(rho>=1e-4),valid&(rho>=1e-5)&(rho<1e-4),valid&(rho<1e-5)]
    assert all(m.any() for m in masks)
    Fh,_=discrete_ricci_conformal_ops(geo,R)
    Fm,_=discrete_conformal_momentum_ops(geo,K,A,S,v2)
    A2=contract(geo.gi@A@geo.gi,A)
    Hcols=np.stack([Fh(B0[...,i])+(12*A2-64*np.pi*q*v2/(1-v2))*B0[...,i] for i in range(nphi)]+[contract(geo.hgrad(K),Q)*B0[...,i] for i in range(nphi)]+[contract(geo.hgrad(K),Tdir)*B0[...,i] for i in range(nphi)],axis=-1)
    Mcols=np.stack([Fm(B0[...,i]) for i in range(nphi)]+[geo.mom(Q*B0[...,i,None,None]) for i in range(nphi)]+[geo.mom(Tdir*B0[...,i,None,None]) for i in range(nphi)],axis=-1)
    # Linearized conservation of the change confined to the finest patch;
    # no global mass or ADM angular-momentum claim.
    D=np.sqrt(np.linalg.det(g))*rho/np.sqrt(1-v2)
    J=np.sqrt(np.linalg.det(g))*(x*S[...,1]-y*S[...,0])
    w=np.where(z>1e-10,2.,np.where(abs(z)<=1e-10,1.,0.))*np.prod(h)
    C=np.stack([np.sum((w*D*(6+2*v2/(1-v2)))[...,None]*B,axis=(0,1,2)),np.sum((w*J*(10+4*v2/(1-v2)))[...,None]*B,axis=(0,1,2))])
    C/=np.maximum(np.linalg.norm(C,axis=1)[:,None],1e-30)
    N=nullspace(C);assert N.shape[1]>=2 and np.max(abs(C@N))<1e-10
    # Every independently measured residual group is a hard inequality,
    # not a weighted compromise. Work in the conservation nullspace.
    V=B@N
    Vq=Bq@N;Vt=Bt@N
    scale=.002/(N.shape[1]*np.maximum(np.maximum(np.maximum(np.max(abs(V),axis=(0,1,2)),np.max(abs(Vq),axis=(0,1,2))),np.max(abs(Vt),axis=(0,1,2))),1e-30))
    del Vq,Vt
    T=N*scale[None,:]
    del V
    slopes=[];quadratics=[];names=[]
    for j,m in enumerate(masks):
        for label,a,b in [('H',H,Hcols),('H_native_delta_proxy',Hn,Hcols)]+[(label+str(k+1),a[...,k],Mcols[...,k,:]) for label,a in [('M',M),('M_native_delta_proxy',Mn)] for k in range(3)]:
            norm=np.linalg.norm(a[m]);assert norm>0
            X=(b[m]@T)/norm;r=a[m]/norm
            slopes.append(2*(X.T@r));quadratics.append(X.T@X);names.append(str(j)+'_'+label)
    dense=[names.index('0_H'),names.index('0_H_native_delta_proxy')]
    solutions=[]
    for all_margin in (True,False):
        q=constrained(np.array(slopes),np.array(quadratics),dense,all_margin)
        q['all_margin']=all_margin;q['groups']=names
        solutions.append(q)
        print('HARD_CONSTRAINT_SOLVER',json.dumps(q,allow_nan=False),flush=True)
    def diagnostics(H1,M1):
        result={}
        for i,m in enumerate(masks):
            for label,a,b in [('H',H,H1),('H_native_delta_proxy',Hn,Hn+H1-H)]+[(label+str(k+1),base[...,k],new[...,k]) for label,base,new in [('M',M,M1),('M_native_delta_proxy',Mn,Mn+M1-M)] for k in range(3)]:
                result[str(i)+'_'+label]=float(np.linalg.norm(b[m])/max(np.linalg.norm(a[m]),1e-30))
        return result
    results=[];best=None
    for sol in solutions:
        if sol['margin']<=1e-12:continue
        c=T@np.asarray(sol['x']);u0=B@c;q0=Bq@c;t0=Bt@c
        assert max(np.max(abs(q0)),np.max(abs(t0)))<=.002000000001
        assert np.isfinite(u0).all() and np.max(abs(u0))<=.002000000001
        assert np.max(abs(C@c))<1e-10
        for step in (.125,.25,.5,1.):
            u=u0*step;G=g*np.exp(4*u)[...,None,None]
            KK=np.exp(-2*u)[...,None,None]*(A+step*q0[...,None,None]*Q)+G*(tr+.01*step*t0)[...,None,None]/3
            gg=Geometry(G,h);EE,SS,_,vv=source(G,rho,eps,p,v)
            HH=direct_ricci(gg)+gg.hterm(KK)-16*np.pi*EE;MM=gg.mom(KK)-8*np.pi*SS
            DD=np.sqrt(np.linalg.det(G))*rho/np.sqrt(1-vv)
            JJ=np.sqrt(np.linalg.det(G))*(x*SS[...,1]-y*SS[...,0])
            dm=float(np.sum(w*(DD-D))/max(abs(np.sum(w*D)),1e-30))
            dj=float(np.sum(w*(JJ-J))/max(abs(np.sum(w*J)),1e-30))
            ratios=diagnostics(HH,MM)
            ok=bool(max(ratios.values())<=1 and ratios['0_H']<1 and ratios['0_H_native_delta_proxy']<1 and max(abs(dm),abs(dj))<=1e-5)
            r={'all_margin':sol['all_margin'],'predicted_margin':sol['margin'],'step':step,'max_phi_change':float(np.max(abs(u))),'max_trace_change':float(np.max(abs(.01*step*t0))),'max_tracefree_K_increment':float(np.max(abs(step*q0[...,None,None]*Q))),'relative_fine_patch_baryon_change':dm,'relative_fine_patch_matter_J_change':dj,'ratios':ratios,'candidate_gate':ok}
            results.append(r);print('T120_CORRECTION_CANDIDATE',json.dumps(r,allow_nan=False),flush=True)
            if ok and (best is None or ratios['0_H']<best['ratios']['0_H']):
                best=r
                np.savez_compressed('evidence/accepted_projection.npz',phi_delta=u,metric=G,curvature=KK,origin=o,delta=h)
            del gg,G,KK,HH,MM,EE,SS,DD,JJ,vv
    assert Hcols.shape[-1]==Mcols.shape[-1]==B.shape[-1]==63
    report={'scope':'t120 corrected checkpoint bounded independent nonlinear ADM candidate; native residual plus independent delta is proxy, not native constraint evaluation; fine-patch conservation only','iteration':163840,'linear_quadratic_solutions':solutions,'candidates':results,'best':best,'physical_stability_certified':False}
    pathlib.Path('evidence/t120_regional_projection.json').write_text(json.dumps(report,indent=2,allow_nan=False))
    print('T120_PROJECTION_RESULT',json.dumps({'best':best,'candidate_count':len(results),'predicted_margins':[q['margin'] for q in solutions]},allow_nan=False),flush=True)
if __name__=='__main__':main()
