#!/usr/bin/env python3
"""Audit what the archived RK-stage trace does and does not measure.

The archived stage_trace.tsv contains 4th-order axial stencils for the BSSN
metric, trace-free curvature, trace K, and selected RHS arrays.  The original
analyzer evaluated only the coordinate partial divergence of the mixed
curvature.  This script independently reproduces that value and calculates
the explicitly omitted -partial_i K term.  It deliberately does not label
the result as the full momentum constraint: Christoffel terms, conformal
factor gradients, and -8*pi*S_i matter momentum were not recorded in the
source trace and therefore cannot be reconstructed from this artifact.

Usage: python research/j0740_constraint_trace_audit.py baseline.zip corrected.zip
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import sys
import zipfile

import numpy as np


EXPECTED = {
    "baseline": "65424a78f0317383915fa287153efd222e47f4f1121fd76e61d6bba06980f946",
    "corrected": "ba526d5dc3315c24a508d0c426e1bb814bb13c523503b65749f36d6aa7fd7943",
}
WEIGHTS = np.array([1.0, -8.0, 0.0, 8.0, -1.0]) / 12.0
COMPONENTS = ((0, 0), (0, 1), (0, 2), (1, 1), (1, 2), (2, 2))


def tensor(packed: np.ndarray) -> np.ndarray:
    out = np.empty(packed.shape[:-1] + (3, 3), dtype=np.float64)
    for n, (i, j) in enumerate(COMPONENTS):
        out[..., i, j] = packed[..., n]
        out[..., j, i] = packed[..., n]
    return out


def load(path: pathlib.Path, label: str) -> tuple[dict, str]:
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest != EXPECTED[label]:
        raise ValueError(f"{label} ZIP SHA-256 mismatch: {digest}")
    with zipfile.ZipFile(path) as archive:
        names = [n for n in archive.namelist() if pathlib.PurePosixPath(n).name == "stage_trace.tsv"]
        if len(names) != 1:
            raise ValueError(f"expected one stage_trace.tsv in {path}, found {names}")
        lines = archive.read(names[0]).decode().splitlines()
    events = {}
    if len(lines) % 15:
        raise ValueError(f"trace row count is not divisible by 15: {len(lines)}")
    for start in range(0, len(lines), 15):
        rows = [line.split("\t") for line in lines[start : start + 15]]
        if any(len(row) != 33 for row in rows):
            raise ValueError("unexpected trace row width")
        key = tuple(rows[0][:4])
        if any(tuple(row[:4]) != key for row in rows):
            raise ValueError(f"mixed event rows: {key}")
        stencil_order = [(int(row[4]), int(row[5])) for row in rows]
        if stencil_order != [(axis, offset) for axis in range(3) for offset in range(-2, 3)]:
            raise ValueError(f"bad stencil order: {key}")
        h = np.array([float(row[6]) for row in rows]).reshape(3, 5)
        values = np.array([[float(v) for v in row[7:]] for row in rows]).reshape(3, 5, 26)
        if not np.isfinite(values).all() or not np.isfinite(h).all() or not np.all(h == h[:, :1]):
            raise ValueError(f"nonfinite or inconsistent stencil: {key}")
        events[key] = (h[:, 0], values)
    return events, digest


def metrics(h: np.ndarray, values: np.ndarray) -> dict:
    # columns 0:6 gt_ij, 6:12 Atilde_ij, 12 K; 13:25 selected RHS;
    # column 25 is RHS K only for rhs2 and zero for other split callbacks.
    ginv = np.linalg.inv(tensor(values[..., :6]))
    at = tensor(values[..., 6:12])
    mixed = ginv @ at + np.eye(3)[None, None, :, :] * values[..., 12, None, None] / 3.0
    partial_div = np.zeros(3)
    for axis in range(3):
        partial_div += np.einsum("n,ni->i", WEIGHTS, mixed[axis, :, axis, :]) / h[axis]
    grad_k = np.array([np.dot(WEIGHTS, values[axis, :, 12]) / h[axis] for axis in range(3)])

    # RHS mixed curvature derivative reported by the original #1177 analyzer.
    dgt = tensor(values[..., 13:19])
    dat = tensor(values[..., 19:25])
    dk = values[..., 25]
    d_mixed = -ginv @ dgt @ ginv @ at + ginv @ dat + np.eye(3)[None, None, :, :] * dk[..., None, None] / 3.0
    partial_rhs_div = np.zeros(3)
    for axis in range(3):
        partial_rhs_div += np.einsum("n,ni->i", WEIGHTS, d_mixed[axis, :, axis, :]) / h[axis]
    grad_rhs_k = np.array([np.dot(WEIGHTS, dk[axis]) / h[axis] for axis in range(3)])
    return {
        "partial_div_Kmixed": partial_div,
        "minus_grad_K": -grad_k,
        "partial_minus_gradK": partial_div - grad_k,
        "partial_rhs_div_Kmixed": partial_rhs_div,
        "minus_grad_rhs_K": -grad_rhs_k,
        "partial_minus_grad_rhsK": partial_rhs_div - grad_rhs_k,
    }


def main() -> None:
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    b, hb = load(pathlib.Path(sys.argv[1]), "baseline")
    c, hc = load(pathlib.Path(sys.argv[2]), "corrected")
    if set(b) != set(c):
        raise ValueError("baseline/corrected stage event keys differ")

    # Manufactured test for the discrete derivative used on K: a linear field
    # must return its analytic gradient for this fourth-order centered stencil.
    htest = np.array([0.375, 0.75, 1.5])
    ktest = np.array([np.arange(-2, 3) * htest[a] * (a + 1.0) for a in range(3)])
    grad_test = np.array([np.dot(WEIGHTS, ktest[a]) / htest[a] for a in range(3)])
    if not np.allclose(grad_test, [1.0, 2.0, 3.0], rtol=0.0, atol=1e-14):
        raise AssertionError(f"manufactured grad-K test failed: {grad_test}")

    rows = []
    for key in sorted(b):
        h0, vb = b[key]
        h1, vc = c[key]
        if not np.array_equal(h0, h1):
            raise ValueError(f"grid spacing mismatch: {key}")
        mb, mc = metrics(h0, vb), metrics(h1, vc)
        delta = {name: mc[name] - mb[name] for name in mb}
        rows.append({
            "phase": key[0], "iteration": int(key[1]), "time": float(key[2]), "point": int(key[3]),
            "baseline": {k: v.tolist() for k, v in mb.items()},
            "corrected": {k: v.tolist() for k, v in mc.items()},
            "corrected_minus_baseline": {k: v.tolist() for k, v in delta.items()},
        })
    report = {
        "scope": "independent audit of the #1177 archived axial stencil; not a full momentum constraint",
        "inputs": {"baseline_zip_sha256": hb, "corrected_zip_sha256": hc},
        "event_count": len(rows), "events": rows,
        "manufactured_linear_gradient_test": {"expected": [1.0, 2.0, 3.0], "measured": grad_test.tolist(), "pass": True},
        "unrecorded_terms": ["Christoffel connection terms", "conformal-factor gradients", "-8*pi*S_i matter momentum"],
        "conclusion": "The archived RHS1/RHS2/RHS3 values describe only partial-divergence pieces. They cannot establish the cause of the full momentum-constraint growth.",
        "physical_stability_certified": False,
    }
    output = pathlib.Path("research_reports/J0740_RK_STAGE_PARTIAL_CONSTRAINT_AUDIT.json")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, allow_nan=False, indent=2) + "\n")
    print(f"AUDIT_WRITTEN {output} events={len(rows)} sha256={hashlib.sha256(output.read_bytes()).hexdigest()}")
    for phase in ("rhs1", "rhs2", "rhs3", "enforce_post"):
        subset = [r for r in rows if r["phase"] == phase]
        if not subset:
            continue
        k = "partial_rhs_div_Kmixed"
        m = "partial_minus_grad_rhsK"
        peak = max(subset, key=lambda r: np.max(np.abs(r["corrected_minus_baseline"][k])))
        print(phase, "n=", len(subset), "max|delta partial RHS div|=", max(np.max(np.abs(r["corrected_minus_baseline"][k])) for r in subset))
        print(phase, "max|delta (partial RHS div-grad RHS K)|=", max(np.max(np.abs(r["corrected_minus_baseline"][m])) for r in subset))
        print("  peak event:", peak["iteration"], peak["time"], peak["point"], "partial=", peak["corrected_minus_baseline"][k], "with -gradK=", peak["corrected_minus_baseline"][m])


if __name__ == "__main__":
    main()
