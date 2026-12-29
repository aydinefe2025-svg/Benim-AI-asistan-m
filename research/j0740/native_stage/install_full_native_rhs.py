"""Attach the tested full-volume initial RHS to actual native grid storage.
The opt-in mode is a t0 analysis transfer, NOT an ODESolvers evolution.
The existing native RHS guard remains unchanged. No evolved field is modified.
"""
import hashlib
import pathlib
import sys

root = pathlib.Path(sys.argv[1]) / 'AsterX'
here = pathlib.Path(__file__).resolve().parent
src = root / 'src'
param = root / 'param.ccl'
schedule = root / 'schedule.ccl'
assert hashlib.sha1(f'blob {len(param.read_bytes())}\0'.encode()+param.read_bytes()).hexdigest() == '7fb234e713fd3c383528a493b5451543619c9ebc'
assert 'J0740 experimental volume preflight: evolution is disabled' in (src/'rhs.cxx').read_text()
assert hashlib.sha256((src/'live_grid_stage.hpp').read_bytes()).hexdigest() == '2940cf109916fcfa6f7e71b47a16ba053d433dac53d23974f56f7969ec953c27'
assert hashlib.sha256((src/'native_stage_capture.hxx').read_bytes()).hexdigest() == '025349b812147c76af3e7d8accb19c39f2fcf35cd865f75a0e50df76b4319949'
for name, dest, sha in (
    ('full_live_grid_stage.hpp', 'live_grid_stage.hpp', '7c4f9962101ab0cf83ed7313f0ed3716fb089ae86f42633c0a40285a2267186c'),
    ('cold_base.hpp', 'cold_base.hpp', '03c2a06aa8832ffeaaf6b84f14be9dfeca7cceafb9b5bb723a69c872f03b8f5d'),
    ('full_stage.hpp', 'full_stage.hpp', '4f2a6bafbb013ab4f16c80b9678e4ca9366e523ef523d7b3e2d165aa3fe5528a'),
):
    b=(here/name).read_bytes()
    assert hashlib.sha256(b).hexdigest()==sha,name
    if dest!= 'live_grid_stage.hpp': assert not (src/dest).exists(),dest
    (src/dest).write_bytes(b)

def replace(s, old, new):
    assert s.count(old)==1,(old,s.count(old))
    return s.replace(old,new)

p = src/'native_stage_capture.hxx'
s = p.read_text()
s = replace(s, '#include "live_grid_stage.hpp"', '#include "full_stage.hpp"\n#include <memory>')
s = replace(s, 'bool done=false, bad=false;', '''bool done=false, bad=false;
  std::unique_ptr<j0740::FullStage> full;
  std::vector<unsigned char> wrote, read;
  size_t written=0, checked=0;''')
s = replace(s, 'DECLARE_CCTK_ARGUMENTSX_AsterX_J0740StageCapture;\n  if(!J0740Capture::enabled())return;', '''DECLARE_CCTK_ARGUMENTSX_AsterX_J0740StageCapture;
  DECLARE_CCTK_PARAMETERS;
  if(j0740_full_rhs_diagnostic && (!J0740Capture::enabled() || std::getenv("J0740_GHOST_PROJECTION")==nullptr))
    CCTK_ERROR("J0740 full RHS requires EOS and cold ghost projection");
  if(!J0740Capture::enabled())return;''')
s = replace(s, 'DECLARE_CCTK_ARGUMENTS_AsterX_J0740StageFinalize;', 'DECLARE_CCTK_ARGUMENTS_AsterX_J0740StageFinalize;\n  DECLARE_CCTK_PARAMETERS;')
s = replace(s, '    for(const auto &b:std::vector<std::pair<std::string,j0740::I3>>', '''    if(j0740_full_rhs_diagnostic){
      a.full=std::make_unique<j0740::FullStage>(j0740::full_stage(eos,a.s,-0.34255539924617057,0.010722034461550636));
      a.wrote.assign(a.s.u.size(),0);a.read.assign(a.s.u.size(),0);
      CCTK_VINFO("J0740_FULL_VOLUME_RHS cells=%zu faces=%d active=%zu cold=%zu interfaces=%zu",a.full->rhs.size(),3*j0740::NF,a.full->active,a.full->cold,a.full->interfaces);
      if(const char* path=std::getenv("J0740_FULL_RHS_OUTPUT")){
        std::ofstream out(path,std::ios::binary);
        out.write(reinterpret_cast<const char*>(a.full->rhs.data()),a.full->rhs.size()*sizeof(j0740::V7));
        out.write(reinterpret_cast<const char*>(a.full->source.data()),a.full->source.size()*sizeof(j0740::V7));
        for(const auto &f:a.full->flux)out.write(reinterpret_cast<const char*>(f.data()),f.size()*sizeof(j0740::V7));
        out.write(reinterpret_cast<const char*>(a.full->measure.data()),a.full->measure.size()*sizeof(double));
        out.close();j0740::require(bool(out),"native full RHS ledger write failed");
      }
    }else for(const auto &b:std::vector<std::pair<std::string,j0740::I3>>''')
