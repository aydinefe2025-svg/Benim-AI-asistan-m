"""Time-trajectory minimax using measured signed native responses and exact field bounds.
Model extrapolation is experimental; native acceptance is mandatory.
"""
import json,pathlib,sys
import numpy as np
from scipy.optimize import minimize
def fit(z,L,Q,field,limit=4.,penalty=.002):
    z,L,Q,field=map(lambda a:np.asarray(a,dtype=float),(z,L,Q,field))
    n=L.shape[1]
    assert z.shape==(L.shape[0],) and Q.shape==L.shape and field.shape[1]==n
    assert all(np.isfinite(a).all() for a in (z,L,Q,field))
    W=abs(Q)+penalty
    x=np.r_[np.zeros(n),z.max()+1.]
    chosen=set()
    margin=1-1e-8
    def fun(v):return v[-1]
    def jac(v):return np.r_[np.zeros(n),1.]
    def response(v):return v[-1]-z-L@v[:n]-W@(v[:n]**2)
    def response_jac(v):return np.c_[-L-2*W*v[:n],np.ones(len(z))]
    for step in range(100):
        constraints=[{'type':'ineq','fun':response,'jac':response_jac}]
        if chosen:
            F=field[sorted(chosen)]
            constraints.append({'type':'ineq','fun':lambda v:np.r_[margin-F@v[:n],margin+F@v[:n]],
                                'jac':lambda v:np.vstack([np.c_[-F,np.zeros(len(F))],np.c_[F,np.zeros(len(F))]])})
        opt=minimize(fun,x,jac=jac,method='SLSQP',bounds=[(-limit,limit)]*n+[(None,None)],
                     constraints=constraints,options={'maxiter':500,'ftol':1e-11})
        assert opt.success and np.isfinite(opt.x).all(),opt.message
        x=opt.x
        pred=z+L@x[:n]+W@(x[:n]**2)
        assert pred.max()<=x[-1]+1e-8
        a=abs(field@x[:n])
        if a.max()<=margin+1e-10:
            return x[:n],{'robust_model_worst_ppm':float(pred.max()),'signed_model_worst_ppm':float((z+L@x[:n]+Q@(x[:n]**2)).max()),
                         'field_bound_ratio':float(a.max()),'active_grid_cuts':len(chosen),'cut_iterations':step+1,
                         'trust_limit':limit,'model_penalty_ppm':penalty,'optimizer_success':True}
        bad=np.flatnonzero(a>margin+1e-10)
        top=bad[np.argsort(a[bad])[-64:]]
        old=len(chosen);chosen.update(map(int,top))
        assert len(chosen)>old,'cut solver stalled'
    raise RuntimeError('cut iteration limit')
def choose(directions):
    d=np.asarray(directions,float)
    p=pathlib.Path('evidence/response_fit.json')
    r=json.loads(p.read_text())
    z=np.array(r['zero_excess_ppm']);L=np.array(r['linear_response']);Q=np.array(r['quadratic_response']);B=np.array(r['basis'])
    assert z.shape==(76,) and L.shape==Q.shape==(76,10) and B.shape==(10,10) and d.shape[0]==10
    assert np.count_nonzero(z<=0)==38
    assert np.allclose(np.max(abs(d),axis=tuple(range(1,d.ndim))),2e-9,rtol=1e-10,atol=1e-20)
    F=np.einsum('ia,a...jk->i...jk',B,d)
    # The six symmetric components at EVERY fine-grid point, no l1 proxy.
    field=np.stack([F[...,i,j] for i,j in ((0,0),(0,1),(0,2),(1,1),(1,2),(2,2))],axis=-1)
    field=np.moveaxis(field,0,-1).reshape(-1,10)/4e-8
    x,report=fit(z,L,Q,field)
    c=x@B
    delta=np.einsum('a,a...ij->...ij',c,d)
    report.update({'basis_coordinates':x.tolist(),'physical_coefficients':c.tolist(),'max_abs_physical_K_delta':float(np.max(abs(delta))),
                   'predicted_passing_count':int(np.count_nonzero(z+L@x+abs(Q)@(x*x)+.002*np.sum(x*x)<=0)),
                   'model_extrapolation':True,'physical_stability_certified':False})
    pathlib.Path('evidence/trajectory_fit.json').write_text(json.dumps(report,indent=2,allow_nan=False))
    print('TRAJECTORY_MINIMAX',json.dumps(report,allow_nan=False),flush=True)
    # A model margin is NOT native success. Reject a non-feasible predicted candidate.
    assert report['robust_model_worst_ppm']<=-0.01 and report['predicted_passing_count']==76,report
    assert report['max_abs_physical_K_delta']<=4e-8
    return c
def tests():
    z=np.array([.4,.2]);L=np.array([[-1.,0.],[0.,-1.]])
    Q=np.zeros_like(L);field=np.array([[2.,0.],[0.,2.],[1.,1.]])
    x,r=fit(z,L,Q,field,limit=4.)
    assert r['optimizer_success'] and r['field_bound_ratio']<=1
    assert r['active_grid_cuts']>0 and r['robust_model_worst_ppm']<-.09
    assert abs(x[0]-.5)<1e-6
    # Infeasible field bound leaves a positive predicted worst; don't fake success.
    _,r=fit(np.array([2.,2.]),L,Q,field)
    assert r['robust_model_worst_ppm']>1.49
    print('TRAJECTORY_BOUND_CONTROLS_PASS',flush=True)
if __name__=='__main__':tests()
