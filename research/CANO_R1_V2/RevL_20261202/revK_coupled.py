#!/usr/bin/env python3
"""Rev K — 3-pitch-DOF serial rigid model from authenticated Rev C geometry.

All densities, parent link membership, pitch axes, actuator models and joint limits
are provisional. This software does NOT certify or energize physical hardware.
"""
import argparse, hashlib, json, math
from pathlib import Path
import numpy as np
import trimesh
from revH_screen import load_and_screen, EXPECTED_SHA, G

LINKS=('UPPER_PROVISIONAL','FOREARM_PROVISIONAL','WRIST_PROVISIONAL')
JOINTS=('shoulder','elbow','wrist')
AX=np.array([0.,1.,0.])

def rot_y(q):
    c,s=math.cos(float(q)),math.sin(float(q))
    return np.array([[c,0,s],[0,1,0],[-s,0,c]],dtype=float)

def build_model(glb, polymer_density=1.25, metal_density=7.85):
    screened=load_and_screen(glb, polymer_density,metal_density)
    byname={p['name']:p for p in screened['parts']}
    scene=trimesh.load(str(glb), force='scene', process=False)
    groups={k:[] for k in LINKS}
    for node in scene.graph.nodes_geometry:
        x=byname[node]
        if x['group'] not in groups: continue
        T,gname=scene.graph[node]
        mesh=scene.geometry[gname].copy();mesh.apply_transform(T)
        rho=x['assumed_density_g_cm3']/1000 # g/mm3
        mg=float(x['scenario_mass_g']); cm=np.array(x['centroid_mm'],dtype=float)
        Iyy=float(mesh.moment_inertia[1,1])*rho # g mm² (mesh unit density in mm³)
        if not (mg>0 and Iyy>0 and math.isfinite(Iyy)): raise ValueError('non-physical mesh mass/inertia')
        groups[x['group']].append((mg,cm,Iyy,node))
    bodies=[]
    for group in LINKS:
        a=groups[group]
        if not a: raise ValueError('link has no real solid')
        m=sum(t[0] for t in a)
        c=sum((t[0]*t[1] for t in a),start=np.zeros(3))/m
        Iyy=sum(t[2]+t[0]*((t[1][0]-c[0])**2+(t[1][2]-c[2])**2) for t in a)
        bodies.append({'link':group,'mass_kg':m*1e-3,'center_rest_m':c*1e-3,
                       'Iyy_center_kg_m2':Iyy*1e-9,'part_names':sorted(t[3] for t in a)})
    pivots=np.array([screened['joints'][j]['provisional_pivot_xyz_mm'] for j in JOINTS],dtype=float)*1e-3
    return {'source_sha256':EXPECTED_SHA, 'bodies':bodies,'pivots_rest_m':pivots,
            'assumptions':{'polymer_density_g_cm3':polymer_density,'metal_density_g_cm3':metal_density,
             'pitch_axes':'world +Y (unmeasured)', 'body_groups':'Rev H provisional',
             'gravity':'-world Z', 'omitted':'yaw axis, gripper actuation, motors, brakes, payload, cables, pads, compliance, joint transmission efficiency, friction, thermal, impact'},
            'hardware_release':'NO_GO'}

def kinematics(model,q):
    q=np.asarray(q,dtype=float)
    if q.shape!=(3,) or not np.isfinite(q).all(): raise ValueError('bad 3-joint angle vector')
    piv=np.array(model['pivots_rest_m'],float)
    R=[rot_y(x) for x in q]
    # Each downstream origin is moved by all its predecessor rotations (zero angles -> rest geometry).
    world_piv=[];centers=[]
    for j in range(3):
        x=piv[j].copy()
        for k in range(j-1,-1,-1): x=piv[k]+R[k]@(x-piv[k])
        world_piv.append(x)
    for j,body in enumerate(model['bodies']):
        x=np.array(body['center_rest_m'],dtype=float)
        for k in range(j,-1,-1): x=piv[k]+R[k]@(x-piv[k])
        centers.append(x)
    return np.array(world_piv),np.array(centers)

def mass_and_gravity(model,q):
    world_piv,centers=kinematics(model,q)
    M=np.zeros((3,3));grav=np.zeros(3)
    for j,b in enumerate(model['bodies']):
        J=np.zeros((3,3)); Jw=np.zeros(3)
        for k in range(j+1):
            J[:,k]=np.cross(AX,centers[j]-world_piv[k]);Jw[k]=1
        M+=b['mass_kg']*(J.T@J)+b['Iyy_center_kg_m2']*np.outer(Jw,Jw)
        grav+=b['mass_kg']*G*J[2,:]  # derivative of m g z
    return (M+M.T)*0.5,grav

def potential(model,q):
    _,c=kinematics(model,q)
    return float(sum(b['mass_kg']*G*c[i,2] for i,b in enumerate(model['bodies'])))

