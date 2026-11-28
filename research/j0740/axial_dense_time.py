"""Temporal matter axial-current balance on archived fourth-stage fields.
Finite-radius, sparse-time diagnostic, not total ADM angular momentum.
"""
import json,pathlib,re
import numpy as np,h5py
from full_turn_amr_conservation import grid,effective_weights,volume,intersection
from adm_surface_audit import flux
from math import factorial
# Centered stencils; only x/y are used, with >=4 cells trimmed.
def d(a,j,h,order):
    k=order//2
    assert order in (4,6,8,10,12)
    coeff=[(-1)**(j+1)*factorial(k)**2/(j*factorial(k-j)*factorial(k+j)) for j in range(1,k+1)]
    ax=2-j
    return sum(c*(np.roll(a,-k,ax)-np.roll(a,k,ax)) for k,c in enumerate(coeff,1))/h[j]

def stencil_controls():
    x=np.linspace(-1,1,65); h=[x[1]-x[0]]*3
    X=x[None,None,:]; Y=x[None,:,None]
    for order in (8,10,12):
        k=order//2
        for j,a in ((0,X),(1,Y)):
            for degree in range(1,order+1):
                out=d(a**degree,j,h,order)
                sl=[slice(None)]*3;sl[2-j]=slice(k,-k);sl=tuple(sl)
                assert np.max(np.abs(out[sl]-(degree*a**(degree-1))[sl]))<2e-12
    # FD4 is not exact on a degree-6 polynomial; negative control.
    assert np.max(abs((d(X**6,0,h,4)-6*X**5)[...,4:-4]))>1e-6
    print('AXIAL_HIGH_ORDER_POLYNOMIAL_CONTROLS_PASS',flush=True)


def axial(g,alpha,beta,rho,eps,p,v,c,h,order):
    # sqrt(-g) T^mu_nu phi^nu current, phi=(-y,x,0).
    # Source = sqrt(gamma) [-E L_phi alpha + S_i L_phi beta^i
    #                         + alpha S^ij L_phi gamma_ij/2].
    sg=np.sqrt(np.linalg.det(g));assert np.all(sg>0) and np.all(alpha>0)
    gi=np.linalg.inv(g);vc=np.einsum('...ij,...j->...i',g,v)
    v2=np.einsum('...i,...i->...',v,vc);assert np.all(v2>=-1e-13) and np.all(v2<1)
    q=(rho*(1+eps)+p)/(1-v2)
    E=q-p;S=q[...,None]*vc
    x=c[0][None,None,:];y=c[1][None,:,None]
    J=sg*(-y*S[...,0]+x*S[...,1])
    def phiD(a):return -y*d(a,0,h,order)+x*d(a,1,h,order)
    B=np.array([[0.,-1.,0.],[1.,0.,0.],[0.,0.,0.]])
    lapse=-E*phiD(alpha)
    shift=np.zeros_like(lapse)
    spatial=np.zeros_like(lapse)
    for i in range(3):
        shift+=S[...,i]*(phiD(beta[...,i])-sum(B[i,j]*beta[...,j] for j in range(3)))
    stress=q[...,None,None]*v[..., :,None]*v[...,None,:]+p[...,None,None]*gi
    for i in range(3):
        for j in range(i,3):
            L=phiD(g[...,i,j])+sum(g[...,k,j]*B[k,i]+g[...,i,k]*B[k,j] for k in range(3))
            spatial+=.5*alpha*stress[...,i,j]*L*(1 if i==j else 2)
    F=J[...,None]*(alpha[...,None]*v-beta)
    F[...,0]-=sg*alpha*p*y
    F[...,1]+=sg*alpha*p*x
    return J,sg*(lapse+shift+spatial),F,{'lapse':sg*lapse,'shift':sg*shift,'spatial':sg*spatial}

