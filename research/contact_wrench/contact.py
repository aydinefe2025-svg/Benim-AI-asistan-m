"""Rigid planar contact equilibrium bounds; not compliant joint or production certification."""
import numpy as np
from scipy.optimize import linprog

def bounds(points,force,moment,mu,min_pad=0.,facets=32):
    """Return lower (outer cone) and sufficient equilibrium (inner cone) clamp bounds.
    Force is external XYZ in N; moment about pad-plane origin in Nm.
    Additional normal clamp acts downward through origin. No bolt shear is modeled.
    Minimum per-pad compression is an explicit assumed margin, not a measured value.
    """
    p=np.asarray(points,float); f=np.asarray(force,float); m=np.asarray(moment,float)
    if p.ndim!=2 or p.shape[1]!=2 or len(p)<3 or f.shape!=(3,) or m.shape!=(3,) or not all(np.isfinite(x).all() for x in (p,f,m)) or not np.isfinite([mu,min_pad]).all() or mu<=0 or min_pad<0 or not isinstance(facets,int) or facets<8 or facets%4: raise ValueError('invalid inputs')
    if np.linalg.matrix_rank(p-p.mean(axis=0))<2: raise ValueError('collinear supports')
    n=len(p); eq=np.zeros((6,3*n+1)); obj=np.zeros(3*n+1); obj[-1]=1; eq[2,-1]=-1
    for i,(x,y) in enumerate(p):
        eq[:3,3*i:3*i+3]=np.eye(3)
        eq[3:,3*i:3*i+3]=[[0,0,y],[0,0,-x],[-y,x,0]]
    rhs=-np.r_[f,m]
    # Normals of polygon: outer cone tangent to circle, inner cone inscribed.
    # Rotation by half a sector ensures axis directions are vertices of inner cone.
    theta=(np.arange(facets)+.5)*2*np.pi/facets
    def solve(scale):
        a=np.zeros((n*facets,3*n+1))
        for i in range(n): a[i*facets:(i+1)*facets,3*i:3*i+3]=np.c_[np.cos(theta),np.sin(theta),np.full(facets,-mu*scale)]
        r=linprog(obj,A_ub=a,b_ub=np.zeros(len(a)),A_eq=eq,b_eq=rhs,bounds=[(None,None),(None,None),(min_pad,None)]*n+[(0,None)],method='highs')
        if not r.success: raise ValueError('equilibrium infeasible: '+r.message)
        return r.x, float(max(np.linalg.norm(eq@r.x-rhs,np.inf),max(0,np.max(a@r.x))))
    lo,_=solve(1.); hi,res=solve(np.cos(np.pi/facets))
    # Outer rotated polygon has vertices along axes and slightly underestimates pure lateral.
    return {'outer_N':float(lo[-1]),'inner_N':float(hi[-1]),'inner_residual':res,'normal_reactions_N':hi[2:-1:3].tolist(),'tangential_reactions_N':hi[:-1].reshape(-1,3)[:,:2].tolist(),'physical_acceptance':'NOT_CERTIFIED'}