def derivatives_of_M(model,q,h=1e-5):
    q=np.asarray(q,dtype=float)
    deriv=[]
    for k in range(3):
        dq=np.zeros(3);dq[k]=h
        Mp,_=mass_and_gravity(model,q+dq);Mm,_=mass_and_gravity(model,q-dq)
        deriv.append((Mp-Mm)/(2*h))
    return np.array(deriv)

def coriolis_vector(model,q,dq):
    dq=np.asarray(dq,dtype=float)
    if dq.shape!=(3,) or not np.isfinite(dq).all(): raise ValueError('bad angular speed')
    D=derivatives_of_M(model,q)
    # C_i = Σ_jk [1/2(dM_ij/dq_k+dM_ik/dq_j-dM_jk/dq_i)] dq_j dq_k
    C=np.zeros(3)
    for i in range(3):
        for j in range(3):
            for k in range(3):
                C[i]+=0.5*(D[k,i,j]+D[j,i,k]-D[i,j,k])*dq[j]*dq[k]
    return C

def inverse_dynamics(model,q,dq,ddq):
    q=np.asarray(q,float);dq=np.asarray(dq,float);ddq=np.asarray(ddq,float)
    if ddq.shape!=(3,) or not np.isfinite(ddq).all(): raise ValueError('bad angular acceleration')
    M,Gv=mass_and_gravity(model,q)
    C=coriolis_vector(model,q,dq)
    return M@ddq+C+Gv, {'M':M,'gravity':Gv,'velocity_coupling':C,'inertial':M@ddq}

def exact_planar_inverse_dynamics(model,q,dq,ddq):
    """Analytic Newton-Euler/Jacobian virtual-work for the idealized all-Y parallel chain.

    Positions use rest-pose interpivot segments transformed by accumulated angles.
    No time differentiation of sampled mass matrices (numerical Christoffel) needed.
    """
    q=np.asarray(q,float);dq=np.asarray(dq,float);ddq=np.asarray(ddq,float)
    if any(x.shape!=(3,) or not np.isfinite(x).all() for x in (q,dq,ddq)):
        raise ValueError('invalid finite three-joint state')
    piv=np.asarray(model['pivots_rest_m'],float)
    torque=np.zeros(3)
    details=[]
    for k,b in enumerate(model['bodies']):
        centers=np.asarray(b['center_rest_m'],float)
        # Segment j terminates at pivot j+1; segment k terminates at body COM.
        segments=[]
        for j in range(k+1):
            end=piv[j+1] if j<k else centers
            d=end-piv[j]
            segments.append(rot_y(np.sum(q[:j+1]))@d)
        vj=np.zeros((3,3));acc=np.zeros(3)
        for j,d in enumerate(segments):
            cross=np.cross(AX,d)
            acc+=cross*float(np.sum(ddq[:j+1]))-np.array([d[0],0.,d[2]])*float(np.sum(dq[:j+1]))**2
            for i in range(j+1): vj[:,i]+=cross
        force=b['mass_kg']*(acc+np.array([0.,0.,G]))
        contribution=vj.T@force
        contribution[:k+1]+=b['Iyy_center_kg_m2']*float(np.sum(ddq[:k+1]))
        torque+=contribution
        details.append({'body':b['link'],'force_world_N':force.tolist(),'joint_torque_Nm':contribution.tolist()})
    return torque,details

def rigorous_articulated_upper(model,max_speed=1.,max_acceleration=2.):
    """All-angle torque envelope for the assumed rigid planar Y-axis chain only.

    Bounding each rotated reference segment with the triangle inequality provides
    an upper bound for all angles when each |dq| and |ddq| is within its limit.
    This does NOT cover missing motors, external contact, friction, etc.
    """
    for v in (max_speed,max_acceleration):
        if not np.isfinite(v) or v < 0:raise ValueError('invalid velocity or acceleration limit')
    piv=np.asarray(model['pivots_rest_m'],float)
    out=np.zeros(3)
    for k,b in enumerate(model['bodies']):
        c=np.asarray(b['center_rest_m'],float)
        lengths=[]
        for j in range(k+1):
            end=piv[j+1] if j<k else c
            # effective radius of Y rotation: xz projection (not 3D norm)
            d=end-piv[j]
            lengths.append(math.hypot(d[0],d[2]))
        # Per-segment |linear COM acceleration| <= radius*(sum alpha + sum omega squared)
        a_bound=sum(r*((j+1)*max_acceleration+((j+1)*max_speed)**2) for j,r in enumerate(lengths))
        for i in range(k+1):
            max_jac=sum(lengths[i:])
            out[i]+=b['mass_kg']*max_jac*(a_bound+G)
            out[i]+=b['Iyy_center_kg_m2']*(k+1)*max_acceleration
    return {'rad_s_limit_per_axis':max_speed,'rad_s2_limit_per_axis':max_acceleration,
            'full_angle_analytic_conservative_Nm':out.tolist(),
            'scope':'assumed mass distribution and parallel Y axes, rigid bodies, no payload/actuator/friction',
            'motor_selection':'NOT_AUTHORIZED','hardware_release':'NO_GO'}

