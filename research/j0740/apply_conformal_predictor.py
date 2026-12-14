"""Apply bounded conformal predictor; preserve primitives and refresh derived Lorentz factor."""
import sys,array,hashlib,pathlib,math,json

def sha(p):
    with open(p,'rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def derived_lorentz(a,n):
    out=array.array('d')
    for i in range(n):
        xx,xy,xz,yy,yz,zz=[a[k*n+i] for k in range(6)]
        vx,vy,vz=[a[k*n+i] for k in (19,20,21)]
        v2=xx*vx*vx+yy*vy*vy+zz*vz*vz+2*(xy*vx*vy+xz*vx*vz+yz*vy*vz)
        assert math.isfinite(v2) and -1e-12<=v2<1, (i,v2)
        out.append(1/math.sqrt(1-max(0.,v2)))
    return out

def set_lorentz(a,n,w):
    a[22*n:23*n]=w

def selftest():
    n=1;a=array.array('d',[0.]*23)
    for k,v in enumerate((1,0,0,1,0,1)):a[k]=v
    a[19]=.3;a[20]=.4;a[21]=0.;a[22]=9.
    w=derived_lorentz(a,n)
    assert abs(w[0]-1/math.sqrt(.75))<1e-15
    set_lorentz(a,n,w)
    assert abs(a[22]-w[0])<1e-15
    print('HydroBase Lorentz refresh manufactured test PASS',flush=True)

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
    before=integrals()
    w0=derived_lorentz(a,n)
    stored0=a[22*n:23*n]
    w0rel=max(abs(x-y)/max(abs(y),1e-300) for x,y in zip(w0,stored0))
    unchanged=hashlib.sha256(a[12*n:22*n].tobytes()).hexdigest()
    for k in range(12):
        for i,q in enumerate(r):
            a[k*n+i]*=(1/q if k<6 else math.sqrt(q))
    w1=derived_lorentz(a,n)
    set_lorentz(a,n,w1)
    after=integrals()
    assert hashlib.sha256(a[12*n:22*n].tobytes()).hexdigest()==unchanged
    w1rel=max(abs(a[22*n+i]-w1[i])/w1[i] for i in range(n))
    assert w1rel<1e-14
    drift=[abs(b/a-1) for a,b in zip(before,after)]
    print(json.dumps({'original_integrals':before,'candidate_integrals':after,
      'relative_mass_J_proxy_drift':drift,'unchanged_lapse_shift_rho_eps_pressure_velocity':True,
      'baseline_stored_lorentz_max_relative_mismatch':w0rel,
      'candidate_lorentz_recomputed_from_metric_velocity':True,
      'candidate_lorentz_max_relative_mismatch':w1rel,
      'factor_sha256':sha(factor)},indent=2),flush=True)
    assert max(drift)<.002,drift
    with open(out,'wb') as f:a.tofile(f)
    print('CONFORMAL_CANDIDATE_SHA256',sha(out),flush=True)

if __name__=='__main__':
    if sys.argv[1]=='--selftest':selftest()
    else:apply(*sys.argv[1:])
