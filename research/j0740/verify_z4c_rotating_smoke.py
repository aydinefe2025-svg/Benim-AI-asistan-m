import hashlib,zipfile,sys,math,re,json
from pathlib import Path
FILES=('asterx-con2prim_flag','hydrobasex-eps','hydrobasex-press','hydrobasex-rho','z4c-hc','z4c-mtc','z4c-theta')
SHA='eafdb8a21d8f6701373aa95ce664cdea8631e74d6a9a4a6a64986a892a6f7b45'
def rows(data,n):
    lines=data.decode().splitlines(); assert len(lines)==6 and lines[0].startswith('# 1:iteration\t2:time\t')
    a=[list(map(float,l.split('\t'))) for l in lines[1:]]
    assert all(len(r)==n and all(map(math.isfinite,r)) for r in a)
    assert [r[0] for r in a]==list(range(5)) and [r[1] for r in a]==[i*.1875 for i in range(5)]
    return a
def audit(p):
    assert hashlib.sha256(Path(p).read_bytes()).hexdigest()==SHA
    with zipfile.ZipFile(p) as z:
        assert z.testzip() is None
        out={}
        for mode in ('legacy','consistent'):
            log=z.read(mode+'.log').decode(); assert log.splitlines().count('Done.')>=1
            assert re.search(r'total iterations:\s+4\s*$',log,re.M)
            c=sum(map(int,re.findall(r'J0740_NATIVE_CELL_LOAD points=(\d+)',log)));v=sum(map(int,re.findall(r'J0740_NATIVE_VERTEX_LOAD points=(\d+)',log)))
            assert c==262144 and v==287496,(c,v)
            a={f:rows(z.read(f'{mode}/norms/{f}.tsv'),56 if f=='z4c-mtc' else 20) for f in FILES}
            h=a['z4c-hc'];m=a['z4c-mtc'];rho=a['hydrobasex-rho'];flags=a['asterx-con2prim_flag'];theta=a['z4c-theta']
            assert all(1<=r[2]<=r[3]<=4 for r in flags)
            assert all(r[2]>0 and r[3]>=r[2] for r in rho)
            ratios=[m[-1][k]/m[0][k] for k in (9,27,45)]
            out[mode]={'steps':4,'cell_assignments':c,'vertex_assignments':v,'norm_files':7,'H_L2_history':[r[9] for r in h],'M_L2_history':[[r[k] for k in (9,27,45)] for r in m],'M_final_to_initial':ratios,'rho_max_relative_change':rho[-1][3]/rho[0][3]-1,'theta_final_L2':theta[-1][9],'c2p_max_flag':max(r[3] for r in flags),'momentum_non_growth':all(x<=1 for x in ratios)}
        # Explicit separation: archived smoke proof does not certify physics.
        return {'native_smoke_completed':True,'physical_stability_certified':False,'matched_long_run_76_of_76':False,'diagnostic_files':14,'samples_per_file':5,'modes':out}
if __name__=='__main__':
    print(json.dumps(audit(sys.argv[1]),indent=2,allow_nan=False))