def sample_envelope(model,n=1024,seed=20261202,max_speed=1.,max_acceleration=2.):
    if not isinstance(n,int) or n<1 or n>100000: raise ValueError('invalid samples')
    if max_speed<=0 or max_acceleration<=0: raise ValueError('invalid test rates')
    rng=np.random.default_rng(seed)
    # For orientation only; NOT a formally complete reachable joint configuration set.
    limits=np.deg2rad(np.array([[-25.,100.],[-145.,0.],[-90.,90.]]))
    max_gr=np.zeros(3);max_total=np.zeros(3);max_coup=np.zeros(3)
    worst=[None]*3
    for idx in range(n):
        q=rng.uniform(limits[:,0],limits[:,1]);dq=rng.uniform(-max_speed,max_speed,3);ddq=rng.uniform(-max_acceleration,max_acceleration,3)
        tau,_=exact_planar_inverse_dynamics(model,q,dq,ddq)
        M,gr=mass_and_gravity(model,q)
        tau_novelocity,_=exact_planar_inverse_dynamics(model,q,np.zeros(3),ddq)
        max_gr=np.maximum(max_gr,np.abs(gr))
        max_coup=np.maximum(max_coup,np.abs(tau-tau_novelocity))
        for i in range(3):
            if abs(tau[i])>max_total[i]:
                max_total[i]=abs(tau[i]);worst[i]={'index':idx,'q_deg':np.rad2deg(q).tolist(),'dq_rad_s':dq.tolist(),'ddq_rad_s2':ddq.tolist(),'signed_torque_Nm':float(tau[i])}
    return {'samples':n,'seed':seed,'assumed_speed_max_rad_s':max_speed,'assumed_acceleration_max_rad_s2':max_acceleration,
            'not_guaranteed_global_maximum':True,'max_abs_gravity_Nm_sampled':max_gr.tolist(),
            'max_abs_velocity_coupling_Nm_sampled':max_coup.tolist(), 'max_abs_total_Nm_sampled':max_total.tolist(),
            'worst_cases':dict(zip(JOINTS,worst)), 'motor_selection':'NOT_AUTHORIZED', 'physical_release':'NO_GO'}

def conservative_envelope(model,max_speed,max_acceleration):
    # All-angle conservative bound valid only for assumed planar rotating rigid chain and bounded angular speed/accel.
    # Each body element at rest has distance to each ancestor pivot; under rotations its distance to ancestor joint
    # can grow (fully extended). Bound path length by triangle inequalities along ancestor pivot chain.
    piv=np.array(model['pivots_rest_m'],float)
    boundG=np.zeros(3);boundMddq=np.zeros(3);boundVel=np.zeros(3)
    for link,b in enumerate(model['bodies']):
        mass=b['mass_kg'];com=b['center_rest_m'];Iyy=b['Iyy_center_kg_m2']
        # upper bound body COM -> joint j using sum absolute interpivot lengths + distal origin to COM
        lengths=[float(np.linalg.norm(com-piv[link]))]
        for j in range(link-1,-1,-1): lengths.insert(0,lengths[0]+float(np.linalg.norm(piv[j+1]-piv[j])))
        for i in range(link+1):
            boundG[i]+=mass*G*lengths[i]
            # |a| components <= joint angle accel * radii + quadratic omega terms.
            # For q_j angle acceleration, maximum tangential at COM to pivot is radius_j*alpha.
            # For angular velocities, max centrifugal/cross terms via (Σ_j r_j*|ω_j|) Σ |ω_k| 
            # C bound better not offered without verified geometry; return fields unknown.
    return {'all_angle_gravity_upper_Nm':boundG.tolist(),'dynamic_global_upper':'NOT_COMPUTED','hardware_release':'NO_GO'}

def run(glb,out,samples=1024):
    model=build_model(glb)
    envelope=sample_envelope(model,n=samples)
    # Serialize arrays and only keep declared sample results, not claim full 3D multi-DOF machine validation.
    obj={'model':{'source_sha256':model['source_sha256'],'pivots_rest_m':model['pivots_rest_m'].tolist(),
                  'bodies':[{**b,'center_rest_m':b['center_rest_m'].tolist()} for b in model['bodies']],
                  'assumptions':model['assumptions']},'sampled_envelope':envelope,
         'angle_independent_gravity_upper':conservative_envelope(model,1,2),
         'all_angle_articulated_dynamic_upper':rigorous_articulated_upper(model,1,2),
         'scope':'IDEALIZED_3_PITCH_RIGID_ARTICULATED_MODEL', 'physical_release':'NO_GO'}
    Path(out).write_text(json.dumps(obj,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    return obj

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('glb');p.add_argument('--out',default='RevK_results.json');p.add_argument('--samples',type=int,default=1024)
    args=p.parse_args();r=run(args.glb,args.out,args.samples)
    print(json.dumps({'sampled_envelope':r['sampled_envelope']['max_abs_total_Nm_sampled'],
                      'all_angle_gravity_upper':r['angle_independent_gravity_upper']['all_angle_gravity_upper_Nm'],
                      'physical_release':r['physical_release']},indent=2))