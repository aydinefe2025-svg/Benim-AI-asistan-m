"""Controlled Z4c experiments: preserve initial state and change one variable."""
import pathlib,os,sys,re,json,math,array
ARMS={'conformal':{'AsterX::tmunu_interp_order':'4'}}
def prepare(arm,root):
    p=root/'original-legacy.par'; s=p.read_text()
    old=re.findall(r'(?m)^\s*AsterX::tmunu_interp_order\s*=\s*(\d+)',s)
    assert old in ([],['4']),('reference not fourth order',old)
    print('TMUNU_REFERENCE_ORDER',old or ['4 (pinned default)'],flush=True)
    for key,value in {'CarpetX::out_tsv_vars':'"Z4c::HC Z4c::MtC Z4c::Theta HydroBaseX::rho"','CarpetX::out_tsv':'yes','CarpetX::out_tsv_every':str(8 if arm=='half_dt' else 4),**ARMS[arm]}.items():
        s,n=re.subn(r'(?m)^'+re.escape(key)+r'\s*=[^\n]*$',lambda m:key+' = '+value,s)
        assert n<=1,(key,n)
        if n==0:s+='\n'+key+' = '+value+'\n'
    assert 'EOSX::j0740_consistent_derivatives = no' in s
    assert 'Con2PrimFactory::c2p_prime = "Palenzuela"' in s
    assert 'Con2PrimFactory::c2p_second = "RePrimAnd"' in s
    assert 'CarpetX::max_num_levels = 1' in s
    (root/(arm+'.par')).write_text(s)
def norm(root,name,n,steps):
    p=root/'norms'/(name+'.tsv')
    a=p.read_text().splitlines()
    assert a[0].startswith('# 1:iteration\t2:time\t')
    rows=[list(map(float,line.split('\t'))) for line in a[1:]]
    assert len(rows)==steps+1
    assert all(len(r)==n and all(map(math.isfinite,r)) for r in rows)
    assert [r[0] for r in rows]==list(range(steps+1))
    assert all(abs(r[1]-.75*i/steps)<1e-12 for i,r in enumerate(rows))
    return rows
def analyze(arm,root):
    steps=8 if arm=='half_dt' else 4
    log=(root/(arm+'.log')).read_text()
    assert re.search(r'total iterations:\s+'+str(steps)+r'\s*$',log,re.M) and 'Done.' in log.splitlines()
    c=sum(map(int,re.findall(r'J0740_NATIVE_CELL_LOAD points=(\d+)',log)))
    v=sum(map(int,re.findall(r'J0740_NATIVE_VERTEX_LOAD points=(\d+)',log)))
    assert (c,v)==(262144,287496)
    d=root/arm
    h=norm(d,'z4c-hc',20,steps);m=norm(d,'z4c-mtc',56,steps);r=norm(d,'hydrobasex-rho',20,steps);f=norm(d,'asterx-con2prim_flag',20,steps)
    th=norm(d,'z4c-theta',20,steps)
    base=root/'reference'
    bh=norm(base,'z4c-hc',20,4);bm=norm(base,'z4c-mtc',56,4);br=norm(base,'hydrobasex-rho',20,4)
    idx=(9,27,45)
    initial=[h[0][9],*[m[0][k] for k in idx]]
    initial_ref=[bh[0][9],*[bm[0][k] for k in idx]]
    # Initial constraint values may change, but not the original hydrodynamic state.
    # Candidate changes matter consistently with the EOS and Euler first integral.
    with (root/'initial'/'direct.bin').open('rb') as stream:
        stream.seek(8*(16*536769+65**3));rho=array.array('d');rho.fromfile(stream,64**3)
    expected_max=max(rho)
    assert abs(r[0][3]/expected_max-1)<1e-6,(r[0][3],expected_max)

    initial_ratios=[a/b for a,b in zip(initial,initial_ref)]
    peaks=[max(row[9] for row in h),*[max(row[k] for row in m) for k in idx]]
    ref=[max(row[9] for row in bh),*[max(row[k] for row in bm) for k in idx]]
    # Native L2 values are normalized by domain volume in both arms.
    # Compare entire sampled history, not merely the last point.
    ratios=[a/b for a,b in zip(peaks,ref)]
    drift=max(abs(row[3]/r[0][3]-1) for row in r)
    refdrift=max(abs(row[3]/br[0][3]-1) for row in br)
    flagmax=max(row[3] for row in f)
    raw=[p for p in d.rglob('*.tsv') if 'norms' not in p.parts and ('z4c' in p.name.lower() or 'hydrobasex' in p.name.lower())]
    result={'arm':arm,'completed':True,'t_final':.75,'steps':steps,'initial_H_M_L2':initial,'reference_initial_H_M_L2':initial_ref,'initial_ratios':initial_ratios,'peak_H_M_L2':peaks,'peak_ratio_to_archived_baseline':ratios,'final_H_M_L2':[h[-1][9],*[m[-1][k] for k in idx]],'H_history':[row[9] for row in h],'M_history':[[row[k] for k in idx] for row in m],'M_non_growth':all(m[-1][k]<=m[0][k] for k in idx),'density_max_drift':drift,'reference_density_max_drift':refdrift,'max_sampled_c2p_flag':flagmax,'theta_L2':[row[9] for row in th],'raw_spatial_files':len(raw),'candidate_improvement':all(x<=1 for x in initial_ratios) and all(x<=1 for x in ratios) and any(x<.99 for x in ratios[1:]) and drift<=refdrift and flagmax<=4,'physical_stability_certified':False,'initial_density_matches_coupled_candidate':True}
    (root/(arm+'-result.json')).write_text(json.dumps(result,indent=2,allow_nan=False))
    print(json.dumps(result,indent=2,allow_nan=False))
if __name__=='__main__':
    op,arm,root=sys.argv[1:]; assert arm in ARMS
    {'prepare':prepare,'analyze':analyze}[op](arm,pathlib.Path(root))
