#!/usr/bin/env python3
"""Rev T: Source pinned, geometry-backed GT2 reference transmission for CANO R1 yaw.

Never produces validated teeth, OEM shaft adapter, support bearings, torque capacity,
fastener datum, safety mechanism or a manufacturing / energizing authorization.
"""
from __future__ import annotations
import hashlib, itertools, json, math
from pathlib import Path
import numpy as np
from scipy.optimize import brentq
from shapely.geometry import LineString
import cadquery as cq
import trimesh

SOURCE_SHA256='d0eb9c255882fe97af54f26f7ee1332b4c80236e55fa7cf685ef0e7d0cbb0b1d'
BELT_PITCH_MM=2.0
DRIVER_TEETH=20
DRIVEN_TEETH=60
BELT_TEETH=104
MOTOR_Z_CENTER_MM=28.0
YAW_AXIS_XY_MM=(0.0,0.0)
# Model-only: GT2 tooth profiles and all fastener/hub interfaces are NOT drawn.
PULLEY_WIDTH_MM=6.0
PLANE_CENTER_Z_MM=51.0
BELT_HALF_THICKNESS_MM=0.7
RING_BORE_RADIUS_MM=10.2
RING_OUTER_RADIUS_MM=20.4
MOTOR_PULLEY_OUTER_RADIUS_MM=7.6


def authenticate_source(source):
    source=Path(source)
    if not source.is_file() or hashlib.sha256(source.read_bytes()).hexdigest()!=SOURCE_SHA256:
        raise ValueError('Original 45 part CAD source not present or SHA256 mismatch; fail closed')
    sc=trimesh.load(str(source),force='scene',process=False)
    if len(sc.geometry)!=45 or 'yaw' not in sc.geometry:
        raise ValueError('Unexpected original GLB source mesh inventory')
    return sc


def pitch_radii(pitch=BELT_PITCH_MM,driver=DRIVER_TEETH,driven=DRIVEN_TEETH):
    if not isinstance(driver,int) or not isinstance(driven,int) or driver<10 or driven<10 or not math.isfinite(pitch) or pitch<=0:
        raise ValueError('Invalid pulley pitch or tooth counts')
    return (driver*pitch/(2*math.pi),driven*pitch/(2*math.pi))


def open_belt_length(center_distance, r_driver, r_driven):
    d=float(center_distance);r=float(r_driver);R=float(r_driven)
    if not np.isfinite([d,r,R]).all() or min(r,R)<=0 or d<=abs(R-r):
        raise ValueError('External tangents do not exist')
    alpha=math.asin((R-r)/d)
    return 2*math.sqrt(d*d-(R-r)**2)+math.pi*(R+r)+2*(R-r)*alpha


def solve_center_distance(belt_teeth=BELT_TEETH,pitch=BELT_PITCH_MM,driver=DRIVER_TEETH,driven=DRIVEN_TEETH):
    if not isinstance(belt_teeth,int) or belt_teeth<=0:raise ValueError('Invalid belt teeth')
    r,R=pitch_radii(pitch,driver,driven)
    target=belt_teeth*pitch
    floor=abs(R-r)+1e-6
    if open_belt_length(floor,r,R)>=target:raise ValueError('Chosen belt too short')
    d=brentq(lambda x:open_belt_length(x,r,R)-target,floor,max(target*2,100),xtol=1e-11)
    return float(d)


def belt_centerline(d, r, R, steps=120):
    if steps<24:raise ValueError('Too few arc vertices')
    k=(R-r)/d
    if not -1<k<1:raise ValueError('No external tangency')
    h=math.sqrt(1-k*k)
    # large yaw pivot at (0,0), small drive pulley at (0,-d),
    # tangent normals (right and left) for clockwise loop.
    angle_right=math.atan2(-k,h)
    angle_left=math.atan2(-k,-h)
    csmall=np.array([0.0,-d])
    pts=[]
    # right external tangent from driven to driver
    pts.append([R*math.cos(angle_right),R*math.sin(angle_right)])
    pts.append(list(csmall+r*np.array([math.cos(angle_right),math.sin(angle_right)])))
    # small arc follows bottom, right -> left
    for th in np.linspace(angle_right,angle_left,steps)[1:]:
        pts.append(list(csmall+r*np.array([math.cos(th),math.sin(th)])))
    # left external tangent to large
    pts.append([R*math.cos(angle_left),R*math.sin(angle_left)])
    # large arc follows north half, left -> right clockwise via top
    for th in np.linspace(angle_left,angle_right-2*math.pi,steps)[1:]:
        pts.append([R*math.cos(th),R*math.sin(th)])
    pts.append(pts[0])
    return np.asarray(pts,float)