def controls():
    c=[np.arange(-3,3.01,.25),np.arange(-3,3.01,.25),np.arange(-.75,3.01,.25)]
    h=[.25]*3;z,y,x=np.meshgrid(c[2],c[1],c[0],indexing='ij')
    g=np.broadcast_to(np.eye(3),x.shape+(3,3)).copy();v=np.zeros(x.shape+(3,))
    beta=v.copy();rho=np.ones_like(x);eps=np.zeros_like(x);p=np.full_like(x,.1)
    for order in (8,10,12):
        J,T,F,terms=axial(g,np.ones_like(x),beta,rho,eps,p,v,c,h,order)
        assert np.max(abs(J))==0 and np.max(abs(T))==0
        assert all(np.max(abs(a))==0 for a in terms.values())
        assert abs(flux(F,c,h,2,'simpson')[0])<1e-12
        J,T,F,terms=axial(g,1+.01*x,beta,rho,eps,p,v,c,h,order)
        k=order//2
        assert np.max(abs((T-.01*y)[:,k:-k,k:-k]))<1e-12
        assert np.max(abs((terms['lapse']-.01*y)[:,k:-k,k:-k]))<1e-12
        assert np.max(abs(terms['shift']))==0 and np.max(abs(terms['spatial']))==0
        beta[...,0]=-.02*y;beta[...,1]=.02*x
        vv=v.copy();vv[...,0]=.03
        J,T,F,terms=axial(g,np.ones_like(x),beta,rho,eps,p,vv,c,h,order)
        if order>4:
            assert np.max(abs(T[:,2:-2,2:-2]))>1e-12, 'negative control must expose wrapped boundary'
        assert np.max(abs(T[:,k:-k,k:-k]))<1e-12
        beta.fill(0.)
    print('AXIAL_CURRENT_ANALYTIC_CONTROLS_PASS',flush=True)