# Add callbacks in the same strict floating-point compilation scope and translation unit.
assert s.endswith('}\n}\n')
s = s[:-2] + '''
// rhs_vector is derivative scratch, not an evolved variable. These callbacks
// are scheduled only in the opt-in iteration-zero analysis. Values are volume
// RHSs, including outside the old point-storage region. ODESolvers must NOT
// consume these until dynamic storage and C2P are fully integrated.
extern "C" void AsterX_J0740FullRHSWrite(CCTK_ARGUMENTS){
  DECLARE_CCTK_ARGUMENTSX_AsterX_J0740FullRHSWrite;
  auto& a=J0740Capture::state();
  if(cctk_iteration!=0||!a.done||!a.full)CCTK_ERROR("J0740 full RHS write without completed t0 capture");
  grid.loop_int<1,1,1>(grid.nghostzones,[=] CCTK_HOST(const Loop::PointDesc&p){
    auto& state=J0740Capture::state();size_t i;
    if(!J0740Capture::index(p.x,p.y,p.z,true,i))CCTK_ERROR("J0740 full RHS write coordinate");
    const auto& v=state.full->rhs[i];
    densrhs(p.I)=v[0];momxrhs(p.I)=v[1];momyrhs(p.I)=v[2];momzrhs(p.I)=v[3];taurhs(p.I)=v[4];DEntrhs(p.I)=v[5];DYe_rhs(p.I)=v[6];
    std::lock_guard<std::mutex> lock(state.lock);
    if(state.wrote[i])CCTK_ERROR("J0740 duplicate RHS write");
    state.wrote[i]=1;++state.written;
  });
}
extern "C" void AsterX_J0740FullRHSRead(CCTK_ARGUMENTS){
  DECLARE_CCTK_ARGUMENTSX_AsterX_J0740FullRHSRead;
  auto& a=J0740Capture::state();
  if(cctk_iteration!=0||!a.done||!a.full||a.written!=a.s.u.size())CCTK_ERROR("J0740 incomplete RHS write");
  grid.loop_int<1,1,1>(grid.nghostzones,[=] CCTK_HOST(const Loop::PointDesc&p){
    auto& state=J0740Capture::state();size_t i;
    if(!J0740Capture::index(p.x,p.y,p.z,true,i))CCTK_ERROR("J0740 full RHS read coordinate");
    const j0740::V7 v{densrhs(p.I),momxrhs(p.I),momyrhs(p.I),momzrhs(p.I),taurhs(p.I),DEntrhs(p.I),DYe_rhs(p.I)};
    if(v!=state.full->rhs[i])CCTK_ERROR("J0740 native RHS readback mismatch");
    std::lock_guard<std::mutex> lock(state.lock);
    if(state.read[i])CCTK_ERROR("J0740 duplicate RHS read");
    state.read[i]=1;++state.checked;
  });
}
extern "C" void AsterX_J0740FullRHSVerify(CCTK_ARGUMENTS){
  DECLARE_CCTK_ARGUMENTS_AsterX_J0740FullRHSVerify;
  auto& a=J0740Capture::state();
  if(cctk_iteration!=0||!a.full||a.written!=a.s.u.size()||a.checked!=a.s.u.size())
    CCTK_ERROR("J0740 incomplete native full RHS transfer");
  CCTK_VINFO("J0740_NATIVE_FULL_RHS_TRANSFER_PASS_NO_EVOLUTION cells=%zu components=%zu",a.checked,7*a.checked);
}
}
'''
p.write_text(s)
s = param.read_text()
s = replace(s,'SHARES: EOSX', '''BOOLEAN j0740_full_rhs_diagnostic "Write and read back the full volume RHS at iteration zero only" STEERABLE=never
{
} no

SHARES: EOSX''')
param.write_text(s)
with schedule.open('a') as f:
    f.write('''
# No change to the ODESolvers_RHS schedule or the evolution guard.
if(j0740_full_rhs_diagnostic) {
  SCHEDULE AsterX_J0740FullRHSWrite AT analysis AFTER AsterX_J0740StageFinalize
  {
    LANG: C
    WRITES: rhs_vector(interior)
  } "Transfer full volume RHS into native scratch at t0"
  SCHEDULE AsterX_J0740FullRHSRead AT analysis AFTER AsterX_J0740FullRHSWrite
  {
    LANG: C
    READS: rhs_vector(interior)
  } "Read back each native RHS component"
  SCHEDULE AsterX_J0740FullRHSVerify AT analysis AFTER AsterX_J0740FullRHSRead
  {
    LANG: C
    OPTIONS: global
  } "Fail closed unless all physical cells and components were transferred"
}
''')
print('J0740_FULL_RHS_NATIVE_BRIDGE_INSTALLED_GUARD_RETAINED')