def reference_clearance(source,center_z=PLANE_CENTER_Z_MM):
    sc=authenticate_source(source)
    yaw=sc.geometry['yaw']
    sampled=[]
    for z in np.linspace(center_z-PULLEY_WIDTH_MM/2,center_z+PULLEY_WIDTH_MM/2,7):
        section=yaw.section(plane_origin=[0,0,z],plane_normal=[0,0,1])
        if section is None or not len(section.vertices):raise ValueError('Yaw shaft section not found')
        sampled.append({'z_mm':float(z),'max_xy_radius_mm':float(np.linalg.norm(section.vertices[:,:2],axis=1).max())})
    rmax=max(x['max_xy_radius_mm'] for x in sampled)
    if rmax>=RING_BORE_RADIUS_MM:raise ValueError('Yaw bore inner radius collides with sampled source mesh')
    return {'samples':sampled,'max_sampled_yaw_radius_mm':rmax,
            'nominal_bore_to_yaw_sample_gap_mm':RING_BORE_RADIUS_MM-rmax,
            'sampled_only_not_continuous_cad_boolean_or_measured_fdm_fit':True}


def model(source):
    sc=authenticate_source(source)
    r,R=pitch_radii()
    d=solve_center_distance()
    pts=belt_centerline(d,r,R)
    seg=np.linalg.norm(np.diff(pts,axis=0),axis=1)
    # independent arc-length discretization cross-check
    chord=float(seg.sum())
    L=open_belt_length(d,r,R)
    if abs(L-BELT_PITCH_MM*BELT_TEETH)>1e-7 or abs(chord-L)>0.05:
        raise ValueError('Unexpected belt path or tooth count')
    section=reference_clearance(source)
    # Static conservative z-separation checks only, no real belt 3D collision clearance.
    base_z_max=float(sc.geometry['base'].bounds[1,2])
    belt_z_min=PLANE_CENTER_Z_MM-PULLEY_WIDTH_MM/2
    belt_z_max=PLANE_CENTER_Z_MM+PULLEY_WIDTH_MM/2
    motor_reference_top=MOTOR_Z_CENTER_MM+34/2 # Rev R assumed 20x26x34 envelope
    return {
      'revision':'yaw_reference_v1','source_sha256':SOURCE_SHA256,
      'belt_type_reference_only':'2mm pitch synchronous / GT2-like; tooth geometry NOT modeled',
      'driver_teeth':DRIVER_TEETH,'driven_teeth':DRIVEN_TEETH,'belt_teeth':BELT_TEETH,
      'center_distance_mm':d,'motor_center_xyz_mm':[0,-d,MOTOR_Z_CENTER_MM],
      'yaw_axis_xyz_mm':[0,0,45], 'yaw_motor_separation_center_3d_mm':math.hypot(d,45-MOTOR_Z_CENTER_MM),
      'driver_pitch_radius_mm':r,'driven_pitch_radius_mm':R,
      'reduction_ratio_output_turns_per_motor_turn':DRIVER_TEETH/DRIVEN_TEETH,
      'motor_turns_per_yaw_turn':DRIVEN_TEETH/DRIVER_TEETH,
      'belt_analytic_pitch_length_mm':L,'belt_polygonal_length_mm':chord,
      'belt_centerline_pitch':pts.tolist(),
      'belt_z_span_mm':[belt_z_min,belt_z_max],
      'static_base_top_mm':base_z_max,'static_z_gap_belt_base_mm':belt_z_min-base_z_max,
      'reference_motor_body_top_mm':motor_reference_top,
      'unverified_motor_shaft_adaptor_bridge_gap_mm':belt_z_min-motor_reference_top,
      'sampled_yaw_section':section,
      'yaw_output_deg_range':[-120,120],
      'assumed_motor_revolutions_at_yaw_plusminus_120':[-1,1],
      'motor_extended_position_and_absolute_output_homing_required':True,
      'motor_actual_shaft_axis_and_OEM_STEP_not_verified':True,
      'pulley_to_yaw_torque_coupling_defined':False,
      'pulley_bearing_support_and_fastener_loadpath_defined':False,
      'belt_tooth_profile_defined':False,
      'belt_tensioner_and_installation_tolerance_defined':False,
      'drivetrain_flex_and_swept_collision_clearance_proved':False,
      'real_servo_thermal_torque_test_proved':False,
      'physical_release':'NO_GO','motor_power_permission':False,
      'manufacturing_ready':False,
      'note':'An OCC reference shape and open-belt pitch-line drawing only. No real GT2 grooves/tooth engagement, fastener mount, bearings or physical reliability evidence.'
    }


