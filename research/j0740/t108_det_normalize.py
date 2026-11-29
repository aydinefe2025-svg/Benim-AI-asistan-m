"""Physical-field preserving, compact-support conformal normalization probe."""
import pathlib,json,re
import numpy as np,h5py
C=((0,0),(0,1),(0,2),(1,1),(1,2),(2,2))
def contract(a,b):return np.einsum('...ij,...ij->...',a,b)
def normalize(phi,g,a,tr,weight):
    det=np.linalg.det(g);assert np.all(det>0)
    f=np.exp(-weight*np.log(det)/3)
    G=g*f[...,None,None];A=a*f[...,None,None];P=phi-np.log(f)/4
    old=np.exp(4*phi)[...,None,None];new=np.exp(4*P)[...,None,None]
    errors=[float(np.max(abs(old*g-new*G))),float(np.max(abs(old*(a+g*tr[...,None,None]/3)-new*(A+G*tr[...,None,None]/3))))]
    assert max(errors)<1e-12
    return P,G,A,errors
def d(a,j,h):
    axis=2-j
    result=(np.roll(a,2,axis)-8*np.roll(a,1,axis)+8*np.roll(a,-1,axis)-np.roll(a,-2,axis))/(12*h[j])
    # One-sided physical storage edges, no periodic wrap.
    r=np.moveaxis(result,axis,0);edge=np.moveaxis(np.gradient(a,h[j],axis=axis,edge_order=2),axis,0)
    r[:2]=edge[:2];r[-2:]=edge[-2:]
    return result
def gamma(g,h):
    gi=np.linalg.inv(g);ld=np.log(np.linalg.det(g))
    return np.stack([-sum(d(gi[...,i,j],j,h)+.5*gi[...,i,j]*d(ld,j,h) for j in range(3)) for i in range(3)],axis=-1)
def main():
    rng=np.random.default_rng(74);B=rng.normal(size=(8192,3,3))*.08+np.eye(3);g=B@B.transpose(0,2,1);g*= (np.exp(np.linspace(-2e-5,2e-5,len(g)))/np.linalg.det(g))[:,None,None]**(1/3)
    P,G,A,e=normalize(np.zeros(len(g)),g,g*0,np.zeros(len(g)),np.ones(len(g)))
    assert np.max(abs(np.linalg.det(G)-1))<1e-12
    p=pathlib.Path('evidence/incoming/checkpoint.it_147456.h5')
    with h5py.File(p,'r+') as f:
        idx={}
        def visit(n,o):
            m=re.fullmatch(r'(.+) it=147456 tl=0 rl=2',n)
            if isinstance(o,h5py.Dataset) and m:idx[m[1].lower()]=n
        f.visititems(visit)
        def get(k):return f[idx['ml_bssn::'+k]][...]
        def tensor(k):
            sh=get(k+'11').shape;a=np.empty(sh+(3,3))
            for i,j in C:a[...,i,j]=a[...,j,i]=get(k+str(i+1)+str(j+1))
            return a
        phi=get('phi');g=tensor('gt');a=tensor('at');tr=get('trk')
        b=f[idx['ml_bssn::phi']];o=np.asarray(b.attrs['origin']);h=np.asarray(b.attrs['delta'])
        z,y,x=np.meshgrid(*[o[i]+h[i]*np.arange(phi.shape[2-i]) for i in (2,1,0)],indexing='ij')
        r=np.sqrt(x*x+y*y+z*z)
        # C2 taper, exactly one in dense core and zero outside r=9.
        q=np.clip((9-r)/3,0,1);weight=q**3*(10-15*q+6*q*q)
        P,G,A,e=normalize(phi,g,a,tr,weight)
        dg=gamma(G,h)-gamma(g,h)
        # FD4 support may expand by two cells, but not to outer AMR faces.
        assert np.max(abs(dg[:,:,:2]))==0 and np.max(abs(dg[:,:,-2:]))==0
        assert np.max(abs(dg[:,:2,:]))==0 and np.max(abs(dg[:,-2:,:]))==0 and np.max(abs(dg[-2:]))==0
        out={'phi':P}
        for i,j in C:
            k=str(i+1)+str(j+1);out['gt'+k]=G[...,i,j];out['at'+k]=A[...,i,j]
        for i in range(3):out['xt'+str(i+1)]=get('xt'+str(i+1))+dg[...,i]
        assert all(np.isfinite(v).all() for v in out.values())
        mask=weight==1
        before=float(np.sqrt(np.mean((np.linalg.det(g)[mask]-1)**2)));after=float(np.sqrt(np.mean((np.linalg.det(G)[mask]-1)**2)))
        assert before>1e-10 and after<1e-12
        for k,v in out.items():f[idx['ml_bssn::'+k]][...]=v
        assert all(np.array_equal(get(k),v) for k,v in out.items())
    r={'scope':'fine current timelevel only, compact conformal normalization and contracted connection delta, unchanged physical ADM fields and fluid; exploratory native probe','det_rms_before':before,'det_rms_after':after,'representation_errors':e,'fields':len(out),'max_connection_delta':float(np.max(abs(dg)))}
    pathlib.Path('evidence/normalization.json').write_text(json.dumps(r,allow_nan=False));print('DET_NORMALIZATION',json.dumps(r),flush=True)
if __name__=='__main__':main()
