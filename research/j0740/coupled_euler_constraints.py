"""Coupled discrete constraint/rigid Euler initial-data candidate.
Fixed conformal metric and lapse are free data; not a full stationary Einstein solution.
No evolution unless physical source, moments and constraint gates pass.
"""
import sys,json,zipfile,hashlib,pathlib,re
import numpy as np
from scipy.integrate import cumulative_trapezoid
from scipy.optimize import root
from scipy.sparse.linalg import LinearOperator,gmres
from scipy.fft import dstn,idstn
from conformal_hamilton_predictor import solve,inner,norm,gradient
from hamilton_source_replay import reconstruct,d,dd,tr,sym
from z4c_term_replay import terms
from spatial_audit import load
DX=.75
NV=65**3
N=NV+64**3
def sha(path):
    with open(path,'rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def dot(a,b):return np.einsum('...i,...i->...',a,b)
def mv(g,v):return np.einsum('...ij,...j->...i',g,v)
def coordinates(n):
    q=np.moveaxis(np.indices((n,)*3,dtype=float),0,-1)
    q=(q-(n-1)/2)*DX
    phi=np.stack([-q[...,1],q[...,0],np.zeros_like(q[...,0])],axis=-1)
    return q,phi
def unpack(raw,n,start,count):
    return raw[:,start:start+count].reshape((23,n,n,n)).transpose(3,2,1,0).copy()
def pack(a):return a.transpose(3,2,1,0).reshape(23,-1)
def components(g):return np.stack([g[...,i,j] for i,j in [(0,0),(0,1),(0,2),(1,1),(1,2),(2,2)]],axis=-1)
def v2c(a):
    return sum(a[i:i+64,j:j+64,k:k+64] for i in (0,1) for j in (0,1) for k in (0,1))/8
def c2v(a):
    for k in range(3):
        p=np.pad(a,[(2,2) if i==k else (0,0) for i in range(a.ndim)],mode='edge')
        a=sum(w*np.take(p,np.arange(65)+j,axis=k) for j,w in enumerate((-1/16,9/16,9/16,-1/16)))
    return a
class ColdEOS:
    def __init__(self,path):
        assert sha(path)=='8eae30bda179579b8ca2f1a2a97ba034d1583de1485193d40f2eb83ca7503d91'
        rows=[]
        for line in pathlib.Path(path).read_text().splitlines():
            try:
                row=[float(v) for v in line.split()]
                if len(row)==3:rows.append(row)
            except ValueError:pass
        a=np.array(rows);assert a.shape==(262145,3),a.shape
        self.x=np.linspace(np.log10(1e-14),np.log10(.002721),len(a))
        self.r=10**self.x;self.e=a[:,0];self.g=a[:,1];p=self.r**self.g
        assert np.all(np.isfinite(a)) and np.all(self.e>=0) and np.all(p>0)
        assert np.all(np.diff(p)>0),'pressure not strictly increasing'
        self.H=np.r_[0.,cumulative_trapezoid(p/(self.r*(1+self.e)+p),np.log(p))]
        assert np.all(np.diff(self.H)>0)
        self.floor=1e-12;self.Hfloor=float(np.interp(np.log10(self.floor),self.x,self.H))
    def state(self,rho):
        x=np.log10(rho);assert np.all(x>=self.x[0]) and np.all(x<=self.x[-1])
        return np.interp(x,self.x,self.e),rho**np.interp(x,self.x,self.g)
    def from_H(self,H):
        assert np.max(H)<self.H[-1],('enthalpy exceeds EOS',float(np.max(H)))
        return 10**np.interp(np.maximum(H,self.Hfloor),self.H,self.x)
def moments(a,g,phi):
    v=a[...,19:22];vl=mv(g,v);w=1/np.sqrt(1-dot(v,vl))
    rho,e,p=[a[...,k] for k in (16,17,18)]
    dv=np.sqrt(np.linalg.det(g))*DX**3
    return np.array([np.sum(dv*rho*w),np.sum(dv*(rho*(1+e)+p)*w*w*dot(phi,vl))])
def euler_state(a,g,eos,q,phi,pars):
    C,om=pars;alpha=a[...,12];beta=a[...,13:16]
    v=(om*phi+beta)/alpha[...,None]
    # Do not extend the rigid rotation law beyond the connected stellar region.
    region=dot(q,q)<15.**2
    v=np.where(region[...,None],v,0.)
    vs=dot(v,mv(g,v));assert np.max(vs)<1 and np.min(vs)>-1e-14
    W=1/np.sqrt(1-vs)
    H=C-np.log(alpha)+np.log(W)
    assert not np.any(H[~region]>eos.Hfloor),'stellar support touches cut'
    rho=eos.from_H(np.where(region,H,eos.Hfloor))
    active=(rho>eos.floor*(1+1e-9))&region
    out=a.copy();out[...,16]=rho
    out[...,17],out[...,18]=eos.state(rho)
    out[...,19:22]=np.where(active[...,None],v,0.)
    out[...,22]=np.where(active,W,1.)
    err=np.interp(np.log10(rho[active]),eos.x,eos.H)+np.log(alpha[active])-np.log(W[active])-C
    return out,float(np.max(np.abs(err)))
def fluid(a,g,eos,q,phi,target,pars):
    def f(x):
        b,_=euler_state(a,g,eos,q,phi,x)
        return moments(b,g,phi)/target-1
    sol=root(f,pars,tol=1e-10)
    drift=f(sol.x)
    assert np.max(np.abs(drift))<1e-7,(sol.message,drift)
    b,err=euler_state(a,g,eos,q,phi,sol.x)
    assert err<1e-8,err
    return b,sol.x,drift,err
def matter(a,gc,gv,recon):
    rho,e,p=[c2v(a[...,i]) for i in (16,17,18)]
    v=a[...,19:22]
    if recon=='z_vec':
        z=c2v(v/np.sqrt(1-dot(v,mv(gc,v)))[...,None])
        W=np.sqrt(1+dot(z,mv(gv,z)));v=z/W[...,None]
    else:
        v=c2v(v);W=1/np.sqrt(1-dot(v,mv(gv,v)))
    hW2=(rho*(1+e)+p)*W**2
    return hW2-p,hW2[...,None]*mv(gv,v)

def eos_derivatives(eos,rho):
    x=np.log10(rho)
    i=np.clip(np.searchsorted(eos.x,x,side='right')-1,0,len(eos.x)-2)
    dx=eos.x[i+1]-eos.x[i]
    dH=eos.H[i+1]-eos.H[i]
    dx_dH=dx/dH
    eps,p=eos.state(rho)
    gamma=np.interp(x,eos.x,eos.g)
    deps=(eos.e[i+1]-eos.e[i])/dx
    dg=(eos.g[i+1]-eos.g[i])/dx
    dr=rho*np.log(10)*dx_dH
    de=deps*dx_dH
    dp=p*np.log(10)*(gamma+x*dg)*dx_dH
    return dr,de,dp

class ReducedMatterJacobian:
    """Exact piecewise-linear EOS response including the two global moment constraints."""
    def __init__(self,a,gc,gv,c,eos,phi,recon):
        self.a=a;self.gc=gc;self.gv=gv;self.c=c;self.phi=phi;self.recon=recon
        self.rho,self.eps,self.p=[a[...,i] for i in (16,17,18)]
        self.v=a[...,19:22];self.vl=mv(gc,self.v);self.vs=dot(self.v,self.vl)
        self.W=1/np.sqrt(1-self.vs)
        self.active=self.rho>eos.floor*(1+1e-9)
        self.dv_om=np.where(self.active[...,None],phi/a[...,12,None],0.)
        self.dr,self.de,self.dp=[np.where(self.active,x,0.) for x in eos_derivatives(eos,self.rho)]
        self.dvvol=np.sqrt(np.linalg.det(gc))*DX**3
        self.hden=self.rho*(1+self.eps)+self.p
        self.jphi=dot(phi,self.vl)
        self.rv,self.ev,self.pv=[c2v(x) for x in (self.rho,self.eps,self.p)]
        self.hv=self.rv*(1+self.ev)+self.pv
        if recon=='z_vec':
            self.zv=c2v(self.W[...,None]*self.v)
            self.zvl=mv(gv,self.zv);self.zvs=dot(self.zv,self.zvl)
            self.Wv2=1+self.zvs
        else:
            self.vv=c2v(self.v);self.vvl=mv(gv,self.vv)
            self.vvs=dot(self.vv,self.vvl);self.Wv2=1/(1-self.vvs)
        zero=np.zeros_like(self.rho)
        self.global_jac=np.column_stack([self.response(zero,1.,0.)[0],self.response(zero,0.,1.)[0]])
        assert np.linalg.cond(self.global_jac)<1e8
    def response(self,b,dC,dOm):
        dv=self.dv_om*dOm
        dlogW=.5*self.W**2*(-self.vs*b+2*dot(self.vl,dv))
        dh=dC+dlogW
        dr,de,dp=self.dr*dh,self.de*dh,self.dp*dh
        dhden=dr*(1+self.eps)+self.rho*de+dp
        djphi=dot(self.phi,mv(self.gc,dv))-self.jphi*b
        dm=np.sum(self.dvvol*self.W*(dr+self.rho*(dlogW-1.5*b)))
        dj=np.sum(self.dvvol*self.W**2*(dhden*self.jphi+self.hden*(djphi+self.jphi*(2*dlogW-1.5*b))))
        return np.array([dm,dj]),(dr,de,dp,dv,dlogW)
    def energy(self,dc):
        b=v2c(dc/self.c)
        global_rhs,_=self.response(b,0.,0.)
        dC,dOm=np.linalg.solve(self.global_jac,-global_rhs)
        _,(dr,de,dp,dv,dlogW)=self.response(b,dC,dOm)
        dr,de,dp=[c2v(x) for x in (dr,de,dp)]
        dhv=dr*(1+self.ev)+self.rv*de+dp
        if self.recon=='z_vec':
            dz=c2v(self.W[...,None]*(dv+self.v*dlogW[...,None]))
            dw2=2*dot(self.zvl,dz)-self.zvs*dc/self.c
        else:
            dvv=c2v(dv)
            dw2=self.Wv2**2*(2*dot(self.vvl,dvv)-self.vvs*dc/self.c)
        return dhv*self.Wv2+self.hv*dw2-dp

def reduced_step(geo,A,c,E,h,fluid_jac):
    u=geo.u;dc=gradient(c)
    def lap(a):
        v=-dot(geo.contract,gradient(a))
        for i in range(3):
            for j in range(i+1):v+=(1 if i==j else 2)*u[...,i,j]*dd(a,i,j)
        return v
    A2=tr(A,u@A@u)
    pot=2.5*dot(dc,mv(u,dc))/c**2+geo.rt-3*A2/c
    shape=inner(c).shape;size=inner(c).size
    def unpack(x):
        a=np.zeros_like(c);inner(a)[:]=x.reshape(shape);return a
    def matvec(x):
        a=unpack(x)
        geom=2*lap(a)-5*dot(dc,mv(u,gradient(a)))/c+pot*a
        return -inner(geom-16*np.pi*fluid_jac.energy(a)).ravel()
    lam=np.zeros(shape)
    for k,n in enumerate(shape):
        theta=np.pi*np.arange(1,n+1)/(n+1);sh=[1,1,1];sh[k]=n
        lam+=(8*np.sin(theta/2)**2/DX**2*np.median(inner(u[...,k,k]))).reshape(sh)
    P=LinearOperator((size,size),matvec=lambda x:idstn(dstn(x.reshape(shape),type=1,norm='ortho')/lam,type=1,norm='ortho').ravel(),dtype=float)
    L=LinearOperator((size,size),matvec=matvec,dtype=float);rhs=inner(h).ravel();hist=[]
    x,info=gmres(L,rhs,M=P,rtol=2e-5,atol=0,restart=50,maxiter=8,callback=hist.append,callback_type='pr_norm')
    rel=float(np.linalg.norm(L@x-rhs)/np.linalg.norm(rhs))
    print('REDUCED_COUPLED_NEWTON_LINEAR',info,len(hist),rel,flush=True)
    assert rel<1e-3,('reduced linear solve failed',rel)
    return unpack(x)

class Geometry:
    def __init__(self,g,chi,A,K,G,alpha,beta,Ttt,Tti,Tij,H,M):
        self.g=g;self.chi0=chi;self.A0=A;self.K=K
        self.u=np.linalg.inv(g)*np.linalg.det(g)[...,None,None]
        u=self.u;dg=np.stack([d(g,k) for k in range(3)],axis=-1)
        low=np.empty(chi.shape+(3,3,3))
        for a in range(3):
            for b in range(3):
                for c in range(3):low[...,a,b,c]=.5*(dg[...,a,b,c]+dg[...,a,c,b]-dg[...,b,c,a])
        self.conn=np.einsum('...ax,...xbc->...abc',u,low)
        self.contract=np.einsum('...ij,...aij->...a',u,self.conn)
        self.du=[-u@dg[...,k]@u for k in range(3)]
        ts=reconstruct(g,chi,A,K,G,alpha,beta,Ttt,Tti,Tij)
        self.rt=sum(ts[k] for k in ('R_metric_second','R_Gamt_geometric','R_Gamt_difference','R_connection'))/chi
        self.E0=-ts['minus_16pi_E']/(16*np.pi)
        self.S0=-(Tti-mv(Tij,beta))/alpha[...,None]
        self.H0=H;self.M0=M
        assert norm(sum(ts.values())-H)/norm(H)<1e-6
        assert norm(self.momentum(A,chi,self.S0)-M)/norm(M)<1e-6
    def hamilton(self,A,c,E):
        dc=gradient(c);lap=-dot(self.contract,dc)
        for i in range(3):
            for j in range(i+1):lap+=(1 if i==j else 2)*self.u[...,i,j]*dd(c,i,j)
        return 2*lap-2.5*dot(dc,mv(self.u,dc))/c+c*self.rt-tr(A,self.u@A@self.u)+2*self.K**2/3-16*np.pi*E
    def momentum(self,A,c,S):
        u=self.u;Au=u@A@u;div=np.zeros(c.shape+(3,))
        for k in range(3):
            div+=(self.du[k]@A@u+u@d(A,k)@u+u@A@self.du[k])[..., :,k]
        return div+np.einsum('...aij,...ij->...a',self.conn,Au)-2/3*mv(u,gradient(self.K))-1.5*mv(Au,gradient(c))/c[...,None]-8*np.pi*mv(u,S)
    def longitudinal(self,w):
        D=np.stack([d(w,k) for k in range(3)],axis=-1)+np.einsum('...aik,...i->...ak',self.conn,w)
        B=self.g@D;L=B+B.swapaxes(-1,-2)
        return L-self.g*(tr(self.u,L)/3)[...,None,None]
    def project(self,A,c,S):
        # Linear correction in the exact replayed discrete native operator.
        residual=self.momentum(A,c,S);size=inner(residual).size;shape=inner(residual).shape
        if norm(residual)<1e-9*norm(self.M0):return A
        def unpack(x):
            w=np.zeros_like(residual);inner(w)[:]=x.reshape(shape);return w
        z=np.zeros_like(S);zero=np.zeros_like(A)
        constant=self.momentum(zero,c,z)
        def matvec(x):return -inner(self.momentum(self.longitudinal(unpack(x)),c,z)-constant).ravel()
        lam=np.zeros(shape[:3])
        for k,n in enumerate(shape[:3]):
            theta=np.pi*np.arange(1,n+1)/(n+1);sh=[1,1,1];sh[k]=n
            lam+=(4*np.sin(theta/2)**2/DX**2).reshape(sh)
        def pre(x):return idstn(dstn(x.reshape(shape),type=1,norm='ortho',axes=(0,1,2))/lam[...,None],type=1,norm='ortho',axes=(0,1,2)).ravel()
        L=LinearOperator((size,size),matvec=matvec,dtype=float);P=LinearOperator((size,size),matvec=pre,dtype=float)
        rhs=inner(residual).ravel();hist=[]
        x,info=gmres(L,rhs,M=P,rtol=1e-4,atol=0,restart=35,maxiter=15,callback=hist.append,callback_type='pr_norm')
        after=A+self.longitudinal(unpack(x));ratio=norm(self.momentum(after,c,S))/norm(residual)
        print('MOMENTUM_PROJECTION',info,len(hist),ratio,flush=True)
        assert ratio<1e-3,('momentum solve rejected',ratio)
        return after
def selftest():
    # Fourth-order interpolation exactly recovers a cubic at interior vertices.
    x=(np.arange(64)-31.5)*DX
    a=np.broadcast_to(x[:,None,None]**3,(64,)*3);v=c2v(a)
    assert np.max(np.abs(v[4:-4,4:-4,4:-4]-((np.arange(65)-32)*DX)[4:-4,None,None]**3))<1e-10
    print('FOURTH_ORDER_CELL_VERTEX_CUBIC_PASS',flush=True)
    # Manufactured barotrope: EOS enthalpy first integral in flat nonrotating data.
    class Toy:
        floor=1e-12;Hfloor=1e-12
        x=np.linspace(-12.,0.,2001);H=10**x
        def from_H(self,h):return np.maximum(self.floor,h)
        def state(self,r):return .5*r,.5*r*r
    q,phi=coordinates(17);a=np.zeros((17,)*3+(23,));a[...,12]=np.exp(.01*dot(q,q))
    g=np.broadcast_to(np.eye(3),a.shape[:-1]+(3,3))
    # Domain cut is outside this manufactured star.
    b,err=euler_state(a,g,Toy(),q,phi,[.2,0.])
    assert err<1e-5 and np.max(b[...,16])>.19 and np.min(b[...,16])<1e-10
    print('EULER_FIRST_INTEGRAL_MANUFACTURED_PASS',err,flush=True)
def main(archive,rawfile,eosfile,out):
    selftest()
    assert sha(rawfile)=='0d74b8bfbe62b26a1fa2fe6fc5cdefb9698f00489e9ab2f09681159f3ba75587'
    raw=np.fromfile(rawfile,dtype='<f8').reshape(23,N)
    v0=unpack(raw,65,0,NV);a0=unpack(raw,64,NV,64**3)
    g0c=sym(a0[...,:6]);g0v=sym(v0[...,:6]);q,phi=coordinates(64);qv,phiv=coordinates(65)
    target=moments(a0,g0c,phi)
    eos=ColdEOS(eosfile)
    with zipfile.ZipFile(archive) as z:
        def v(name,n):return load(z,name,0,65,-24.,n)[0]
        g=sym(v('z4c-gamma_tilde',6))+np.eye(3);chi=1+v('z4c-chi',1)[...,0];A=sym(v('z4c-a_tilde',6));K=v('z4c-k_hat',1)[...,0]+2*v('z4c-theta',1)[...,0]
        G=v('z4c-gam_tilde',3);alpha=1+v('z4c-alphag',1)[...,0];beta=v('z4c-betag',3)
        H=v('z4c-hc',1)[...,0];M=v('z4c-mtc',3)
        Ttt=v('tmunubasex-ettt',1)[...,0];Tti=v('tmunubasex-etti',3);Tij=sym(v('tmunubasex-etij',6))
        pars=[n for n in z.namelist() if n.endswith('baseline.par')]
        assert len(pars)==1,pars
        match=re.findall(r'AsterX::recon_type\s*=\s*"([^"]+)"',z.read(pars[0]).decode())
        recon=match[-1] if match else 'v_vec';assert recon in ('v_vec','z_vec')
    geo=Geometry(g,chi,A,K,G,alpha,beta,Ttt,Tti,Tij,H,M)
    assert np.max(np.abs(inner(g0v-g/chi[...,None,None])))<1e-10
    assert np.max(np.abs(inner(v0[...,12]-alpha)))<1e-10
    baseE,baseS=matter(a0,g0c,g0v,recon)
    source_error=[norm(baseE-geo.E0)/norm(geo.E0),norm(baseS-geo.S0)/norm(geo.S0)]
    print('BASELINE_NATIVE_MATTER_REPLAY',source_error,recon,flush=True)
    # Source mismatch must not be hidden by adjusting the reference.
    assert max(source_error)<1e-3,('native input matter reconstruction mismatch',source_error)
    support=a0[...,16]>.5*a0[...,16].max();w=1/np.sqrt(1-dot(a0[...,19:22],mv(g0c,a0[...,19:22])))
    C=np.median(np.interp(np.log10(a0[...,16][support]),eos.x,eos.H)+np.log(a0[...,12][support])-np.log(w[support]))
    om=np.sum(dot(phi[support],(a0[...,12,None]*a0[...,19:22]-a0[...,13:16])[support]))/np.sum(dot(phi[support],phi[support]))
    par=np.array([C,om]);c=chi.copy()
    def evaluate(c,A,par):
        ratio=c/chi;cr=np.exp(v2c(np.log(ratio)));gc=g0c/cr[...,None,None]
        gv=g/c[...,None,None];a,par,drift,err=fluid(a0,gc,eos,q,phi,target,par)
        E,S=matter(a,gc,gv,recon)
        A=geo.project(A,c,S)
        h=geo.hamilton(A,c,E);m=geo.momentum(A,c,S)
        scores=[norm(h)/norm(H),norm(m)/norm(M)]
        return a,par,drift,err,E,A,scores,gc,gv,cr
    a,par,drift,err,E,A,scores,gc,gv,cr=evaluate(c,A,par)
    for i in range(24):
        print('COUPLED_ITERATION',i,scores,drift.tolist(),err,par.tolist(),flush=True)
        if max(scores)<.01:break
        nextc,_,_=solve(c,geo.u,geo.contract,geo.rt,tr(A,geo.u@A@geo.u),E,K)
        # The frozen-source Newton solve is a direction, not a coupled step.
        # Recompute EOS, Euler, both sources and the momentum projection at
        # every trial; never accept a step solely on the frozen-source residual.
        old=max(scores)
        for backtrack in range(8):
            fraction=2.**(-backtrack)
            trialc=c+fraction*(nextc-c)
            trialA=A*(trialc/c)[...,None,None]**1.5
            try:
                trial=evaluate(trialc,trialA,par)
            except (AssertionError,FloatingPointError,ValueError) as exc:
                print('COUPLED_TRIAL_REJECT',i,fraction,type(exc).__name__,flush=True)
                continue
            trialscore=max(trial[6])
            print('COUPLED_TRIAL',i,fraction,trial[6],flush=True)
            if trialscore < old*(1.-1e-4*fraction):
                c=trialc;a,par,drift,err,E,A,scores,gc,gv,cr=trial
                break
        else:
            raise RuntimeError('coupled line search failed: no decrease after recomputing matter and momentum')
    else:raise RuntimeError('coupled residual gate not reached')
    assert np.max(np.abs(chi/c-1))<.02 and np.max(np.abs(K))<1e-12
    assert max(abs(drift))<.002 and max(scores)<.01
    # Exact vertex conformal geometry and curvature; cell correction uses same ratio and averaged longitudinal part.
    vertex,_=euler_state(v0,gv,eos,qv,phiv,par)
    vertex[...,:6]=components(gv);vertex[...,6:12]=components((A+K[...,None,None]*g/3)/c[...,None,None])
    a[...,:6]=components(gc)
    delta=(A-geo.A0*(c/chi)[...,None,None]**1.5)/c[...,None,None]
    a[...,6:12]=a0[...,6:12]*np.sqrt(cr)[...,None]+components(v2c(delta))
    candidate=np.concatenate([pack(vertex),pack(a)],axis=1).astype('<f8')
    assert np.all(np.isfinite(candidate))
    candidate.tofile(out)
    print(json.dumps({'candidate_sha256':sha(out),'target_M0_J':target.tolist(),'candidate_M0_J':moments(a,gc,phi).tolist(),'relative_mass_J':drift.tolist(),'Euler_first_integral_error':err,'Hamilton_relative_residual':scores[0],'momentum_relative_residual':scores[1],'fixed_lapse_and_conformal_metric':True,'full_stationary_Einstein_equilibrium_certified':False,'physical_stability_certified':False}),flush=True)
if __name__=='__main__':
    if sys.argv[1]=='--selftest':selftest()
    else:main(*sys.argv[1:])    def trial(c,A,par):
        cr=np.exp(v2c(np.log(c/chi)));gc=g0c/cr[...,None,None];gv=g/c[...,None,None]
        a,par,drift,err=fluid(a0,gc,eos,q,phi,target,par)
        E,S=matter(a,gc,gv,recon)
        return cr,gc,gv,a,par,drift,err,E,S
    for i in range(24):
        cr,gc,gv,a,par,drift,err,E,S=trial(c,A,par)
        A=geo.project(A,c,S)
        h=geo.hamilton(A,c,E);m=geo.momentum(A,c,S)
        scores=[norm(h)/norm(H),norm(m)/norm(M)]
        print('COUPLED_ITERATION',i,scores,drift.tolist(),err,par.tolist(),flush=True)
        if max(scores)<.01:break
        jac=ReducedMatterJacobian(a,gc,gv,c,eos,phi,recon)
        if i==0:
            # Directional derivative checked against actual EOS/Euler constrained re-solve.
            perturb=np.zeros_like(c);x=np.indices(inner(c).shape)
            inner(perturb)[:]=np.prod(np.sin(np.pi*(x+1)/(inner(c).shape[0]+1)),axis=0)
            step=1e-6
            ep=trial(c+step*perturb,A,par)[7];em=trial(c-step*perturb,A,par)[7]
            fd=(ep-em)/(2*step);analytic=jac.energy(perturb)
            derivative_error=norm(fd-analytic)/norm(fd)
            print('CONSTRAINED_MATTER_JACOBIAN_CHECK',derivative_error,flush=True)
            assert derivative_error<.02
        delta=reduced_step(geo,A,c,E,h,jac)
        for k in range(12):
            nextc=c+delta*2.**(-k)
            if np.min(nextc)<=0 or np.max(np.abs(chi/nextc-1))>=.02:continue
            nextA=A*(nextc/c)[...,None,None]**1.5
            try:
                _,_,_,_,nextpar,_,_,nextE,nextS=trial(nextc,nextA,par)
            except (AssertionError,ValueError,FloatingPointError):continue
            # Evaluate actual constrained-source residual before expensive projection.
            pre=norm(geo.hamilton(nextA,nextc,nextE))/norm(H)
            if pre>=scores[0]:continue
            nextA=geo.project(nextA,nextc,nextS)
            post=norm(geo.hamilton(nextA,nextc,nextE))/norm(H)
            print('COUPLED_BACKTRACK',k,pre,post,flush=True)
            if post<scores[0]:
                c,A,par=nextc,nextA,nextpar;break
        else:raise RuntimeError('constrained Newton line search failed')
    else:raise RuntimeError('coupled residual gate not reached')
    assert np.max(np.abs(chi/c-1))<.02 and np.max(np.abs(K))<1e-12
    assert max(abs(drift))<.002 and max(scores)<.01
    # Exact vertex conformal geometry and curvature; cell correction uses same ratio and averaged longitudinal part.
    vertex,_=euler_state(v0,gv,eos,qv,phiv,par)
    vertex[...,:6]=components(gv);vertex[...,6:12]=components((A+K[...,None,None]*g/3)/c[...,None,None])
    a[...,:6]=components(gc)
    delta=(A-geo.A0*(c/chi)[...,None,None]**1.5)/c[...,None,None]
    a[...,6:12]=a0[...,6:12]*np.sqrt(cr)[...,None]+components(v2c(delta))
    candidate=np.concatenate([pack(vertex),pack(a)],axis=1).astype('<f8')
    assert np.all(np.isfinite(candidate))
    candidate.tofile(out)
    print(json.dumps({'candidate_sha256':sha(out),'target_M0_J':target.tolist(),'candidate_M0_J':moments(a,gc,phi).tolist(),'relative_mass_J':drift.tolist(),'Euler_first_integral_error':err,'Hamilton_relative_residual':scores[0],'momentum_relative_residual':scores[1],'fixed_lapse_and_conformal_metric':True,'full_stationary_Einstein_equilibrium_certified':False,'physical_stability_certified':False}),flush=True)
if __name__=='__main__':
    if sys.argv[1]=='--selftest':selftest()
    else:main(*sys.argv[1:])
