#!/usr/bin/env python3
"""Independent ADM/RNSID primitive and integral audit for J0740.

The native sampler stores 65^3 vertices followed by 64^3 cell centers, each
field in its own contiguous block. This audit uses the documented HydroBase
contravariant Eulerian velocity and Lorentz-factor slots; it does not change
any data or acceptance threshold.
"""
import hashlib, json, math, pathlib, sys
import numpy as np

NVERT=65**3
NCELL=64**3
N=NVERT+NCELL
NFIELDS=23
DX=0.75

def read(path):
    raw=pathlib.Path(path).read_bytes()
    assert len(raw)==NFIELDS*N*8,(len(raw),NFIELDS*N*8)
    a=np.frombuffer(raw,dtype='<f8').reshape(NFIELDS,N).copy()
    assert np.isfinite(a).all()
    return a,hashlib.sha256(raw).hexdigest()

def moments(a):
    # The sampler's second block is ordered z,y,x, with x contiguous fastest.
    q=a[:,NVERT:].reshape(NFIELDS,64,64,64)
    gxx,gxy,gxz,gyy,gyz,gzz=q[0:6]
    vx,vy,vz=q[19:22]
    rho,eps,p=q[16:19]
    Wstored=q[22]
    det=gxx*(gyy*gzz-gyz*gyz)-gxy*(gxy*gzz-gxz*gyz)+gxz*(gxy*gyz-gxz*gyy)
    minor2=gxx*gyy-gxy*gxy
    assert np.all(gxx>0) and np.all(minor2>0) and np.all(det>0)
    v2=(gxx*vx*vx+gyy*vy*vy+gzz*vz*vz+
        2*gxy*vx*vy+2*gxz*vx*vz+2*gyz*vy*vz)
    assert np.all(v2>=-1e-12) and np.all(v2<1),(float(v2.min()),float(v2.max()))
    W=1/np.sqrt(1-v2)
    c=np.arange(64)*DX-23.625
    z,y,x=np.meshgrid(c,c,c,indexing='ij')
    dv=np.sqrt(det)*DX**3
    M0=float(np.sum(rho*W*dv,dtype=np.float64))
    h=1+eps+p/np.maximum(rho,np.finfo(float).tiny)
    vxlo=gxx*vx+gxy*vy+gxz*vz
    vylo=gxy*vx+gyy*vy+gyz*vz
    Jz=float(np.sum(rho*h*W*W*(x*vylo-y*vxlo)*dv,dtype=np.float64))
    mask=rho>max(float(rho.max())*1e-6,0)
    wrel=np.abs(W-Wstored)/np.maximum(np.abs(Wstored),1e-300)
    radius=np.hypot(x,y)
    vnorm=np.sqrt(np.maximum(v2,0))
    radial=x*vx+y*vy
    denom=float(np.sqrt(np.sum((radius*vnorm)**2*mask)))
    tangential=float(np.sqrt(np.sum(radial**2*mask))/denom) if denom else None
    return {
      'M0_baryon_geometric_units':M0,'Jz_geometric_units':Jz,
      'W_velocity_metric_max_relative_difference':float(wrel.max()),
      'W_velocity_metric_p99_relative_difference':float(np.quantile(wrel,.99)),
      'W_stored_min_max':[float(Wstored.min()),float(Wstored.max())],
      'v2_min_max':[float(v2.min()),float(v2.max())],
      'rho_positive_cell_count':int(np.count_nonzero(rho>0)),
      'axisymmetric_tangential_velocity_RMS_fraction':tangential,
    }

