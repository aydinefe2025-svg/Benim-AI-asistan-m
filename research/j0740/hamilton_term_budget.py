"""Independent Hamiltonian term budget on the saved finest native patch."""
import pathlib,re,json,sys,os,zipfile,shutil
import numpy as np,h5py
from coupled_projection import Geometry,ricci_scalar,direct_ricci,ricci_controls,source,contract
def budget(g,K,rho,eps,p,v):
    geo=Geometry(g,h_current)
    E,*_=source(g,rho,eps,p,v)
    return {'R_nested':ricci_scalar(geo),'R_direct':direct_ricci(geo),'K_term':geo.hterm(K),'matter':-16*np.pi*E}
def controls():
    ricci_controls()
    sh=(17,17,17);g=np.broadcast_to(np.eye(3),sh+(3,3)).copy()
    z=np.zeros(sh);v=np.zeros(sh+(3,));K=.01*g
    global h_current
    h_current=[1.]*3
    a=budget(g,K,np.ones(sh)*.001,z,z,v)
    assert np.max(abs(a['R_nested']))==0 and np.max(abs(a['R_direct']))==0
    assert np.max(abs(a['K_term']-6e-4))<1e-14
    assert np.max(abs(a['matter']+16*np.pi*.001))<1e-14
    print('HAMILTON_TERM_CONTROLS_PASS',flush=True)
def inspect(path):
    global h_current
    required={'gxx','gxy','gxz','gyy','gyz','gzz','kxx','kxy','kxz','kyy','kyz','kzz','rho','eps','press','vel[0]','vel[1]','vel[2]','h','m1','m2','m3','phi','gt11','gt12','gt13','gt22','gt23','gt33','at11','at12','at13','at22','at23','at33','trk'}
    data={}
    with h5py.File(path,'r') as f:
        def visit(n,o):
            if not isinstance(o,h5py.Dataset) or o.ndim!=3 or not re.search(r'\brl=2\b',n) or not re.search(r'\btl=0\b',n):return
            m=re.search(r'::([^ ]+)',n)
            if not m or m[1].lower() not in required:return
            k=m[1].lower();assert k not in data,(k,n)
            data[k]=(o[...],np.asarray(o.attrs['origin']),np.asarray(o.attrs['delta']))
        f.visititems(visit)
    assert set(data)==required,(required-set(data),set(data)-required)
    rho,o,h_current=data['rho'];shape=rho.shape
    assert all(a.shape==shape and np.array_equal(oo,o) and np.array_equal(hh,h_current) and np.isfinite(a).all() for a,oo,hh in data.values())
    def get(k):return data[k][0]
    def tensor(prefix):
        a=np.empty(shape+(3,3))
        for i,j in ((0,0),(0,1),(0,2),(1,1),(1,2),(2,2)):a[...,i,j]=a[...,j,i]=get(prefix+'xyz'[i]+'xyz'[j])
        return a
    g=tensor('g');assert np.linalg.eigvalsh(g).min()>0
    terms=budget(g,tensor('k'),rho,get('eps'),get('press'),np.stack([get('vel[%d]'%i) for i in range(3)],axis=-1))
    terms['native_H']=get('h')
    geo=Geometry(g,h_current)
    K=tensor('k')
    _,S,*_=source(g,rho,get('eps'),get('press'),np.stack([get('vel[%d]'%i) for i in range(3)],axis=-1))
    M=geo.mom(K)-8*np.pi*S
    for i in range(3):
        terms['native_M'+str(i+1)]=get('m'+str(i+1))
        terms['independent_M'+str(i+1)]=M[...,i]
    def conformal(prefix):
        a=np.empty(shape+(3,3))
        for i,j in ((0,0),(0,1),(0,2),(1,1),(1,2),(2,2)):
            a[...,i,j]=a[...,j,i]=get(prefix+str(i+1)+str(j+1))
        return a
    gt,at=conformal('gt'),conformal('at')
    terms['conformal_det_error']=np.linalg.det(gt)-1
    terms['conformal_trace_error']=contract(np.linalg.inv(gt),at)
    terms['physical_trace_error']=contract(geo.gi,K)-get('trk')
    terms['metric_representation_error']=np.linalg.norm(g-np.exp(4*get('phi'))[...,None,None]*gt,axis=(-2,-1))
    terms['curvature_representation_error']=np.linalg.norm(K-np.exp(4*get('phi'))[...,None,None]*at-g*get('trk')[...,None,None]/3,axis=(-2,-1))
    for name in ('nested','direct'):
        terms['H_'+name]=terms['R_'+name]+terms['K_term']+terms['matter']
        terms['difference_'+name]=terms['H_'+name]-terms['native_H']
    z=o[2]+h_current[2]*np.arange(shape[0])
    result={}
    for trim in (4,5,6):
        inside=np.zeros(shape,bool);inside[trim:-trim,trim:-trim,trim:-trim]=True;inside&=(z[:,None,None]>=-1e-10)
        for label,mask in [('dense',rho>=1e-4),('intermediate',(rho>=1e-5)&(rho<1e-4)),('other',rho<1e-5)]:
            m=inside&mask
            if not m.any():continue
            names=['R_direct','K_term','matter']
            a=np.stack([terms[k][m] for k in names])
            gram=(a@a.T)/a.shape[1]
            assert np.isclose(gram.sum(),np.mean(terms['H_direct'][m]**2),rtol=1e-8,atol=1e-16)
            result[f'{trim}_{label}']={'count':int(m.sum()),'rms':{k:float(np.sqrt(np.mean(v[m]**2))) for k,v in terms.items()},'mean':{k:float(np.mean(v[m])) for k,v in terms.items()},'direct_gram_order':names,'direct_gram':gram.tolist()}
    assert result
    return result
def main():
    controls()
    if sys.argv[1:]==['--preflight']:return
    it=int(os.environ['ITERATION']);label=os.environ['LABEL']
    with zipfile.ZipFile('source.zip') as z:
        n=[n for n in z.namelist() if pathlib.PurePosixPath(n).name=='checkpoint.it_'+str(it)+'.h5' and (it==147456 or 'corrected/checkpoints/' in n)]
        assert len(n)==1,n
        with z.open(n[0]) as r,open('checkpoint.h5','wb') as w:shutil.copyfileobj(r,w,1024*1024)
    result=inspect('checkpoint.h5')
    report={'iteration':it,'label':label,'scope':'finest patch independent Hamiltonian/momentum and BSSN algebraic constraints; no physical certificate','fields':result,'physical_stability_certified':False}
    pathlib.Path('evidence/hamilton_term_budget.json').write_text(json.dumps(report,indent=2,allow_nan=False))
    print('HAMILTON_TERM_BUDGET',json.dumps({'iteration':it,'label':label,'dense':result['4_dense']},allow_nan=False),flush=True)
if __name__=='__main__':main()
