"""Read true native mass/J and constraints from a single level openPMD archive."""
import sys, pathlib, json, re
import numpy as np
import h5py

TARGET = np.array([2.4100687536389045, .6872385859682141])
TIMES = tuple(range(9))
E = pathlib.Path(sys.argv[1])
LOG = (E/'extended.log').read_text()
assert 'Done.' in LOG.splitlines() and re.search(r'total iterations:\s+8\s*$',LOG,re.M)
assert [sum(map(int,re.findall('J0740_NATIVE_'+k+'_LOAD points=(\\d+)',LOG))) for k in ('CELL','VERTEX')]==[262144,287496]
P=E/'extended'
q=-23.625+.75*np.arange(64)
vals=[]
for i in TIMES:
    with h5py.File(P/f'extended.it{i:08d}.h5','r') as f:
        assert list(f['data'])==[str(i)]
        t=f['data'][str(i)]
        assert int(t.attrs['numPatches'])==int(t.attrs['numLevels_patch00'])==1
        assert abs(float(t.attrs['time'])-.09375*i)<1e-12
        cover=np.zeros((64,64,64),dtype=np.uint16)
        for a,b,c,d,e,g in np.asarray(t.attrs['chunkInfo_patch00_lev00']).reshape(-1,6):
            assert 0<=a<d<=64 and 0<=b<e<=64 and 0<=c<g<=64
            cover[a:d,b:e,c:g]+=1
        assert np.all(cover==1)
        assert list(t['meshes'])==['asterx_cons_vector_patch00_lev00']
        m=t['meshes/asterx_cons_vector_patch00_lev00']
        assert list(m.attrs['axisLabels'])==[b'z',b'y',b'x'] and m.attrs['dataOrder']==b'C'
        assert np.array_equal(m.attrs['gridGlobalOffset'],[-24.]*3)
        assert np.array_equal(m.attrs['gridSpacing'],[.75]*3)
        def component(k):
            d=m['asterx_'+k]
            assert d.shape==(65,65,65) and np.array_equal(d.attrs['position'],[.5]*3)
            a=d[:64,:64,:64].transpose(2,1,0)
            assert np.isfinite(a).all()
            return a
        rho,mx,my=[component(k) for k in ('dens','momx','momy')]
    vals.append(np.array([np.sum(rho,dtype=np.float64),np.sum(q[:,None,None]*my-q[None,:,None]*mx,dtype=np.float64)])*.75**3)
def norms(name,k):
    x=np.loadtxt(P/'norms'/name,ndmin=2)
    assert x.shape==(9,k) and np.isfinite(x).all()
    assert np.array_equal(x[:,0],np.arange(9)) and np.max(np.abs(x[:,1]-.09375*np.arange(9)))<1e-12
    return x
h=norms('z4c-hc.tsv',20)[:,9]
m=norms('z4c-mtc.tsv',56)[:,[9,27,45]]
rho=norms('hydrobasex-rho.tsv',20)[:,3]
flag=float(np.max(norms('asterx-con2prim_flag.tsv',20)[:,3]))
v=np.asarray(vals)
error=np.max(np.abs(v/TARGET-1),axis=0)
drift=np.max(np.abs(v/v[0]-1),axis=0)
conserve=bool(max(error)<.002 and max(drift)<.002)
nongrowth=bool(np.all(m[-1]<=m[0]))
r=dict(schema='j0740.corrected.half_dt.v1',candidate_sha256='636281f3418c90cd84999869a51de07af45bf5dc718e9454f9dbae654ce0cfbb',executed_steps=8,t_final=.75,iterations=TIMES,M0_J_history=v.tolist(),initial_target_error=np.abs(v[0]/TARGET-1).tolist(),threshold_fraction=.002,max_target_error=error.tolist(),max_relative_drift=drift.tolist(),native_conservation_pass=conserve,H_L2_history=h.tolist(),M_L2_history=m.tolist(),momentum_non_growth=nongrowth,peak_density_drift=float(np.max(np.abs(rho/rho[0]-1))),max_C2P_flag=flag,physical_stability_certified=False)
ref=json.loads(pathlib.Path(sys.argv[2]).read_text())
assert ref['candidate_sha256']==r['candidate_sha256']
baseline_h=np.asarray(ref['H_L2_history'][:5])
baseline_m=np.asarray(ref['M_L2_history'][:5])
r['H_peak_ratio_to_control']=float(np.max(h)/np.max(baseline_h))
r['M_peak_ratios_to_control']=(np.max(m,axis=0)/np.max(baseline_m,axis=0)).tolist()
assert np.max(np.abs(m[0]-baseline_m[0]))<1e-12 and abs(h[0]-baseline_h[0])<1e-12
r['matched_time_M_increment_ratios']={}
for i in range(1,5):
    r['matched_time_M_increment_ratios'][str(i*.1875)]=((m[2*i]-m[0])/(baseline_m[i]-baseline_m[0])).tolist()
r['comparison_pass']=bool(r['H_peak_ratio_to_control']<=1 and max(r['M_peak_ratios_to_control'])<=1)
(E/'corrected-result.json').write_text(json.dumps(r,indent=2,allow_nan=False)+'\n')
print(json.dumps(r,indent=2,allow_nan=False),flush=True)
assert conserve,'native conservation threshold failed'
assert flag<=4,'primitive recovery threshold failed'
assert r['comparison_pass'],'matched-time absolute H/M comparison worsened'
assert nongrowth,'momentum non-growth threshold failed'
