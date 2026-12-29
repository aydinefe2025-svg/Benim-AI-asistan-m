"""Continuous reconstructed fluid trajectories, not native particle tracking."""
import pathlib,sys,json,math,re,zipfile
import numpy as np,h5py
from scipy.interpolate import RegularGridInterpolator
FIELDS={'rho','alp','betax','betay','betaz','vel[0]','vel[1]','vel[2]'}
def integrate(snap,seed,step):
    x=np.r_[np.asarray(seed,float),0.]
    minrho=float('inf');track=[x.tolist()]
    for (t0,u0,r0),(t1,u1,r1) in zip(snap[:-1],snap[1:]):
        def rhs(t,y):
            nonlocal minrho
            pt=np.array([abs(y[2]),y[1],y[0]])
            f=(t-t0)/(t1-t0)
            v=((1-f)*u0(pt)+f*u1(pt)).reshape(3)
            minrho=min(minrho,float(((1-f)*r0(pt)+f*r1(pt)).item()))
            if y[2]<0:v[2]*=-1
            if abs(y[2])<1e-12:v[2]=0.
            r2=y[0]**2+y[1]**2
            if r2<1e-8:raise ValueError('azimuth undefined near axis')
            return np.r_[v,(y[0]*v[1]-y[1]*v[0])/r2]
        t=t0
        while t<t1-1e-11:
            d=min(step,t1-t)
            a=rhs(t,x);b=rhs(t+d/2,x+d*a/2);c=rhs(t+d/2,x+d*b/2);e=rhs(t+d,x+d*c)
            x+=d*(a+2*b+2*c+e)/6;t+=d
        track.append(x.tolist())
    return {'angle_degrees':float(np.degrees(x[3])),'last_position':x[:3].tolist(),'min_rho':minrho,'all_sampled_rhs_in_fluid':minrho>1e-8,'track':track}
def controls():
    u=lambda pt:np.array([-.1*pt[1],.1*pt[2],0.])
    rho=lambda pt:np.array([1.])
    a=integrate([(0,u,rho),(30,u,rho),(70,u,rho)],[2,0,1],.1)
    assert abs(a['angle_degrees']-math.degrees(7))<1e-6
    assert np.linalg.norm(np.asarray(a['last_position'])-[2*np.cos(7),2*np.sin(7),1])<1e-7
    b=integrate([(0,u,lambda pt:np.array([1e-12])),(1,u,lambda pt:np.array([1e-12]))],[2,0,0],.1)
    assert not b['all_sampled_rhs_in_fluid']
    print('CONTINUOUS_TRACER_CONTROLS_PASS',flush=True)
def extract(stage):
    with zipfile.ZipFile('source.zip') as z:
        paths=[n for n in z.namelist() if n.endswith('.xyz.h5') and pathlib.PurePosixPath(n).name.removesuffix('.xyz.h5') in FIELDS]
        assert len(paths)==len(FIELDS)
        meta={}
        for n in paths:
            field=pathlib.PurePosixPath(n).name.removesuffix('.xyz.h5')
            with z.open(n) as stream,open('field.h5','wb') as f:
                import shutil;shutil.copyfileobj(stream,f,1024*1024)
            with h5py.File('field.h5','r') as h:
                def visit(k,o):
                    if not isinstance(o,h5py.Dataset) or o.ndim!=3 or not re.search(r'\btl=0\b',k) or not re.search(r'\brl=2\b',k):return
                    m=re.search(r'\bit=(\d+)',k);assert m
                    it=int(m[1])
                    if it%16384:return
                    key=(it,field);assert key not in meta
                    meta[key]=(o[...],np.asarray(o.attrs['origin']),np.asarray(o.attrs['delta']))
                h.visititems(visit)
            pathlib.Path('field.h5').unlink()
    times=sorted({t for t,f in meta})
    start,end={1:(0,100352),2:(100352,200192),3:(200192,300544),4:(300544,400384)}[stage]
    assert times==list(range(((start+16383)//16384)*16384,end+1,16384)),times
    for it in times:
        rho,o,h=meta[it,'rho'];assert np.allclose(h,.75)
        assert all(a.shape==rho.shape and np.array_equal(oo,o) and np.array_equal(hh,h) and np.isfinite(a).all() for (t,f),(a,oo,hh) in meta.items() if t==it)
        assert all((it,f) in meta for f in FIELDS)
        x,y,z=[o[i]+h[i]*np.arange(rho.shape[2-i]) for i in range(3)]
        iz=np.flatnonzero(z>=-1e-10)[0];assert abs(z[iz])<1e-10
        for trim in (3,4):
            sl=(slice(iz,-trim),slice(trim,-trim),slice(trim,-trim))
            vel=np.stack([meta[it,'alp'][0][sl]*meta[it,'vel[%d]'%i][0][sl]-meta[it,'beta'+a][0][sl] for i,a in enumerate('xyz')],axis=-1)
            np.savez_compressed('evidence/snapshot_%d_%d.npz'%(it,trim),x=x[trim:-trim],y=y[trim:-trim],z=z[iz:-trim],vel=vel,rho=rho[sl])
    print('TRACER_STAGE',stage,times,flush=True)
def main():
    controls()
    if sys.argv[1:]==['--preflight']:return
    if sys.argv[1]=='extract':extract(int(sys.argv[2]));return
    assert sys.argv[1:]==['analyze']
    snapshots={}
    for trim in (3,4):
        seq=[]
        for it in range(0,393217,16384):
            with np.load('evidence/snapshot_%d_%d.npz'%(it,trim)) as a:
                coord=tuple(a[k] for k in ('z','y','x'))
                seq.append((it*.75/512,RegularGridInterpolator(coord,a['vel'],bounds_error=True),RegularGridInterpolator(coord,a['rho'],bounds_error=True)))
        assert len(seq)==25 and seq[-1][0]==576.
        snapshots[trim]=seq
    rows=[]
    for radius in (2.,3.,4.):
        for z in (0.,1.):
            for phi in (0.,math.pi/2):
                seed=[radius*math.cos(phi),radius*math.sin(phi),z]
                try:
                    a=integrate(snapshots[3],seed,.5);b=integrate(snapshots[3],seed,.25);c=integrate(snapshots[3][::2],seed,.25);d=integrate(snapshots[4],seed,.25)
                    rows.append({'seed':seed,'full':b,'step_angle_difference':abs(a['angle_degrees']-b['angle_degrees']),'temporal_angle_difference':abs(c['angle_degrees']-b['angle_degrees']),'trim_angle_difference':abs(d['angle_degrees']-b['angle_degrees']),'all_variants_in_fluid':all(v['all_sampled_rhs_in_fluid'] for v in (a,b,c,d))})
                except ValueError as e:rows.append({'seed':seed,'failure':str(e)})
    result={'scope':'continuous Eulerian reconstruction across all four stage archives, t0–576; no native particles or exact full-turn certification','rows':rows,'physical_stability_certified':False}
    pathlib.Path('evidence/continuous_tracer.json').write_text(json.dumps(result,indent=2,allow_nan=False))
    print('CONTINUOUS_TRACER_RESULT',json.dumps(result,allow_nan=False),flush=True)
if __name__=='__main__':main()
