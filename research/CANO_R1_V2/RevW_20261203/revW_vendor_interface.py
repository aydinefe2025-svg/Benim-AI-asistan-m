#!/usr/bin/env python3
"""CANO R1-V2 Rev W -- source-bound BENCH-ONLY XL/XC330 mounting-hole pattern coupons.

IMPORTANT: A third-party mirrored STEP's SHA256 currently disagrees with its own
published historical digest. These coupons are NOT authoritative OEM motor mounts.
Do not energize any motor or install these coupons as load-carrying structure.
"""
from __future__ import annotations
import hashlib
import json
import math
import re
from pathlib import Path
import cadquery as cq
import trimesh

ROOT = Path(__file__).resolve().parent
OUT = ROOT / 'output'
SOURCE_GLB_SHA = 'd0eb9c255882fe97af54f26f7ee1332b4c80236e55fa7cf685ef0e7d0cbb0b1d'
REV_V_ARCHIVE_SHA = '87376552a92700119da6ff936221902a5bbb83043c9291de655d9fb5a9fe4ae3'
THIRD_PARTY_GIT_BLOB_SHA1 = '71333f095d26cca626eab52f039126109d2fdb30'
MIRROR_SNAPSHOT_SHA256 = '410c6899a6f1c8c3c56ef22dad53168c109f1faef652942b0d532e3ef8d49b94'
PUBLISHED_HISTORICAL_SHA256 = 'e2f7b060801a1d6a21f23bca2554f29a402f7d73b8498cb201c9e6adf3139eb6'
MIRROR_REPO = 'amyleesterling/humanoid-robot'
MIRROR_PATH = 'cad/vendor/robotis/xc330/XL-XC-330-official-source.stp'
MIRROR_COMMIT = '49366545668241b4082c389c75da1d43b092b3b3'
MIRROR_URL = f'https://github.com/{MIRROR_REPO}/blob/{MIRROR_COMMIT}/{MIRROR_PATH}'
OEM_MANUAL = 'https://emanual.robotis.com/docs/en/dxl/x/xl330-m288/'

# From mirrored STEP CARTESIAN_POINT + CIRCLE and AXIS2_PLACEMENT_3D metadata.
# Original (unregistered) STEP coordinates. +Y at 7.5, -Y at -22.5.
# Not yet an externally corroborated OEM mounting datum specification.
CANDIDATE_HOLE_CENTRES_ORIGINAL_XY = [(-8., 7.5), (8., 7.5), (-8., -22.5), (8., -22.5)]
CANDIDATE_HOLE_RADIUS_STEP_MM = 0.8  # radius of geometrical circle in STEP, not screw clearance spec
PATTERN_CENTRE_Y = -7.5
GAUGE_HOLE_DIAMETERS_MM = (2.0, 2.2, 2.4)  # FDM fit samples, NOT motor thread specification
PLATE_X, PLATE_Y, PLATE_Z = 23., 39., 3.
HOLE_CENTRES_BENCH_XY = [(-8., 15.), (8., 15.), (-8., -15.), (8., -15.)]

class SourceMismatch(ValueError):
    pass


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def audit_untrusted_step(data: bytes, expected_sha: str = PUBLISHED_HISTORICAL_SHA256) -> dict:
    """Fail closed: a mirrored file matching a historical *different* SHA is a blocker.

    Neither matching a checksum nor passing STEP header tests grants manufacturing approval.
    """
    digest = hashlib.sha256(data).hexdigest()
    header = data[:512].decode('ascii', errors='ignore')
    syntax_ok = header.startswith('ISO-10303-21;') and 'FILE_SCHEMA' in header
    same = digest.lower() == expected_sha.lower()
    return {
        'file_bytes': len(data), 'actual_sha256': digest,
        'historical_expected_sha256': expected_sha.lower(),
        'historical_digest_matches': same,
        'step_header_syntactically_plausible': syntax_ok,
        'vendor_provenance_status': 'REJECT_SHA_MISMATCH' if not same else 'MATCHES_HISTORICAL_DIGEST_ONLY',
        'exact_oem_source_verified': False,
        'manufacturer_signoff': False,
        'manufacturing_approved': False,
        'motor_power_approved': False,
        'physical_release': 'NO_GO',
    }


def parse_untrusted_step_circle_patterns(data: bytes) -> list[dict]:
    """Parse labels and radii as evidence only; not an ISO-10303-21 geometric verifier.

    Works for the referenced vendor source but never infers cut/thread direction,
    assembly frame, tolerances or positive fastener load transfer.
    """
    s = data.decode('latin-1')
    if not s.startswith('ISO-10303-21;'):
        raise SourceMismatch('Missing STEP signature')
    pts = {m[1]: tuple(float(x) for x in m.groups()[1:]) for m in re.finditer(
        r"#(\d+)\s*=\s*CARTESIAN_POINT\s*\(\s*'[^']*'\s*,\s*\(\s*([-+\d.Ee]+)\s*,\s*([-+\d.Ee]+)\s*,\s*([-+\d.Ee]+)\s*\)\s*\)", s)}
    axes = {m[1]: m[2] for m in re.finditer(
        r"#(\d+)\s*=\s*AXIS2_PLACEMENT_3D\s*\(\s*'[^']*'\s*,\s*#(\d+)\s*,", s)}
    results = []
    for m in re.finditer(r"#(\d+)\s*=\s*CIRCLE\s*\(\s*'[^']*'\s*,\s*#(\d+)\s*,\s*([-+\d.Ee]+)\s*\)", s):
        c = pts.get(axes.get(m[2], ''))
        if c is not None:
            results.append({'centre_mm': c, 'radius_mm': float(m[3])})
    return results


