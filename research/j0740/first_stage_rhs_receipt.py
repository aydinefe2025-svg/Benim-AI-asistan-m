"""Add a read-only first-stage hydro RHS receipt, or audit its archive."""
import hashlib,itertools,json,pathlib,re,sys
SPEC='798923260dbaecbfc1b3f68f2ed76295f0e9b11b'
def install(p):
    s=p.read_text()
    assert 'J0740_RHS_STAGE' not in s
    old='''        momxrhs(p.I) += calcupdate_hydro(gf_fmomx, p);
        momyrhs(p.I) += calcupdate_hydro(gf_fmomy, p);
        momzrhs(p.I) += calcupdate_hydro(gf_fmomz, p);'''
    new='''        const double j0740_sx=momxrhs(p.I), j0740_sy=momyrhs(p.I), j0740_sz=momzrhs(p.I);
        const double j0740_fx=calcupdate_hydro(gf_fmomx,p), j0740_fy=calcupdate_hydro(gf_fmomy,p), j0740_fz=calcupdate_hydro(gf_fmomz,p);
        momxrhs(p.I) += j0740_fx;
        momyrhs(p.I) += j0740_fy;
        momzrhs(p.I) += j0740_fz;
        if (p.x*p.x+p.y*p.y+p.z*p.z<=144.0)
          printf("J0740_RHS_STAGE %.17g %.17g %.17g %.17g %.17g %.17g %.17g %.17g %.17g %.17g %.17g %.17g %.17g\\n",
                 j0740_stage_time, double(p.x), double(p.y), double(p.z),
                 j0740_sx, j0740_sy, j0740_sz, j0740_fx, j0740_fy, j0740_fz,
                 double(momxrhs(p.I)), double(momyrhs(p.I)), double(momzrhs(p.I)));'''
    anchor='  const auto calcupdate_hydro ='
    assert s.count(old)==s.count(anchor)==s.count('#include <array>')==1
    s=s.replace('#include <array>','#include <array>\n#include <cstdio>',1)
    s=s.replace(anchor,'  const double j0740_stage_time=cctk_time;\n'+anchor,1).replace(old,new,1)
    p.write_text(s)
    print('read-only diagnostic patch SHA256',hashlib.sha256(s.encode()).hexdigest())
def analyze(root,ref,data):
    import h5py,numpy as np
    report=json.loads(ref.read_text())
    assert report['candidate_sha256']=='636281f3418c90cd84999869a51de07af45bf5dc718e9454f9dbae654ce0cfbb'
    for name,cols,k in [('z4c-hc.tsv',[9],'H_L2_history'),('z4c-mtc.tsv',[9,27,45],'M_L2_history')]:
        a=np.loadtxt(root/'extended/norms'/name,ndmin=2)
        b=np.asarray(report[k])[:2].reshape(2,len(cols))
        assert a.shape[0]==2 and np.array_equal(a[:,0],[0,1]) and np.allclose(a[:,1],[0,.1875],rtol=0,atol=1e-12)
        assert np.max(np.abs(a[:,cols]-b)/np.maximum(np.abs(b),1e-14))<1e-6
    lines=[np.fromstring(l.split('J0740_RHS_STAGE ',1)[1],sep=' ') for l in (root/'extended.log').read_text().splitlines() if 'J0740_RHS_STAGE ' in l]
    a=np.asarray(lines);assert a.ndim==2 and a.shape[1]==13 and np.isfinite(a).all()
    counts={str(k):int(np.sum(a[:,0]==k)) for k in sorted(set(a[:,0]))}
    a=a[a[:,0]==0.]
    q=np.rint((a[:,1:4]+23.625)/.75).astype(int)
    assert np.all((q>=0)&(q<64)) and np.allclose(a[:,1:4],-23.625+.75*q,rtol=0,atol=1e-12)
    expected=set()
    for x,y,z in itertools.product(range(64),repeat=3):
        if sum((-.0-23.625+.75*k)**2 for k in (x,y,z))<=144:expected.add((x,y,z))
    assert len(q)==len(expected) and set(map(tuple,q))==expected,counts
    src,flux,total=np.split(a[:,4:],3,axis=1)
    assert np.max(np.abs(src+flux-total))<1e-12
    def h5(i,g,ns):
        with h5py.File(data/f'extended.it{i:08d}.h5') as f:
            z=f[f'data/{i}/meshes/{g}_patch00_lev00']
            assert list(z.attrs['axisLabels'])==[b'z',b'y',b'x']
            assert np.array_equal(z.attrs['gridSpacing'],[.75]*3)
            assert np.array_equal(z.attrs['gridGlobalOffset'],[-24.]*3)
            if ns is None:assert len(z)==1;ns=list(z)
            assert all(np.array_equal(z[n].attrs['position'],[.5]*3) for n in ns)
            return np.stack([z[n][:64,:64,:64].transpose(2,1,0)[tuple(q.T)] for n in ns],axis=-1)
    rho=h5(0,'hydrobasex_rho',None)[:,0]; frac=rho/rho.max()
    ns=['asterx_zvec_'+k for k in 'xyz']
    dz=(h5(1,'asterx_zvec',ns)-h5(0,'asterx_zvec',ns))/.1875
    er=a[:,1:4]/np.linalg.norm(a[:,1:4],axis=1)[:,None]
    radial=lambda v:np.sum(v*er,axis=1)
    result={}
    for name,mask in [('core',frac>=.5),('envelope',(frac>=.01)&(frac<.5)),('tenuous',(frac>=.001)&(frac<.01))]:
        s,f,r,v=[radial(t)[mask] for t in (src,flux,total,dz)]
        def norm(x):return float(np.linalg.norm(x))
        result[name]={'cells':int(mask.sum()),'radial_source_rms':norm(s)/np.sqrt(len(s)),'radial_flux_rms':norm(f)/np.sqrt(len(f)),'radial_rhs_rms':norm(r)/np.sqrt(len(r)),'signed_rhs_vs_full_step_speed_increment_cosine':float(np.dot(r,v)/(norm(r)*norm(v))),'flux_source_signed_cosine':float(np.dot(s,f)/(norm(s)*norm(f))),'rhs_over_combined_term_norm':norm(r)/(norm(s)+norm(f))}
    out={'schema':'j0740.native.rk4-stage0-hydro-rhs.v1','stage_counts':counts,'stage0_cells':len(q),'source_flux_sum_exact':True,'regions':result,'scope':'native conserved momentum RHS at t=0; full-step primitive increment only a comparison'}
    (root/'stage0-result.json').write_text(json.dumps(out,indent=2,allow_nan=False)+'\n')
    print(json.dumps(out,indent=2,allow_nan=False))
if __name__=='__main__':
    if sys.argv[1]=='install':install(pathlib.Path(sys.argv[2]))
    else:analyze(*map(pathlib.Path,sys.argv[2:]))
