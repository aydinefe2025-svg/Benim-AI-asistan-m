"""Compare actual first RK step to perturbation NewRad on chi at the exact untouched outer mask."""
import sys, pathlib, json
from audit_adm_hamilton import norm,ricci,np,h5py,picks
P=pathlib.Path(sys.argv[1]); n=65;dt=.09375;h=.75
def mat(f):return f[...,picks].reshape((n,)*3+(3,3))
with h5py.File(P/'native_singlebox'/'native.it00000000.h5','r') as f:
 m=f['data/0/meshes/admbasex_metric_patch00_lev00']
 g0=mat(np.stack([m['admbasex_g'+k][:] for k in ('xx','xy','xz','yy','yz','zz')],-1))
v=np.fromfile(P/'ledger'/'3_point_basis.bin','<f8',count=n**3*16).reshape((n,)*3+(16,))
g1=mat(v[...,4:10]);c0=np.linalg.det(g0)**(-1/3);c1=np.linalg.det(g1)**(-1/3);actual=(c1-c0)/dt
I=np.moveaxis(np.indices(c0.shape),0,-1)
normal=np.where(I<3,-1,np.where(I>=n-3,1,0))
B=(normal!=0).any(-1)
J=I[B];N=normal[B]; L=J-3*N
def points(i): return tuple(i.T)
def v(i):return (c0-1)[points(i)]
U=np.eye(3,dtype=int)
def deriv(j,ni,a):
 left=j.copy();right=j.copy()
 sel=ni==0
 left[sel]-=U[a];right[sel]+=U[a]
 q=(v(right)-v(left))/(2*h)
 for sig in (-1,1):
  mask=ni==sig; x=j[mask]
  q[mask]=sig*(3*v(x)-4*v(x-sig*U[a])+v(x-2*sig*U[a]))/(2*h)
 return q
def r(u):return np.linalg.norm((u-32)*h,axis=-1)
def rad(V,n,inf):
 x=(V-32)*h;R=r(V);q=np.stack([deriv(V,n[:,a],a) for a in range(3)],axis=-1)
 return -(np.einsum('...i,...i->...',x,q)+v(V)-inf)/R
weight=r(L)/r(J)
ref=rad(J,N,0)-weight*rad(L,0*N,0)
ref1=rad(J,N,1)-weight*rad(L,0*N,1)
pred=ref+weight*actual[points(L)]
c=c1.copy();c[B]-=dt*ref; gr=g1*c1[...,None,None]/c[...,None,None]
back=c1.copy();back[B]+=dt*ref; gb=g1*c1[...,None,None]/back[...,None,None]
origR=ricci(g0)[0]; old=ricci(g1)[0]-origR; new=ricci(gr)[0]-origR; bad=ricci(gb)[0]-origR
x=np.linspace(-24,24,65)[3:-3];zz,yy,xx=np.meshgrid(x,x,x,indexing='ij')
slab=(24-np.maximum.reduce([abs(xx),abs(yy),abs(zz)]))<=3*h
y=actual[B]
out=dict(scope=__doc__,boundary_points=len(y),raw_Chi_RHS_norm=norm(y),replay_error=norm(pred-y),fixed_inf_value_control=norm(ref-ref1),
         corrected_Chi_RHS=norm(y-ref),outer_accepted_slab={"actual_ricci_change":norm(old[slab]),"subtract_background":norm(new[slab]),"reverse_sign":norm(bad[slab])},
         all_accepted_cells={"actual_ricci_change":norm(old),"subtract_background":norm(new),"reverse_sign":norm(bad)})
print(json.dumps(out,indent=2,allow_nan=False))