def export_model(source,destination):
    data=model(source)
    output=Path(destination);output.mkdir(parents=True,exist_ok=True)
    d=data['center_distance_mm'];r,R=pitch_radii();zmin=PLANE_CENTER_Z_MM-PULLEY_WIDTH_MM/2
    ring=cq.Workplane('XY').circle(RING_OUTER_RADIUS_MM).circle(RING_BORE_RADIUS_MM).extrude(PULLEY_WIDTH_MM).translate((0,0,zmin))
    drive=cq.Workplane('XY').circle(MOTOR_PULLEY_OUTER_RADIUS_MM).extrude(PULLEY_WIDTH_MM).translate((0,-d,zmin))
    pts=np.asarray(data['belt_centerline_pitch'])
    path=LineString(pts).buffer(BELT_HALF_THICKNESS_MM,resolution=12)
    if not path.is_valid or path.geom_type!='Polygon' or len(path.interiors)!=1:
        raise ValueError('Invalid reference belt ribbon profile')
    outer=np.asarray(path.exterior.coords)
    inner=np.asarray(path.interiors[0].coords)
    belt=cq.Workplane('XY').polyline(outer.tolist()).close().polyline(inner.tolist()).close().extrude(PULLEY_WIDTH_MM).translate((0,0,zmin))
    parts={'DRIVEN_YAW_RING_BLANK_NO_TEETH_NO_MOUNT':ring,'MOTOR_PULLEY_BLANK_NO_SHAFT_PROFILE':drive,'BELT_SWEEP_ENVELOPE_NO_TEETH':belt}
    # Export independent STEP and STL CAD references (these are *not* ready-to-print products)
    for name,shape in parts.items():
        cq.exporters.export(shape,str(output/(name+'.step')))
        cq.exporters.export(shape,str(output/(name+'.stl')),tolerance=0.05,angularTolerance=0.2)
    glb=trimesh.load(str(source),force='scene',process=False)
    for name in parts:
        mesh=trimesh.load_mesh(str(output/(name+'.stl')),process=False)
        glb.add_geometry(mesh,node_name=name,geom_name=name)
    (output/'CANO_YAW_GT2_REFERENCE_48_NODE_ASSEMBLY.glb').write_bytes(glb.export(file_type='glb'))
    (output/'REFERENCE_DATA.json').write_text(json.dumps({k:v for k,v in data.items() if k!='belt_centerline_pitch'},indent=2,ensure_ascii=False,sort_keys=True)+'\n',encoding='utf8')
    return data

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('glb');p.add_argument('--output',default='output')
    args=p.parse_args();d=export_model(args.glb,args.output)
    print(json.dumps({k:d[k] for k in ['center_distance_mm','belt_analytic_pitch_length_mm','yaw_motor_separation_center_3d_mm','static_z_gap_belt_base_mm','physical_release']},indent=2))