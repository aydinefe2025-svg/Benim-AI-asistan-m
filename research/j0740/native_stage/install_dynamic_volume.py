"""Install isolated opt-in short RK candidate on the already guarded #1224 source."""
import pathlib,sys
root=pathlib.Path(sys.argv[1])/'AsterX';here=pathlib.Path(__file__).resolve().parent;src=root/'src';p=root/'param.ccl';q=root/'schedule.ccl'
def replace(s,a,b):
 assert s.count(a)==1,(a,s.count(a));return s.replace(a,b)
# Keep old headers and strict t0 diagnostic intact. Use a distinct namespace.
d=src/'j0740_dynamic';d.mkdir();h=here/'dynamic_volume'
for n in ('live_grid_stage.hpp','cold_base.hpp','volume_profile.hpp','volume_flux.hpp','stage_operator.hpp','entropy_recovery.hpp','entropy_profile.hpp','full_stage.hpp','dynamic_storage.hpp','entropy_budget.hpp'):
 s=(h/n).read_text();assert 'namespace j0740' in s;(d/n).write_text(s.replace('namespace j0740','namespace j0740_dyn'))
(d/'rk_timestep_contract.hpp').write_bytes((h/'rk_timestep_contract.hpp').read_bytes())
(src/'native_dynamic.hxx').write_bytes((h/'native_dynamic.hxx').read_bytes())
s=(src/'rhs.cxx').read_text();assert 'J0740 experimental volume preflight: evolution is disabled' in s
s=replace(s,'#include "native_ghost_projection.hxx"','#include "native_ghost_projection.hxx"\n#include "native_dynamic.hxx"');(src/'rhs.cxx').write_text(s)
s=p.read_text();s=replace(s,'SHARES: EOSX','''BOOLEAN j0740_volume_evolution_candidate "Opt-in pinned single-level short dynamic volume candidate" STEERABLE=never
{
} no

SHARES: EOSX''');p.write_text(s)
s=(src/'native_ghost_projection.hxx').read_text();s=replace(s,'DECLARE_CCTK_ARGUMENTSX_AsterX_J0740GhostProjection;','DECLARE_CCTK_ARGUMENTSX_AsterX_J0740GhostProjection;\n  DECLARE_CCTK_PARAMETERS;');s=replace(s,'if(cctk_iteration!=0||CCTK_nProcs(cctkGH)!=1)','if((cctk_iteration!=0&&!j0740_volume_evolution_candidate)||CCTK_nProcs(cctkGH)!=1)');(src/'native_ghost_projection.hxx').write_text(s)
s=(src/'tmunu.cxx').read_text();assert 'j0740_sign_gate' in s;assert s.count('cctk_iteration != 0')==1;s=s.replace('cctk_iteration != 0','(cctk_iteration != 0 && !j0740_volume_evolution_candidate)');(src/'tmunu.cxx').write_text(s)
# Same capture callbacks are scheduled in both real poststep and RHS groups.
# Each reset clears the per-stage ledger; C2P outputs are verified before use.
common_reads='''  READS: ADMBaseX::metric(everywhere) ADMBaseX::lapse(everywhere)
  READS: ADMBaseX::shift(everywhere) ADMBaseX::curv(everywhere)
  READS: cons_vector(interior) dB(interior)
'''
def capture(group,before,after):
 return f'''SCHEDULE AsterX_J0740DynReset IN {group} {after} BEFORE AsterX_J0740DynCapture
{{
  LANG: C
  OPTIONS: global
}} "Reset per-stage capture"
SCHEDULE AsterX_J0740DynCapture IN {group} AFTER AsterX_J0740DynReset BEFORE {before}
{{
  LANG: C
{common_reads}}} "Capture complete live geometry and volume state"
'''
post='''
if(j0740_volume_evolution_candidate) {
'''+capture('AsterX_Con2PrimGroup','AsterX_J0740DynRecover','AFTER AsterX_ComputedBFromdBstag')+'''
SCHEDULE AsterX_J0740DynRecover IN AsterX_Con2PrimGroup AFTER AsterX_J0740DynCapture BEFORE AsterX_J0740DynMixedWrite
{
  LANG: C
  OPTIONS: global
} "Recover conservative stage using current volume geometry"
SCHEDULE AsterX_J0740DynMixedWrite IN AsterX_Con2PrimGroup AFTER AsterX_J0740DynRecover BEFORE AsterX_Con2Prim
{
  LANG: C
  WRITES: cons_vector(interior)
  SYNC: cons_vector
} "Temporary mixed storage for existing native primitive closure"
SCHEDULE AsterX_J0740DynRestore IN AsterX_Con2PrimGroup AFTER AsterX_Con2Prim BEFORE AsterX_J0740DynRestoreVerify
{
  LANG: C
  READS: cons_vector(interior) con2prim_flag(interior) diagnostics(interior)
  WRITES: cons_vector(interior) con2prim_flag(interior) diagnostics(interior)
  SYNC: cons_vector
} "Restore volume moments and fail on native closure mismatch"
SCHEDULE AsterX_J0740DynRestoreVerify IN AsterX_Con2PrimGroup AFTER AsterX_J0740DynRestore BEFORE AsterX_ApplyOuterBCOnPrim
{
  LANG: C
  OPTIONS: global
} "Verify complete physical stage state and ledger"
}
'''
rhs='''
} # End legacy hydro RHS path; retain old error guard
if(j0740_volume_evolution_candidate) {
'''+capture('AsterX_RHSGroup','AsterX_J0740DynRHSFinalize','')+'''
SCHEDULE AsterX_J0740DynRHSFinalize IN AsterX_RHSGroup AFTER AsterX_J0740DynCapture BEFORE AsterX_J0740DynRHSWrite
{
  LANG: C
  OPTIONS: global
} "Evaluate all shared faces and source terms on the actual RK stage"
SCHEDULE AsterX_J0740DynRHSWrite IN AsterX_RHSGroup AFTER AsterX_J0740DynRHSFinalize BEFORE AsterX_J0740DynRHSVerify
{
  LANG: C
  READS: Avec_x(interior) Avec_y(interior) Avec_z(interior) Psi(interior) IG(interior)
  WRITES: rhs_vector(interior) flux_x(interior) flux_y(interior) flux_z(interior) theta_tot(interior)
  WRITES: Avec_x_rhs(interior) Avec_y_rhs(interior) Avec_z_rhs(interior) Psi_rhs(interior) IG_rhs(interior)
} "Transfer volume derivative and shared physical face fluxes to ODESolvers"
SCHEDULE AsterX_J0740DynRHSVerify IN AsterX_RHSGroup AFTER AsterX_J0740DynRHSWrite
{
  LANG: C
  OPTIONS: global
} "Reject incomplete actual RK stage transfer"
}
'''
s=q.read_text();s=replace(s,'if(freeze_evolution) {',post+'\nif(freeze_evolution) {');s=replace(s,'# The fluxes, the E/G/F auxiliary terms','if(!j0740_volume_evolution_candidate) {\n# The fluxes, the E/G/F auxiliary terms');s=replace(s,'if(update_tmunu){',rhs+'\nif(update_tmunu){');q.write_text(s)
print('J0740_DYNAMIC_VOLUME_CANDIDATE_INSTALLED_LEGACY_GUARD_RETAINED')
