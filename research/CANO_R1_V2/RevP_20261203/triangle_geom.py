import numpy as np
from numba import njit

@njit(cache=True)
def dot(a,b):
    return a[0]*b[0]+a[1]*b[1]+a[2]*b[2]

@njit(cache=True)
def point_triangle_sq(p,t):
    # Ericson, Real-Time Collision Detection - point to triangle closest point
    a,b,c=t[0],t[1],t[2]
    ab=b-a;ac=c-a;ap=p-a
    d1=dot(ab,ap);d2=dot(ac,ap)
    if d1<=0. and d2<=0.:return dot(ap,ap)
    bp=p-b;d3=dot(ab,bp);d4=dot(ac,bp)
    if d3>=0. and d4<=d3:return dot(bp,bp)
    vc=d1*d4-d3*d2
    if vc<=0. and d1>=0. and d3<=0.:
        v=d1/(d1-d3);diff=p-(a+v*ab);return dot(diff,diff)
    cp=p-c;d5=dot(ab,cp);d6=dot(ac,cp)
    if d6>=0. and d5<=d6:return dot(cp,cp)
    vb=d5*d2-d1*d6
    if vb<=0. and d2>=0. and d6<=0.:
        w=d2/(d2-d6);diff=p-(a+w*ac);return dot(diff,diff)
    va=d3*d6-d5*d4
    if va<=0. and (d4-d3)>=0. and (d5-d6)>=0.:
        w=(d4-d3)/((d4-d3)+(d5-d6));diff=p-(b+w*(c-b));return dot(diff,diff)
    den=va+vb+vc
    if den<1.e-24:
        r=1.e100
        for k in range(3):
            e=t[(k+1)%3]-t[k];q=p-t[k];x=dot(e,e)
            v=max(0.,min(1.,dot(q,e)/x)) if x>1e-24 else 0.
            dv=p-(t[k]+v*e);r=min(r,dot(dv,dv))
        return r
    v=vb/den;w=vc/den;diff=p-(a+ab*v+ac*w);return dot(diff,diff)

@njit(cache=True)
def segment_segment_sq(p1,q1,p2,q2):
    # Ericson segment-segment closest point
    d1=q1-p1;d2=q2-p2;r=p1-p2
    a=dot(d1,d1);e=dot(d2,d2);f=dot(d2,r)
    if a<=1.e-24 and e<=1.e-24:return dot(r,r)
    if a<=1.e-24:
        s=0.;t=max(0.,min(1.,f/e))
    else:
        c=dot(d1,r)
        if e<=1.e-24:
            t=0.;s=max(0.,min(1.,-c/a))
        else:
            b=dot(d1,d2);den=a*e-b*b
            s=max(0.,min(1.,(b*f-c*e)/den)) if den>1.e-24 else 0.
            t=(b*s+f)/e
            if t<0.:
                t=0.;s=max(0.,min(1.,-c/a))
            elif t>1.:
                t=1.;s=max(0.,min(1.,(b-c)/a))
    dp=(p1+s*d1)-(p2+t*d2)
    return dot(dp,dp)

@njit(cache=True)
def segment_hits_triangle(p,q,t):
    # Moller-Trumbore segment intersection; non-coplanar triangles.
    ab=t[1]-t[0];ac=t[2]-t[0];direction=q-p
    h=np.cross(direction,ac);det=dot(ab,h)
    if abs(det)<1e-13:return False
    inv=1./det;s=p-t[0];u=inv*dot(s,h)
    if u<-1e-12 or u>1+1e-12:return False
    tvec=np.cross(s,ab);v=inv*dot(direction,tvec)
    if v<-1e-12 or u+v>1+1e-12:return False
    f=inv*dot(ac,tvec)
    return -1e-12<=f<=1+1e-12

@njit(cache=True)
def tri_tri_sq(a,b):
    for k in range(3):
        if segment_hits_triangle(a[k],a[(k+1)%3],b):return 0.
        if segment_hits_triangle(b[k],b[(k+1)%3],a):return 0.
    d=1e100
    for i in range(3):
        d=min(d,point_triangle_sq(a[i],b),point_triangle_sq(b[i],a))
    for i in range(3):
        for j in range(3):
            d=min(d,segment_segment_sq(a[i],a[(i+1)%3],b[j],b[(j+1)%3]))
    return d