"""Normal-reference calibration; no changes to the fixed-threshold baseline."""
import numpy as np

def valid(g,p,q):
    return np.isfinite(g)&np.isfinite(p)&np.isfinite(q)&(g>=200)&(g<=1400)&(p>=0)&(q>=0)

def fit(g,p,q):
    b={}
    for lo in range(200,1401,100):
        idx=np.flatnonzero(valid(g,p,q)&(g>=lo)&(g<lo+100))
        ref,cal=np.split(idx,[len(idx)//2])
        ref=ref[(p[ref]>0)&(q[ref]>0)]
        if len(ref)<100 or len(cal)<100: continue
        a=float(np.median(p[ref]/g[ref])); c=float(np.median(q[ref]/g[ref]))
        if not (np.isfinite(a) and np.isfinite(c) and a>0 and c>0): continue
        score=np.maximum(p[cal]/g[cal]/a,q[cal]/g[cal]/c)
        threshold=min(.90,float(np.quantile(score,.01,method='lower')))
        b[lo]=(a,c,threshold,len(ref),len(cal))
    return b

def predict(b,g,p,q):
    result=np.full(len(g),'UNAVAILABLE',dtype='<U13')
    for lo,(a,c,t,_,__) in b.items():
        m=valid(g,p,q)&(g>=lo)&(g<lo+100)
        result[m]='NO_COMMON_LOW'
        result[m&(p<t*a*g)&(q<t*c*g)]='COMMON_LOW'
    return result