def main():
    stencil_controls()
    controls()
    required={'gxx','gxy','gxz','gyy','gyz','gzz','rho','eps','press','vel[0]','vel[1]','vel[2]','dens','alp','betax','betay','betaz'}
    files={p.name.removesuffix('.xyz.h5'):p for p in pathlib.Path('source').rglob('*.xyz.h5')}
    assert set(files)==required
    meta={}
    for f,p in files.items():
        with h5py.File(p,'r') as h:
            def visit(n,o):
                if not isinstance(o,h5py.Dataset) or o.ndim!=3:return
                m=re.search(r'\bit=(\d+)\s+(.*)',n)
                if not m or not re.search(r'\btl=0\b',m[2]):return
                l=re.search(r'\brl=(\d+)\b',m[2])
                if not l:return
                key=(f,int(m[1]),int(l[1]));assert key not in meta
                meta[key]=(n,o.shape,np.array(o.attrs['origin'],float),np.array(o.attrs['delta'],float),m[2])
            h.visititems(visit)
    times=list(range(311296,344065,4096))
    actual=sorted(t for f,t,l in meta if f=='rho' and l==2)
    assert set(times)<=set(actual),(times,actual)
    regular=list(range(311296,344065,16384))
    assert len(times)==9
    radii=(96,144,192);geo={}
    for l in range(3):
        _,shape,o,h,_=meta['rho',times[0],l]
        assert np.allclose(h,3/2**l)
        for trim in (6,7):geo[l,trim]=grid(shape,o,h,trim)
    boxes={L:[(-float(L),float(L)),(-float(L),float(L)),(0.,float(L))] for L in radii}
    for L,box in boxes.items():
        for trim in (6,7):
            assert intersection(geo[0,trim][2],box)==box
            assert all(geo[1,trim][2][i][0]>box[i][0] and geo[1,trim][2][i][1]<box[i][1] for i in (0,1))
            assert geo[1,trim][2][2][1]<L
    rows=[]
    for it in times:
        totals={f'{L}_{order}_{trim}':dict(J=0.,source=0.,volume=0.,lapse=0.,shift=0.,spatial=0.) for L in radii for order in (8,10,12) for trim in (6,7)}
        for l in range(3):
            _,shape,o,h,patch=meta['rho',it,l]
            _,s0,o0,h0,_=meta['rho',times[0],l]
            assert shape==s0 and np.array_equal(o,o0) and np.array_equal(h,h0)
            data={}
            for f in required-{'dens'}:
                n,ss,oo,hh,pp=meta[f,it,l]
                assert ss==shape and np.array_equal(o,oo) and np.array_equal(h,hh) and pp==patch
                with h5py.File(files[f],'r') as a:data[f]=a[n][...]
                assert np.isfinite(data[f]).all()
            g=np.empty(shape+(3,3))
            for i,j in ((0,0),(0,1),(0,2),(1,1),(1,2),(2,2)):
                g[...,i,j]=g[...,j,i]=data.pop('g'+'xyz'[i]+'xyz'[j])
            v=np.stack([data.pop('vel[%d]'%i) for i in range(3)],axis=-1)
            beta=np.stack([data.pop('beta'+k) for k in 'xyz'],axis=-1)
            c=[o[i]+h[i]*np.arange(shape[2-i]) for i in range(3)]
            for order in (8,10,12):
                J,T,F,terms=axial(g,data['alp'],beta,data['rho'],data['eps'],data['press'],v,c,h,order)
                for L,box in boxes.items():
                    for trim in (6,7):
                        sl,coords,b=geo[l,trim]
                        w=effective_weights(coords,h,intersection(box,b),geo[l+1,trim][2] if l<2 else None)
                        q=totals[f'{L}_{order}_{trim}']
                        q['J']+=float(np.sum(w*J[sl]));q['source']+=float(np.sum(w*T[sl]));q['volume']+=float(w.sum())
                        for name,term in terms.items():q[name]+=float(np.sum(w*term[sl]))
                        if l==0:
                            q['flux']=flux(F,c,h,L,'simpson')[0];q['flux_trap']=flux(F,c,h,L,'trap')[0]
                del J,T,F,terms
            del g,v,beta,data
        for key,q in totals.items():
            L=int(key.split('_')[0]);assert abs(q['volume']/volume(boxes[L])-1)<1e-12
            q['net_rate']=q['source']-q['flux']
            assert np.isclose(q['source'],sum(q[k] for k in ('lapse','shift','spatial')),rtol=1e-10,atol=1e-12)
        row={'iteration':it,'time':it*.75/512,'cases':totals};rows.append(row)
        print('AXIAL_CURRENT_SNAPSHOT',json.dumps(row,allow_nan=False),flush=True)
    summary={}
    t=np.array([r['time'] for r in rows])
    for key in rows[0]['cases']:
        q=[r['cases'][key] for r in rows];j=np.array([x['J'] for x in q]);src=np.array([x['source'] for x in q]);f=np.array([x['flux'] for x in q])
        integ=lambda x,tt:float(np.sum((x[1:]+x[:-1])*.5*np.diff(tt)))
        ds=integ(src,t);df=integ(f,t);pred=ds-df;observed=float(j[-1]-j[0])
        ids=[i for i,r in enumerate(rows) if r['iteration'] in regular]
        comp={name:np.array([x[name] for x in q]) for name in ('lapse','shift','spatial')}
        intervals=[]
        for i in range(len(t)-1):
            dt=t[i+1]-t[i];delta=float(j[i+1]-j[i]);rate=float((src[i]+src[i+1]-f[i]-f[i+1])*.5*dt)
            intervals.append({'start':float(t[i]),'end':float(t[i+1]),'observed':delta,'predicted':rate,'residual':delta-rate,**{name:float((v[i]+v[i+1])*.5*dt) for name,v in comp.items()}})
        assert np.isclose(sum(a['residual'] for a in intervals),observed-pred,rtol=1e-10,atol=1e-12)
        summary[key]={'observed_delta_J':observed,'source_integral':ds,'outward_flux_integral':df,'predicted_delta_J':pred,'unclosed_delta':observed-pred,'initial_J':float(j[0]),'intervals':intervals,'integrated_terms':{name:integ(v,t) for name,v in comp.items()},'regular_only_residual':float(j[ids[-1]]-j[ids[0]])-integ((src-f)[ids],t[ids]),'subsample_rate_integral_difference':integ((src-f)[ids],t[ids])-pred,'absolute_flux_quadrature_difference_max':max(abs(x['flux']-x['flux_trap']) for x in q)}
    # Compare the exact old sampled J at 456,480,504 before drawing conclusions.
    anchors=np.array([0.6749626773708626,0.6749626773708626-0.000036756707702534364,0.6749626773708626-0.000036756707702534364-0.000031359209712866765])
    got=np.array([r['cases']['192_12_6']['J'] for r in rows if r['iteration'] in regular])
    mismatch=float(np.max(abs(got-anchors)/abs(anchors)))
    result={'anchor_relative_mismatch':mismatch,'exploratory_anchor_gate':mismatch<=1e-8,'scope':'finite-radius matter axial current; FD8/FD10/FD12, AMR composite quadrature, separate lapse/shift/spatial terms, all available snapshots and interval budgets; residual is not uniquely attributable to numerical error or a physical cause','snapshots':rows,'summary':summary,'physical_stability_certified':False}
    pathlib.Path('evidence/dense_time_budget.json').write_text(json.dumps(result,indent=2,allow_nan=False))
    print('DENSE_TIME_ANCHORS',mismatch,flush=True)
    print('AXIAL_CURRENT_BALANCE',json.dumps(summary,allow_nan=False),flush=True)
    assert mismatch<=1e-8,'sampled matter J does not match archived trajectory'
if __name__=='__main__':
    import sys
    if sys.argv[1:]==['--preflight']:
        stencil_controls()
        controls()
    else:
        assert not sys.argv[1:]
        main()
