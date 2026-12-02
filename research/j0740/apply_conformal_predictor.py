"""Apply bounded conformal predictor to exact RNSID input; unchanged primitive fields."""
import sys,array,hashlib,pathlib,math,json
def sha(p):return hashlib.file_digest(open(p,'rb'),'sha256').hexdigest()
def apply(source,factor,out):
    assert sys.byteorder=='little'
    assert sha(source)=='0d74b8bfbe62b26a1fa2fe6fc5cdefb9698f00489e9ab2f09681159f3ba75587'
    n=536769;nv=65**3
    a=array.array('d');r=array.array('d')
    with open(source,'rb') as f:a.fromfile(f,23*n)
    with open(factor,'rb') as f:r.fromfile(f,n);assert not f.read(1)
    assert all(math.isfinite(x) and x>0 and abs(1/x-1)<.02 for x in r)
    def integrals():
        mass=[];ang=[]
        for i in range(nv,n):
            xx,xy,xz,yy,yz,zz=[a[k*n+i] for k in range(6)]
            det=xx*(yy*zz-yz*yz)-xy*(xy*zz-xz*yz)+xz*(xy*yz-xz*yy)
            vx,vy,vz=[a[k*n+i] for k in (19,20,21)]
            lx=xx*vx+xy*vy+xz*vz;ly=xy*vx+yy*vy+yz*vz;lz=xz*vx+yz*vy+zz*vz
            vs=vx*lx+vy*ly+vz*lz
            assert det>0 and 0<=vs<1
            W=1/math.sqrt(1-vs);rho,eps,p=[a[k*n+i] for k in (16,17,18)]
            dv=math.sqrt(det)*.75**3
            j=i-nv;x=-23.625+.75*(j%64);y=-23.625+.75*((j//64)%64)
            mass.append(dv*rho*W);ang.append(dv*(rho*(1+eps)+p)*W*W*(x*ly-y*lx))
        return math.fsum(mass),math.fsum(ang)
    before=integrals();unchanged=hashlib.sha256(a[12*n:].tobytes()).hexdigest()
    for k in range(12):
        for i,q in enumerate(r):
            a[k*n+i]*=(1/q if k<6 else math.sqrt(q))
    after=integrals()
    assert hashlib.sha256(a[12*n:].tobytes()).hexdigest()==unchanged
    drift=[abs(b/a-1) for a,b in zip(before,after)]
    print(json.dumps({'original_integrals':before,'candidate_integrals':after,'relative_mass_J_proxy_drift':drift,'unchanged_lapse_shift_matter_velocity':True,'factor_sha256':sha(factor)},indent=2),flush=True)
    assert max(drift)<.002,drift
    with open(out,'wb') as f:a.tofile(f)
    print('CONFORMAL_CANDIDATE_SHA256',sha(out),flush=True)
if __name__=='__main__':apply(*sys.argv[1:])
