"""Independent, fail-closed point-in-closed-mesh screening without rtree.

Purpose: avoid confusing 'disjoint triangle surfaces' with 'disjoint solid volumes'.
Uses oriented triangle solid angles; geometrically ambiguous queries are UNKNOWN.
The result is CONDITIONAL on simple, watertight, non-self-intersecting solids.
"""
from __future__ import annotations
import math
import numpy as np
from numba import njit

@njit(cache=False)
def _winding_one(faces: np.ndarray, pt: np.ndarray):
    total = 0.0
    for tri in faces:
        a=tri[0]-pt; b=tri[1]-pt; c=tri[2]-pt
        la=math.sqrt(np.dot(a,a));lb=math.sqrt(np.dot(b,b));lc=math.sqrt(np.dot(c,c))
        if min(la,lb,lc)<1e-10:
            return float('nan')
        det=np.dot(a,np.cross(b,c))
        den=la*lb*lc + np.dot(a,b)*lc + np.dot(b,c)*la + np.dot(c,a)*lb
        total += 2.0*math.atan2(det,den)
    return total / (4.0 * math.pi)

def occupancy(mesh, point, tol=1e-3):
    if not mesh.is_watertight or not mesh.is_winding_consistent or not mesh.is_volume:
        return 'UNKNOWN'
    p=np.asarray(point,dtype=float)
    if p.shape!=(3,) or not np.isfinite(p).all():return 'UNKNOWN'
    w=_winding_one(np.ascontiguousarray(mesh.triangles,dtype=float),p)
    if not np.isfinite(w):return 'UNKNOWN'
    if abs(w-1.)<tol:return 'INSIDE'
    if abs(w)<tol:return 'OUTSIDE'
    return 'UNKNOWN'

def solid_pair_midpoint_test(mesh_a,mesh_b):
    """If boundaries never touch, nonoverlap at one midpoint prevents all-arc containment.

    Assumes each mesh is a valid closed embedded surface, split into components.
    Returns UNKNOWN, not PASS, on invalid topology, inconsistent point samples,
    or missing evidence. Results are about the source-model solids only.
    """
    if not (mesh_a.is_volume and mesh_b.is_volume):
        return {'status':'UNKNOWN','reason':'invalid volume or topology'}
    # Must check representative vertex of every connected shell of both parts.
    checks=[]
    for src,other,label in ((mesh_a,mesh_b,'A_IN_B'),(mesh_b,mesh_a,'B_IN_A')):
        try: components=src.split(only_watertight=True)
        except Exception: return {'status':'UNKNOWN','reason':'split failed'}
        if not components:return {'status':'UNKNOWN','reason':'empty component list'}
        for ix,component in enumerate(components):
            points=component.vertices
            # Three distinct vertices are extra consistency controls near a boundary.
            ids=np.unique(np.array([0,len(points)//2,len(points)-1],int))
            outcomes=[occupancy(other,points[int(k)]) for k in ids]
            checks.append({'kind':label,'component':ix,'outcomes':outcomes})
            if 'UNKNOWN' in outcomes:return {'status':'UNKNOWN','reason':'ambiguous winding','checks':checks}
            if 'INSIDE' in outcomes:return {'status':'NESTED_OR_INTERSECTING','reason':'vertex inside other solid','checks':checks}
    return {'status':'NO_NESTING_AT_REFERENCE_POSE','checks':checks,
            'qualification':'requires independently established boundary nonintersection over whole arc'}