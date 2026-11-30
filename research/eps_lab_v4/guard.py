import numpy as np

def classify(target,reference,expected_target,expected_reference):
    a,b,c,d=(np.asarray(x,dtype=float) for x in (target,reference,expected_target,expected_reference))
    if any(x.shape!=(2,) or not np.isfinite(x).all() for x in (a,b,c,d)) or np.any(a<0) or np.any(b<0) or np.any(c<=0) or np.any(d<=0):return 'UNAVAILABLE'
    t=bool(np.max(a/c)<.9);r=bool(np.max(b/d)<.9)
    return 'BOTH_LOW' if t and r else 'TARGET_LOW' if t else 'REFERENCE_LOW' if r else 'NORMAL'
