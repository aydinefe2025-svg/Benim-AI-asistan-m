"""Bounded analytic CAD primitives, optional trusted CadQuery solid engine."""
import math
from pathlib import Path
from tempfile import TemporaryDirectory


def validate_solid(kind,params):
    if type(kind) is not str or kind not in ("box","tube") or type(params) not in (list,tuple) or len(params)!=3:
        raise ValueError("Unsupported solid or parameter count")
    if any(type(v) not in (int,float) or not math.isfinite(v) or not .001<=v<=10000 for v in params):
        raise ValueError("Dimensions must be bounded finite millimetres")
    a,b,c=params
    if kind=="tube" and a-b<.001:
        raise ValueError("Minimum radial wall 0.001 mm")
    volume=a*b*c if kind=="box" else math.pi*(a-b)*(a+b)*c
    return {"kind":kind,"dimensions_mm":list(params),"volume_mm3":volume,
            "manufacturing_certified":False}


def export_step(kind,params):
    expected=validate_solid(kind,params)
    a,b,c=expected["dimensions_mm"]
    import cadquery as cq
    shape=(cq.Workplane("XY").box(a,b,c,centered=(False,False,False)) if kind=="box"
           else cq.Workplane("XY").circle(a).circle(b).extrude(c))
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
