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
def take(i):
    with h5py.File(p/f'extended.it{i:08d}.h5') as f:
        assert list(f['data'])==[str(i)]
        x=f['data'][str(i)];assert abs(float(x.attrs['time'])-.1875*i)<1e-12
        assert int(x.attrs['numPatches'])==int(x.attrs['numLevels_patch00'])==1
        def z(g,c=None,n=65):return group(x,g,c,n)
        def scalar(g):return z(g)[...,0]
        s=('xx','xy','xz','yy','yz','zz')
        g=sym(z('z4c_gamma_tilde', ['z4c_gammat'+k for k in s]))+np.eye(3)
        A=sym(z('z4c_a_tilde',['z4c_at'+k for k in s]))
        kh,th,chi=map(scalar,['z4c_k_hat','z4c_theta','z4c_chi'])
        alpha=1+scalar('z4c_alphag')
        beta=z('z4c_betag',['z4c_betag'+k for k in 'xyz'])
        ti=z('tmunubasex_etti',['tmunubasex_ett'+k for k in 'xyz'])
        tij=sym(z('tmunubasex_etij',['tmunubasex_et'+k for k in s]))
        m=z('z4c_mtc',['z4c_mtc'+k for k in 'xyz'])
        rho=z('hydrobasex_rho',n=64)[...,0]
    t=terms(g,A,kh+2*th,chi,alpha,beta,ti,tij,4,.75)
    inv=np.linalg.inv(g)*np.linalg.det(g)[...,None,None]
    dkh=np.stack([deriv(kh,k,4,.75) for k in range(3)],axis=-1)
    kpart=-2/3*np.einsum('...ij,...j->...i',inv,dkh)
    n=np.concatenate((t[...,:2,:],kpart[...,None,:],(t[...,2,:]-kpart)[...,None,:],t[...,3:,:]),axis=-2)
    return m,n,rho
f=json.loads(ref.read_text())
assert f['candidate_sha256']=='636281f3418c90cd84999869a51de07af45bf5dc718e9454f9dbae654ce0cfbb'
def verify(name,cols,ref):
    a=np.loadtxt(p/'norms'/name,ndmin=2)
    assert a.shape[0]==5 and np.array_equal(a[:,0],np.arange(5))
    r=np.array(ref)[:5].reshape(5,len(cols))
    assert np.isfinite(a).all()
    return float(np.max(np.abs(a[:,cols]-r)/np.maximum(np.abs(r),1e-14)))
history=max(verify('z4c-hc.tsv',[9],f['H_L2_history']),verify('z4c-mtc.tsv',[9,27,45],f['M_L2_history']))
assert history<1e-6,('differing evolution',history)
base,bt,rho=take(0)
r=np.pad(rho,1,mode='edge')
r=sum(r[i:i+65,j:j+65,k:k+65] for i in (0,1) for j in (0,1) for k in (0,1))/8
mask=partition(r,4);inside=mask!=0
keys=('div_A','connection_A','trace_Khat','trace_2Theta','chi_gradient','matter')
def regions(m,t):
    v=m-base; dt=t-bt
    out={}
    for i,k in enumerate(('outer_four_layers','core','envelope','low_density_interior')):
        q=mask==i
        d=v[q]; power=float(np.sum(d*d))
        out[k]={'vertices':int(q.sum()),'M_squared':float(np.sum(m[q]**2)),'increment_squared':power}
        if i and power:out[k]['signed_increment_projection']=dict(zip(keys,(np.einsum('pti,pi->t',dt[q],d)/power).tolist()))
    return out
out={'history_relative_disagreement':history,'replay_limit':1e-6,'candidate_sha256':f['candidate_sha256'],'snapshots':{},'scope':'full-region native increment; term attribution only on validated fourth-order interior'}
for i in ids:
    m,t,_=(base,bt,rho) if i==0 else take(i)
    er=float(np.linalg.norm((t.sum(axis=-2)-m)[inside])/np.linalg.norm(m[inside]))
    assert er<1e-6,(i,'no attribution: native replay mismatch',er)
    out['snapshots'][str(i)]={'replay_relative_error':er,'regions':regions(m,t)}
(root/'momentum-growth-attribution.json').write_text(json.dumps(out,indent=2,allow_nan=False)+'\n')
print(json.dumps(out,indent=2,allow_nan=False))
