"""Continue validated coupled native input; measure actual densitized mass and J."""
import json,sys,math,re,pathlib,zipfile,hashlib
if len(sys.argv)<2 or sys.argv[1]!='prepare':
    import numpy as np
    from spatial_audit import load,partition
DX=.75
STEPS=16
TIMES=(0,4,8,12,16)
CANDIDATE='ffe8829b93a5a716e881d76f22aed89526536819a989ac212535b6649e645f7e'
TARGET=(2.4100687536389045,.6872385859682141)
def sha(p):
    with open(p,'rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def prepare(root):
    assert sha(root/'initial/direct.bin')==CANDIDATE
    s=(root/'original-legacy.par').read_text()
    for key,val in {'Cactus::cctk_itlast':'16','CarpetX::out_tsv_vars':'"AsterX::cons_vector Z4c::HC Z4c::MtC Z4c::Theta Z4c::K_hat HydroBaseX::rho"','CarpetX::out_tsv':'yes','CarpetX::out_tsv_every':'4','AsterX::tmunu_interp_order':'4'}.items():
        s,n=re.subn(r'(?ms)^\s*'+re.escape(key)+r'\s*=\s*(?:"[^"]*"|[^\n]*)',lambda m:'\n'+key+' = '+val,s)
        assert n<=1,(key,n)
        if n==0:s+='\n'+key+' = '+val+'\n'
    for anchor in ('CarpetX::max_num_levels = 1','EOSX::j0740_consistent_derivatives = no','Con2PrimFactory::c2p_prime = "Palenzuela"','Con2PrimFactory::c2p_second = "RePrimAnd"'):
        assert anchor in s,anchor
    (root/'extended.par').write_text(s)
def norms(path,n,steps):
    lines=path.read_text().splitlines()
    assert lines[0].startswith('# 1:iteration\t2:time\t')
    r=np.array([list(map(float,line.split('\t'))) for line in lines[1:]])
    assert r.shape==(steps+1,n) and np.isfinite(r).all()
    assert np.array_equal(r[:,0],np.arange(steps+1))
    assert np.max(np.abs(r[:,1]-.1875*np.arange(steps+1)))<1e-12
    return r
def integrals(a):
    assert a.shape==(64,64,64,7)
    q=-23.625+DX*np.arange(64)
    j=q[:,None,None]*a[...,2]-q[None,:,None]*a[...,1]
    return np.array([np.sum(a[...,0],dtype=np.float64),np.sum(j,dtype=np.float64)])*DX**3
def regions(h,m,mask):
    result={}
    for k,name in enumerate(('outer_four_layers','core','envelope','low_density_interior')):
        ksel=mask==k
        result[name]={'points':int(ksel.sum()),'H_squared':float(np.sum(h[ksel]**2)),'M_squared':float(np.sum(m[ksel]**2))}
    return result
def spatial(archive):
    assert sha(archive)=='53d34bb5b6f891bee878f53fba264b95f3e678e712f8d695599da60fa7d95a53'
    with zipfile.ZipFile(archive) as z:
        r,_=load(z,'hydrobasex-rho',0,64,-23.625,1);p=np.pad(r[...,0],1,mode='edge')
        rho=sum(p[i:i+65,j:j+65,k:k+65] for i in (0,1) for j in (0,1) for k in (0,1))/8
        mask=partition(rho,4);result={}
        for i in (0,4):
            H,_=load(z,'z4c-hc',i,65,-24.,1);M,_=load(z,'z4c-mtc',i,65,-24.,3)
            result[str(i)]=regions(H[...,0],M,mask)
    print(json.dumps({'archive_regions':result,'scope':'coordinate squared sums; not physical volume integral'},indent=2,allow_nan=False))
def analyze(root,reference):
    assert sha(root/'initial/direct.bin')==CANDIDATE
    log=(root/'extended.log').read_text()
    assert 'Done.' in log.splitlines() and re.search(r'total iterations:\s+16\s*$',log,re.M)
    c=sum(map(int,re.findall(r'J0740_NATIVE_CELL_LOAD points=(\d+)',log)));v=sum(map(int,re.findall(r'J0740_NATIVE_VERTEX_LOAD points=(\d+)',log)))
    assert (c,v)==(262144,287496)
    d=root/'extended/norms'
    h=norms(d/'z4c-hc.tsv',20,STEPS);m=norms(d/'z4c-mtc.tsv',56,STEPS);r=norms(d/'hydrobasex-rho.tsv',20,STEPS)
    f=norms(d/'asterx-con2prim_flag.tsv',20,STEPS);theta=norms(d/'z4c-theta.tsv',20,STEPS)
    ref=json.loads(pathlib.Path(reference).read_text())
    assert ref['verified_candidate_sha256']==CANDIDATE and ref['candidate_improvement'] is True
    mh=m[:,[9,27,45]]
    # Reproduction gate at exact same t=0..0.75, separate from longer evolution.
    match=max(float(np.max(np.abs(h[:5,9]-ref['H_history'])/np.maximum(np.abs(ref['H_history']),1e-14))),float(np.max(np.abs(mh[:5]-ref['M_history'])/np.maximum(np.abs(ref['M_history']),1e-14))))
    # The archive loader operates on old-format TSV; use a temporary uncompressed
    # ZIP of only the native groups needed for independently reconstructing moments.
    # Directories are never treated as raw points; overlapping ghost copies are removed.
    class Directory:
        def __init__(self,p):self.p=p
        def namelist(self):return [str(x.relative_to(self.p)) for x in self.p.rglob('*.tsv')]
        def open(self,n):return (self.p/n).open('rb')
    z=Directory(root/'extended')
    history=[]
    for i in TIMES:
        a,meta=load(z,'asterx-cons_vector',i,64,-23.625,7)
        vals=integrals(a)
        history.append({'iteration':i,'time':.1875*i,'M0':float(vals[0]),'Jz':float(vals[1]),'grid':{k:v for k,v in meta.items() if k!='members'}})
    vals=np.array([[x['M0'],x['Jz']] for x in history])
    absolute=np.max(np.abs(vals/TARGET-1),axis=0)
    drift=np.max(np.abs(vals/vals[0]-1),axis=0)
    initial_ratio=vals[0]/TARGET-1
    density=float(np.max(np.abs(r[:,3]/r[0,3]-1)))
    ratios=np.max(mh,axis=0)/np.max(mh[:5],axis=0)
    result={'completed':True,'steps':STEPS,'t_final':3.,'candidate_sha256':CANDIDATE,'short_history_relative_disagreement':match,'short_history_reproduced':match<1e-6,'native_M0_J_history':history,'native_initial_target_relative_difference':initial_ratio.tolist(),'native_max_target_relative_difference':absolute.tolist(),'native_max_relative_drift':drift.tolist(),'native_conservation_pass':bool(max(absolute)<.002 and max(drift)<.002),'H_history':h[:,9].tolist(),'M_history':mh.tolist(),'theta_L2':theta[:,9].tolist(),'momentum_peak_ratio_to_short_run':ratios.tolist(),'momentum_non_growth':bool(np.all(mh[-1]<=mh[0])),'max_density_relative_drift':density,'max_sampled_c2p_flag':float(np.max(f[:,3])),'physical_stability_certified':False,'canonical_76_of_76':'NOT_ESTABLISHED'}
    (root/'extended-result.json').write_text(json.dumps(result,indent=2,allow_nan=False))
    print(json.dumps(result,indent=2,allow_nan=False),flush=True)
    assert match<1e-6,'short history failed to reproduce'
    assert result['native_conservation_pass'],'native conservation gate failed'
    assert result['max_sampled_c2p_flag']<=4,'primitive recovery gate failed'
    assert result['momentum_non_growth'],'momentum non-growth gate still failed'
def selftest():
    a=np.zeros((64,64,64,7));a[...,0]=1.
    q=-23.625+DX*np.arange(64)
    a[...,1]=-q[None,:,None];a[...,2]=q[:,None,None]
    expected=[48.**3,2*64**2*DX**3*np.sum(q*q)]
    assert np.allclose(integrals(a),expected,rtol=1e-14)
    a[...,1:3]=0
    assert integrals(a)[1]==0
    print('MANUFACTURED_NATIVE_MASS_J_PASS')
if __name__=='__main__':
    op=sys.argv[1]
    if op=='selftest':selftest()
    elif op=='prepare':prepare(pathlib.Path(sys.argv[2]))
    elif op=='spatial':spatial(pathlib.Path(sys.argv[2]))
    elif op=='analyze':analyze(pathlib.Path(sys.argv[2]),pathlib.Path(sys.argv[3]))
    else:raise SystemExit('unknown operation')