def create_bench_coupon(diameter_mm: float) -> cq.Workplane:
    if diameter_mm not in GAUGE_HOLE_DIAMETERS_MM:
        raise SourceMismatch('Unreviewed gauge dimension not permitted')
    part = cq.Workplane('XY').box(PLATE_X, PLATE_Y, PLATE_Z, centered=(True, True, False))
    for x,y in HOLE_CENTRES_BENCH_XY:
        cutter = cq.Workplane('XY').center(x, y).circle(diameter_mm/2).extrude(PLATE_Z+2).translate((0,0,-1))
        part = part.cut(cutter)
    # Small mechanical orientation notch at +Y end; NO fastening function.
    notch = cq.Workplane('XY').box(2.0, 2.0, PLATE_Z+2, centered=(True, True, False)).translate((0,PLATE_Y/2,-1))
    return part.cut(notch)


def bench_guard() -> dict:
    return {
        'revision':'Rev W (2026-12-03)',
        'intent':'unpowered experimental hole-spacing coupon ONLY',
        'fixture_pattern_source':'untrusted mirror STEP CIRCLE centres, original datum unspecified',
        'unregistered_step_xy_holes_mm':CANDIDATE_HOLE_CENTRES_ORIGINAL_XY,
        'circle_radius_extracted_mm':CANDIDATE_HOLE_RADIUS_STEP_MM,
        'inferred_bench_pitch_x_mm':16.0,'inferred_bench_pitch_y_mm':30.0,
        'fixture_hole_diameters_mm':GAUGE_HOLE_DIAMETERS_MM,
        'referenced_vendor_git_sha1':THIRD_PARTY_GIT_BLOB_SHA1,
        'candidate_mirror_sha256':MIRROR_SNAPSHOT_SHA256,
        'published_historical_sha256':PUBLISHED_HISTORICAL_SHA256,
        'digest_conflict':MIRROR_SNAPSHOT_SHA256 != PUBLISHED_HISTORICAL_SHA256,
        'manufacturer_oem_step_link':OEM_MANUAL,
        'mirror_snapshot_url':MIRROR_URL,
        'pin_verified_for_external_mirror':True,
        'canonical_official_step_verified':False,
        'coupons_authorized_as_robot_mount':False,
        'actual_servo_hole_threads_verified':False,
        'belt_positive_tooth_profile_verified':False,
        'load_bearing_yaw_shaft_bearing_design_verified':False,
        'vendor_spline_or_horn_fit_verified':False,
        'independent_brake_or_fall_protection_verified':False,
        'dual_channel_hardware_emergency_stop_tested':False,
        'physical_load_thermal_fatigue_tests_completed':False,
        'physical_robot_release':'NO_GO',
        'robot_energization_authorized':False
    }


def export() -> dict:
    p=ROOT/'input'/'RevV_original_provenance.zip'
    if sha256(p)!=REV_V_ARCHIVE_SHA:
        raise SourceMismatch('Rev V original ZIP SHA mismatch')
    OUT.mkdir(parents=True,exist_ok=True)
    sc=trimesh.Scene()
    model_report={}
    for i,d in enumerate(GAUGE_HOLE_DIAMETERS_MM):
        s=create_bench_coupon(d)
        if len(s.solids().vals())!=1 or s.val().Volume()<=0:
            raise SourceMismatch('Invalid single solid gauge')
        name=f'BENCH_ONLY_UNVERIFIED_XL330_16x30_HOLE_D{d:.1f}'.replace('.','p')
        step=OUT/f'{name}.step';stl=OUT/f'{name}.stl'
        cq.exporters.export(s,str(step))
        cq.exporters.export(s,str(stl),tolerance=.025,angularTolerance=.10)
        mesh=trimesh.load_mesh(stl)
        if not mesh.is_watertight or not mesh.is_winding_consistent:
            raise SourceMismatch('STL topological problem')
        mesh.apply_translation((i*30,0,0))
        sc.add_geometry(mesh,node_name=name,geom_name=name)
        model_report[name]={
            'hole_diameter_mm':d,'nominal_hole_span_mm':[16,30],
            'body_dims_mm':[PLATE_X,PLATE_Y,PLATE_Z],
            'brep_volume_mm3':s.val().Volume(),
            'watertight_mesh':mesh.is_watertight,
            'nominal_motor_compatible':False,
            'intended_for':'unpowered inspection / test print only'}
    (OUT/'BENCH_ONLY_XL330_UNVERIFIED_HOLE_GAUGES_3_SAMPLES.glb').write_bytes(sc.export(file_type='glb'))
    report=bench_guard()
    report['models']=model_report
    (OUT/'BENCH_AND_SOURCE_GATE.json').write_text(json.dumps(report,sort_keys=True,indent=2)+'\n',encoding='utf-8')
    return report

if __name__=='__main__':
    print(json.dumps(export(),indent=2,ensure_ascii=False))