"""Bounded analytic CAD primitives, optional trusted CadQuery solid engine."""
import math
from pathlib import Path
from tempfile import TemporaryDirectory


def validate_solid(kind,params):
    arities={"box":3,"tube":3,"cylinder":2,"sphere":1,"cone":2,"frustum":3}
    if type(kind) is not str or kind not in arities or type(params) not in (list,tuple) or len(params)!=arities[kind]:
        raise ValueError("Unsupported solid or parameter count")
    if any(type(v) not in (int,float) or not math.isfinite(v) or not .001<=v<=10000 for v in params):
        raise ValueError("Dimensions must be bounded finite millimetres")
    a=params[0]
    if kind=="box":
        volume=a*params[1]*params[2]
    elif kind=="tube":
        b,c=params[1:]
        if a-b<.001:
            raise ValueError("Minimum radial wall 0.001 mm")
        volume=math.pi*(a-b)*(a+b)*c
    elif kind=="cylinder":
        volume=math.pi*a*a*params[1]
    elif kind=="sphere":
        volume=4*math.pi*a**3/3
    elif kind=="cone":
        volume=math.pi*a*a*params[1]/3
    else:
        b,c=params[1:]
        if a-b<.001:
            raise ValueError("Minimum radius difference 0.001 mm")
        volume=math.pi*c*(a*a+a*b+b*b)/3
    return {"kind":kind,"dimensions_mm":list(params),"volume_mm3":volume,
            "manufacturing_certified":False}


def export_step(kind,params):
    expected=validate_solid(kind,params)
    p=expected["dimensions_mm"]
    import cadquery as cq
    if kind=="box":
        shape=cq.Workplane("XY").box(*p,centered=(False,False,False))
    elif kind=="tube":
        shape=cq.Workplane("XY").circle(p[0]).circle(p[1]).extrude(p[2])
    else:
        if kind=="cylinder":
            solid=cq.Solid.makeCylinder(*p)
        elif kind=="sphere":
            solid=cq.Solid.makeSphere(p[0],angleDegrees1=-90,angleDegrees2=90)
        elif kind=="cone":
            solid=cq.Solid.makeCone(p[0],0,p[1])
        else:
            solid=cq.Solid.makeCone(*p)
        shape=cq.Workplane("XY").newObject([solid])
    solids=shape.solids().vals()
    if len(solids)!=1 or not solids[0].isValid():
        raise ValueError("CAD solid invalid")
    if not math.isclose(solids[0].Volume(),expected["volume_mm3"],rel_tol=1e-7,abs_tol=1e-12):
        raise ValueError("CAD volume mismatch")
    with TemporaryDirectory(prefix="cano-step-") as tmp:
        path=Path(tmp)/"solid.step"
        cq.exporters.export(shape,str(path),exportType="STEP")
        if not path.is_file() or not 1<=path.stat().st_size<=2_000_000:
            raise ValueError("STEP export size invalid")
        raw=path.read_bytes()
        if not raw.startswith(b"ISO-10303-21;") or not raw.rstrip().endswith(b"END-ISO-10303-21;"):
            raise ValueError("STEP container invalid")
        restored=cq.importers.importStep(str(path)).solids().vals()
        if len(restored)!=1 or not restored[0].isValid() or not math.isclose(restored[0].Volume(),expected["volume_mm3"],rel_tol=1e-7,abs_tol=1e-12):
            raise ValueError("STEP readback mismatch")
        return raw
