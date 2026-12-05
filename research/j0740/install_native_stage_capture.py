"""Install guarded live stage diagnostic into the exact pinned native CPU source.
This does not remove the evolution guard or change any evolved grid function.
"""
import sys,hashlib,pathlib,subprocess
root=pathlib.Path(sys.argv[1])
here=pathlib.Path(__file__).resolve().parent/'native_stage'
schedule=root/'AsterX/schedule.ccl'
rhs=root/'AsterX/src/rhs.cxx'
def gitblob(b):return hashlib.sha1(f'blob {len(b)}\0'.encode()+b).hexdigest()
assert gitblob(schedule.read_bytes())=='56a170e9ee856c37543a4554d29001e9a9679262'
subprocess.run([sys.executable,str(here/'install_guarded_volume_base.py'),str(root)],check=True)
assert 'J0740 experimental volume preflight: evolution is disabled' in rhs.read_text()
files={
 'volume_profile.hpp':'a91f09d13d17b096621e17372c94fffcb6f633e4814d25e458b7ade08d755a6e',
 'volume_flux.hpp':'33e14538a0f83e686b99eb1c4d195b589a415d9aed3d1821d5a94f0f138752b9',
 'stage_operator.hpp':'65c45151cdd4eb27b91ec88aa2fd5a1a5427fd56c7cce21ed00442d77607f9bb',
 'live_grid_stage.hpp':'2940cf109916fcfa6f7e71b47a16ba053d433dac53d23974f56f7969ec953c27',
 'native_stage_capture.hxx':'025349b812147c76af3e7d8accb19c39f2fcf35cd865f75a0e50df76b4319949'}
for name,sha in files.items():
    b=(here/name).read_bytes()
    assert hashlib.sha256(b).hexdigest()==sha,name
    dst=rhs.parent/name
    assert not dst.exists(),dst
    dst.write_bytes(b)
assert 'native_stage_capture.hxx' not in rhs.read_text()
# Native GCC fast-math changes the near-cold surface entropy RHS on identical
# captured data. Use strict FP for the diagnostic only; leave AsterX's original
# hydrodynamics and the fail-closed evolution guard untouched.
strict_capture = '''
#if !defined(__GNUC__) || defined(__clang__)
#error "J0740 strict diagnostic requires the pinned GCC CPU compiler"
#endif
#pragma GCC push_options
#pragma GCC optimize ("no-fast-math", "fp-contract=off")
#include "native_stage_capture.hxx"
#pragma GCC pop_options
'''
with rhs.open('a') as f:f.write(strict_capture)
addition='''
# Guarded CPU diagnostic only: copy the real native grid at iteration zero,
# then evaluate the validated shared-face seven-component stage operator.
SCHEDULE AsterX_J0740StageCapture AT analysis
{
  LANG: C
  READS: ADMBaseX::metric(everywhere)
  READS: ADMBaseX::lapse(everywhere)
  READS: ADMBaseX::shift(everywhere)
  READS: ADMBaseX::curv(everywhere)
  READS: HydroBaseX::Bvec(everywhere)
  READS: cons_vector(everywhere)
} "Capture real native t0 geometry and conservative fields"

SCHEDULE AsterX_J0740StageFinalize AT analysis AFTER AsterX_J0740StageCapture
{
  LANG: C
  OPTIONS: global
} "Execute guarded live stage diagnostic without time evolution"
'''
assert 'AsterX_J0740StageCapture' not in schedule.read_text()
with schedule.open('a') as f:f.write(addition)
assert 'J0740 experimental volume preflight: evolution is disabled' in rhs.read_text()
for p in [rhs,schedule]+[rhs.parent/x for x in files]:
    print(p,hashlib.sha256(p.read_bytes()).hexdigest(),flush=True)
print('NATIVE_STAGE_CAPTURE_INSTALLED_RHS_GUARD_RETAINED')
