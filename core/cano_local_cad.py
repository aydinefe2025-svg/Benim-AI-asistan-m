"""Deterministic, bounded millimetre box export; no external CAD execution."""
import math
import struct


def export_box_stl(x,y,z):
    dimensions=(x,y,z)
    if any(type(v) not in (int,float) or not 0.001<=v<=10000 or not math.isfinite(v) for v in dimensions):
        raise ValueError("Dimensions must be finite millimetres in [0.001, 10000]")
    # Positive signed volume and outward normals, two triangles per face.
    v=((0,0,0),(x,0,0),(x,y,0),(0,y,0),(0,0,z),(x,0,z),(x,y,z),(0,y,z))
    faces=(((0,3,2,1),(0,0,-1)),((4,5,6,7),(0,0,1)),
           ((0,1,5,4),(0,-1,0)),((1,2,6,5),(1,0,0)),
           ((2,3,7,6),(0,1,0)),((3,0,4,7),(-1,0,0)))
    out=bytearray(b"CANO binary STL; dimensions in mm".ljust(80,b"\0"))
    out+=struct.pack("<I",12)
    for (a,b,c,d),normal in faces:
        for i,j,k in ((a,b,c),(a,c,d)):
            out+=struct.pack("<12fH",*normal,*v[i],*v[j],*v[k],0)
    return bytes(out)
