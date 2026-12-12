import numpy as np
import json, re, sys, zipfile

def unique_grid(a,n,lo,dx,nv):
    if a.ndim!=2 or a.shape[1]!=11+nv or not np.all(a[:,2:4]==0):
        raise ValueError('unexpected old-format single-level TSV layout')
    q=np.rint((a[:,8:11]-lo)/dx).astype(int)
    if not np.allclose(a[:,8:11],lo+dx*q,atol=1e-10,rtol=0):
        raise ValueError('off-grid coordinates')
    depth=np.empty(len(a),dtype=int)
    for c in np.unique(a[:,4]):
        ix=np.flatnonzero(a[:,4]==c); b=q[ix]
        depth[ix]=np.minimum(b-b.min(axis=0),b.max(axis=0)-b).min(axis=1)
    ok=((q>=0)&(q<n)).all(axis=1)
    q=q[ok]; d=depth[ok]; v=a[ok,11:]; comp=a[ok,4]
    key=np.ravel_multi_index(q.T,(n,n,n)); order=np.lexsort((comp,-d,key))
    k=key[order]; first=np.r_[True,k[1:]!=k[:-1]]; selected=order[first]
    if len(selected)!=n**3 or not np.array_equal(key[selected],np.arange(n**3)):
        raise ValueError('incomplete physical grid')
    values=v[selected]
    if not np.isfinite(values).all():raise ValueError('nonfinite selected points')
    same_depth=d==d[selected][key]
    if not np.isfinite(v[same_depth]).all():raise ValueError('nonfinite equal-depth copy')
    disagreement=float(np.max(np.abs(v[same_depth]-values[key[same_depth]])))
    if disagreement>1e-12:raise ValueError(f'ambiguous equal-depth copy: {disagreement}')
    return values.reshape(n,n,n,nv),{'physical_points':len(selected),'rows':len(a),'in_domain_duplicates':int(ok.sum()-len(selected)),'equal_depth_disagreement':disagreement,'ownership':'maximum distance from component extent; tie checked'}

def partition(rho,width):
    if not np.isfinite(rho).all() or rho.max()<=0:raise ValueError('invalid density')
    q=np.indices(rho.shape); edge=np.minimum(q,np.array(rho.shape)[:,None,None,None]-1-q).min(axis=0)<width
    return np.where(edge,0,np.where(rho>=rho.max()*.5,1,np.where(rho>=rho.max()*.01,2,3)))

def load(z,group,it,n,lo,nv):
    pat=re.compile(r'^'+re.escape(group)+r'\.it0*'+str(it)+r'\.p\d+\.tsv$',re.I)
    names=[s for s in z.namelist() if pat.fullmatch(s.rsplit('/',1)[-1]) and '/norms/' not in s]
    if not names:raise ValueError(f'no matching full TSV for {group} iteration {it}')
    rows=[]
    for name in names:
        with z.open(name) as f: a=np.loadtxt(f,ndmin=2)
        if not np.all(a[:,0]==it):raise ValueError('iteration mismatch')
        rows.append(a)
    v,meta=unique_grid(np.concatenate(rows),n,lo,.75,nv)
    meta['members']=names
    return v,meta

def main(path,arm,final):
    with zipfile.ZipFile(path) as z:
        r,rm=load(z,'hydrobasex-rho',0,64,-23.625,1)
        m0,a=load(z,'z4c-mtc',0,65,-24.,3)
        m1,b=load(z,'z4c-mtc',final,65,-24.,3)
        p=np.pad(r[...,0],1,mode='edge')
        rho=sum(p[i:i+65,j:j+65,k:k+65] for i in (0,1) for j in (0,1) for k in (0,1))/8
        mask=partition(rho,3)
        s0=(m0*m0).sum(axis=-1);s1=(m1*m1).sum(axis=-1);diff=((m1-m0)**2).sum(axis=-1)
        reg={}
        for i,name in enumerate(('outer_three_vertex_layers','density_core_proxy','density_envelope_proxy','low_density_interior')):
            k=mask==i;reg[name]={'points':int(k.sum()),'initial_squared_sum':float(s0[k].sum()),'final_squared_sum':float(s1[k].sum()),'change_squared_sum':float((s1[k]-s0[k]).sum()),'increment_squared_sum':float(diff[k].sum()),'final_share':float(s1[k].sum()/s1.sum())}
        j=np.unravel_index(np.argmax(s1),s1.shape)
        out={'arm':arm,'final_iteration':final,'grid':{'rho':rm,'m0':a,'m1':b},'regions':reg,'max_final_vector_xyz':[-24+.75*i for i in j],'max_final_vector':float(np.sqrt(s1[j])),'initial_component_rms':np.sqrt((m0*m0).mean(axis=(0,1,2))).tolist(),'final_component_rms':np.sqrt((m1*m1).mean(axis=(0,1,2))).tolist(),'physical_stability_certified':False,'scope':'spatial localization, not causal source-term or convergence proof'}
        print(json.dumps(out,indent=2,allow_nan=False))
if __name__=='__main__':main(sys.argv[1],sys.argv[2],int(sys.argv[3]))
