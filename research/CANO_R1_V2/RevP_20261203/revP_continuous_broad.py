from __future__ import annotations
import math
import numpy as np
from revP_continuous import rotate_box,rotation,radial_bound,box_sq,NUMERIC_GUARD_MM

def continuum_box_gate(mesh_a,mesh_b,axis,pivot,lo_deg,hi_deg,max_depth=13,max_boxes=5000):
    pivot=np.asarray(pivot,dtype=float)
    alo,ahi=mesh_a.bounds;blo,bhi=mesh_b.bounds
    radius=radial_bound(blo,bhi,pivot,axis)
    stack=[(math.radians(lo_deg),math.radians(hi_deg),0)]
    seen=0;cleared=0;unknown=[]
    while stack:
        x,y,d=stack.pop();seen+=1
        if seen>max_boxes:
            unknown.append(['budget',x,y]);break
        mid=(x+y)/2;delta=(y-x)/2
        p,q=rotate_box(blo,bhi,pivot,rotation(axis,mid))
        movement=radius*delta
        if axis==0:p[:2]-=movement;q[:2]+=movement
        else:p[[0,2]]-=movement;q[[0,2]]+=movement
        if box_sq(alo,ahi,p,q)>NUMERIC_GUARD_MM**2:
            cleared+=1;continue
        if d>=max_depth:
            unknown.append(['possible',x,y]);continue
        stack.extend([(mid,y,d+1),(x,mid,d+1)])
    return {'certified_aabb_separated':not unknown,'checked_intervals':seen,'unresolved_count':len(unknown),
            'example_unresolved_deg':[math.degrees(z) for z in unknown[0][1:]] if unknown else None}