def support_stats(a, fraction):
    q=a[:,NVERT:].reshape(NFIELDS,64,64,64)
    gxx,gxy,gxz,gyy,gyz,gzz=q[0:6]
    vx,vy,vz=q[19:22]
    rho,eps,p=q[16:19]
    det=gxx*(gyy*gzz-gyz*gyz)-gxy*(gxy*gzz-gxz*gyz)+gxz*(gxy*gyz-gxz*gyy)
    v2=(gxx*vx*vx+gyy*vy*vy+gzz*vz*vz+2*gxy*vx*vy+2*gxz*vx*vz+2*gyz*vy*vz)
    W=1/np.sqrt(1-v2)
    c=np.arange(64)*DX-23.625
    z,y,x=np.meshgrid(c,c,c,indexing='ij')
    dv=np.sqrt(det)*DX**3
    threshold=float(rho.max())*fraction
    mask=(rho>threshold) if fraction else (rho>0)
    h=1+eps+p/np.maximum(rho,np.finfo(float).tiny)
    vxlo=gxx*vx+gxy*vy+gxz*vz
    vylo=gxy*vx+gyy*vy+gyz*vz
    m0=float(np.sum((rho*W*dv)[mask],dtype=np.longdouble))
    jz=float(np.sum((rho*h*W*W*(x*vylo-y*vxlo)*dv)[mask],dtype=np.longdouble))
    return {'fraction_of_rho_max':fraction,'threshold':threshold,'cells':int(mask.sum()),
            'M0':m0,'Jz':jz}

def support_sweep(a0,a1):
    rho=a0[16,NVERT:]
    positive=rho[rho>0]
    vals,counts=np.unique(positive,return_counts=True)
    mode_i=int(np.argmax(counts))
    rho_max=float(positive.max())
    rho_mode=float(vals[mode_i])
    base=moments(a0)
    full=support_stats(a0,0.0)
    assert abs(full['M0']/base['M0_baryon_geometric_units']-1)<1e-12
    assert abs(full['Jz']/base['Jz_geometric_units']-1)<1e-12, (full['Jz'],base['Jz_geometric_units'])
    fractions=sorted(set([0.0,1e-7,1e-6,1e-5,1e-4,1e-3,
                          rho_mode/rho_max*0.99,rho_mode/rho_max*1.01]))
    rows=[]
    for f in fractions:
        before=support_stats(a0,f);after=support_stats(a1,f)
        rows.append({'before':before,'after':after,
                     'relative_change':{
                       'M0':abs(after['M0']/before['M0']-1) if before['M0'] else None,
                       'Jz':abs(after['Jz']/before['Jz']-1) if before['Jz'] else None}})
    return {'rho_positive_min':float(positive.min()),'rho_positive_max':rho_max,
            'rho_most_frequent_value':rho_mode,'rho_most_frequent_count':int(counts[mode_i]),
            'rho_quantiles':{str(q):float(np.quantile(positive,q)) for q in (0,.001,.01,.1,.5,.9,.99,1)},
            'interpretation':'diagnostic-only support sweep; no acceptance threshold or data changed',
            'rows':rows}

def run(data_path,factor_path):
    a,data_sha=read(data_path)
    before=moments(a)
    factor=pathlib.Path(factor_path).read_bytes()
    assert len(factor)==(65**3+64**3)*8
    r=np.frombuffer(factor,dtype='<f8')
    assert np.isfinite(r).all() and np.all(r>0)
    # Independent application of the published conformal-to-ADM scaling.
    a2=a.copy()
    for k in range(12):
        a2[k]*=(1/r if k<6 else np.sqrt(r))
    after=moments(a2)
    return {
      'status':'AUDIT_ONLY_NO_DATA_MUTATION',
      'data_sha256':data_sha,'factor_sha256':hashlib.sha256(factor).hexdigest(),
      'layout':{'fields':NFIELDS,'vertices':NVERT,'cell_centers':NCELL,'dx_km':DX,
                'velocity_slots':[19,20,21],'stored_lorentz_slot':22,
                'coordinate_order':'z,y,x with x contiguous'},
      'before':before,'after':after,
      'matter_support_sweep':support_sweep(a,a2),
      'relative_change':{
        'M0':abs(after['M0_baryon_geometric_units']/before['M0_baryon_geometric_units']-1),
        'Jz':abs(after['Jz_geometric_units']/before['Jz_geometric_units']-1)},
      'physical_candidate_accepted':False,
    }

if __name__=='__main__':
    assert len(sys.argv)==3
    result=run(*sys.argv[1:])
    print(json.dumps(result,indent=2,sort_keys=True,allow_nan=False))
