"""Attribute growth only after exact replay of the corrected candidate."""
import json,sys,pathlib
import h5py,numpy as np
from z4c_term_replay import terms,sym,deriv,selftest
from spatial_audit import partition
root,ref=map(pathlib.Path,sys.argv[1:])
p=root/'extended'
ids=(0,1,2,4)
selftest()
def group(it,name,components,n=65):
    q=it['meshes'][name+'_patch00_lev00']
    assert list(q.attrs['axisLabels'])==[b'z',b'y',b'x'],name
    assert np.array_equal(q.attrs['gridGlobalOffset'],[-24.]*3),name
    assert np.array_equal(q.attrs['gridSpacing'],[.75]*3),name
    d={k.lower():v for k,v in q.items()}
    if components is None:
        assert len(d)==1,(name,list(d))
        components=list(d)
    a=[]
    for k in components:
        z=d[k]
        assert z.shape==(65,65,65) and np.array_equal(z.attrs['position'],[0. if n==65 else .5]*3),(name,k,z.shape)
        a.append(z[:n,:n,:n].transpose(2,1,0))
    v=np.stack(a,axis=-1)
    assert np.isfinite(v).all(),name
    return v
from math import factorial
KEYS=('rho','eps','pressure','recovered_z','adm_metric','conformal_inverse')
REF=json.loads(ref.read_text())
assert REF['candidate_sha256']=='636281f3418c90cd84999869a51de07af45bf5dc718e9454f9dbae654ce0cfbb'
for name,cols,key in [('z4c-hc.tsv',[9],'H_L2_history'),('z4c-mtc.tsv',[9,27,45],'M_L2_history')]:
    a=np.loadtxt(p/'norms'/name,ndmin=2)
    assert a.shape[0]==3 and np.array_equal(a[:,0],np.arange(3))
    r=np.asarray(REF[key])[:3].reshape(3,len(cols))
    assert np.max(np.abs(a[:,cols]-r)/np.maximum(np.abs(r),1e-14))<1e-6
def dot(a,b):return np.einsum('...i,...i->...',a,b)
def mv(a,b):return np.einsum('...ij,...j->...i',a,b)
def c2v(a):
    for k in range(3):
        pad=[(2,2) if i==k else (0,0) for i in range(a.ndim)]
        b=np.pad(a,pad,mode='edge')
        a=sum(w*np.take(b,np.arange(65)+j,axis=k) for j,w in enumerate((-1/16,9/16,9/16,-1/16)))
    return a
def take(i):
    with h5py.File(p/f'extended.it{i:08d}.h5') as h:
        it=h['data'][str(i)]
        assert abs(float(it.attrs['time'])-.1875*i)<1e-12
        assert int(it.attrs['numPatches'])==int(it.attrs['numLevels_patch00'])==1
        def z(g,c=None,n=65):return group(it,g,c,n)
        def scalar(g,n=65):return z(g,n=n)[...,0]
        s=['xx','xy','xz','yy','yz','zz']
        rho,eps,pr=[scalar('hydrobasex_'+k,64) for k in ('rho','eps','press')]
        b=z('hydrobasex_bvec',['hydrobasex_bvec'+k for k in 'xyz'],64)
        assert np.max(np.abs(b))<1e-16,'magnetic contribution not negligible'
        zc=z('asterx_zvec',['asterx_zvec_'+k for k in 'xyz'],64)
        g=sym(z('admbasex_metric',['admbasex_g'+k for k in s]))
        gc=sym(z('z4c_gamma_tilde',['z4c_gammat'+k for k in s]))+np.eye(3)
        u=np.linalg.inv(gc)*np.linalg.det(gc)[...,None,None]
        ti=z('tmunubasex_etti',['tmunubasex_ett'+k for k in 'xyz'])
        tij=sym(z('tmunubasex_etij',['tmunubasex_et'+k for k in s]))
        beta=z('z4c_betag',['z4c_betag'+k for k in 'xyz'])
        alpha=1+scalar('z4c_alphag')
        m=z('z4c_mtc',['z4c_mtc'+k for k in 'xyz'])
        native=8*np.pi*mv(u,(ti-mv(tij,beta))/alpha[...,None])
    return tuple(c2v(a) for a in (rho,eps,pr,zc))+(g,u),native,m,rho
def predict(z):
    rho,e,p,v,g,u=z
    low=mv(g,v)
    w2=1+dot(v,low)
    assert np.min(w2)>0
    return -8*np.pi*((rho*(1+e)+p)*np.sqrt(w2))[...,None]*mv(u,low)
x0,s0,m0,rho=take(0)
pad=np.pad(rho,1,mode='edge')
rv=sum(pad[i:i+65,j:j+65,k:k+65] for i in (0,1) for j in (0,1) for k in (0,1))/8
mask=partition(rv,4);inside=mask!=0
def error(x,s):
    return float(np.linalg.norm((predict(x)-s)[inside])/np.linalg.norm(s[inside]))
err0=error(x0,s0);assert err0<1e-6,('initial no attribution',err0)
out={'schema':'j0740.tmunu-source-factor-diagnostic.v1','initial_replay_error':err0,'scope':'signed increments, not causal intervention; fixed initial masks','steps':{}}
for i in (1,2):
    x,s,m,_=take(i);err=error(x,s);assert err<1e-6,(i,'no attribution',err)
    ds=s-s0;dm=m-m0
    change=(predict(x)-predict(x0)-ds)[inside]
    inc=float(np.linalg.norm(change)/np.linalg.norm(ds[inside]))
    assert inc<1e-6,(i,'increment replay failed',inc)
    regs={}
    for region,label in ((1,'core'),(2,'envelope'),(3,'low_density_interior')):
        q=mask==region
        initial=[v[q] for v in x0]; final=[v[q] for v in x]
        d=ds[q]; total=dm[q]
        den_s=float(np.sum(d*d));den_m=float(np.sum(total*total))
        assert min(den_s,den_m)>0
        vals=[]
        for b in range(64):
            pred=predict([final[k] if b>>k&1 else initial[k] for k in range(6)])
            vals.append(np.array([np.sum(pred*d)/den_s,np.sum(pred*total)/den_m]))
        sh=np.zeros((6,2))
        for k in range(6):
            for b in range(64):
                if b>>k&1:continue
                c=b.bit_count()
                sh[k]+=factorial(c)*factorial(5-c)/720*(vals[b|(1<<k)]-vals[b])
        assert np.max(np.abs(sh.sum(axis=0)-(vals[-1]-vals[0])))<1e-9
        regs[label]={'points':int(q.sum()),'projection_on_native_matter_increment':dict(zip(KEYS,sh[:,0].tolist())),'projection_on_native_total_momentum_increment':dict(zip(KEYS,sh[:,1].tolist()))}
    out['steps'][str(i)]={'native_field_relative_error':err,'native_increment_relative_error':inc,'regions':regs}
(root/'matter-factor-diagnostic.json').write_text(json.dumps(out,indent=2,allow_nan=False)+'\n')
print(json.dumps(out,indent=2,allow_nan=False))
