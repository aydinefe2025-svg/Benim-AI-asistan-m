"""Apply the opt-in stage-readout trial to an exact pinned SpacetimeX tree."""
from pathlib import Path
import subprocess,sys
PIN='a7d497402abebdfb9b6dd968e085ebdabe9154f8'
root=Path(sys.argv[1])
assert subprocess.check_output(['git','-C',str(root),'rev-parse','HEAD'],text=True).strip()==PIN
p=root/'Z4c/src/rhs.cxx'
s=p.read_text()
def once(s,a,b):
 if s.count(a)!=1:raise ValueError(f'not unique: {a[:80]}')
 return s.replace(a,b,1)
s=once(s,'#include <cmath>\n','#include <cmath>\n#include <cstdlib>\n#include <cstring>\n#if !defined(__CUDACC__) && !defined(__HIPCC__)\n#include "j0740_stage_phys_trace.hxx"\n#endif\n')
s=once(s,'#if 1\n\n#ifdef __CUDACC__\n  const nvtxRangeId_t range = nvtxRangeStartA("Z4c_RHS::rhs");','''#if 1

#if !defined(__CUDACC__) && !defined(__HIPCC__)
  const auto flag_one = [](const char *name) {
    const char *v = std::getenv(name);
    return v && std::strcmp(v, "1") == 0;
  };
  const bool trace_physics = flag_one("J0740_PHYS_STAGE_AUDIT") &&
                             flag_one("J0740_ENABLE_DYNAMIC_CANDIDATE");
  if (trace_physics && CCTK_nProcs(cctkGH) != 1)
    CCTK_ERROR("J0740_PHYS_STAGE_AUDIT requires one MPI rank and one box");
  j0740stage::Rx trace(trace_physics);
  auto *const trace_data = trace_physics ? trace.points.data() : nullptr;
#endif

#ifdef __CUDACC__
  const nvtxRangeId_t range = nvtxRangeStartA("Z4c_RHS::rhs");''')
anchor='''          gf_chi_rhs1.store(mask, index1, vars.chi_rhs);'''
a=s.index('nvtxRangeStartA("Z4c_RHS::rhs");')
b=s.index('#else',a)
piece=once(s[a:b],anchor,'''#if !defined(__CUDACC__) && !defined(__HIPCC__)
          if (trace_data) {
            const auto raised = [&](int a) {
              return (vars.delta3(a, 0) + vars.gammatu(a, 0)) * vars.Si(0)
                   + (vars.delta3(a, 1) + vars.gammatu(a, 1)) * vars.Si(1)
                   + (vars.delta3(a, 2) + vars.gammatu(a, 2)) * vars.Si(2);
            };
            const auto sx = raised(0), sy = raised(1), sz = raised(2);
            for (std::size_t lane = 0; lane < vsize; ++lane)
              if (mask[lane])
                j0740stage::Rx::put(trace_data, p.x + lane * 0.75, p.y, p.z,
                                    {vars.HC[lane], vars.MtC(0)[lane],
                                     vars.MtC(1)[lane], vars.MtC(2)[lane],
                                     vars.rho[lane], sx[lane], sy[lane], sz[lane], 1});
          }
#endif

'''+anchor)
marker='#ifdef __CUDACC__\n  nvtxRangeEnd(range);\n#endif'
part=once(piece,marker,marker+'''

#if !defined(__CUDACC__) && !defined(__HIPCC__)
  if (trace_physics) {
    const auto m = trace.sum();
    if (m.missing || m.bad || m.cells != 59 * 59 * 59)
      CCTK_VERROR("J0740 stage audit incomplete: cells=%d missing=%d bad=%d",
                  m.cells, m.missing, m.bad);
    static unsigned long long ordinal = 0;
    CCTK_VINFO("J0740_PHYS_RK ordinal=%llu it=%d t=%.17g n=%d H=%.17g M=%.17g "
               "M_core=%.17g M_exterior=%.17g E=%.17g S=%.17g",
               ++ordinal, int(cctk_iteration), double(cctk_time), m.cells,
               double(std::sqrt(m.hs)), double(std::sqrt(m.ms)),
               double(std::sqrt(m.core_ms)), double(std::sqrt(m.ext_ms)),
               double(std::sqrt(m.es)), double(std::sqrt(m.ss)));
    // The first native RK step is the target.
    static std::vector<j0740stage::Sample> start;
    if (ordinal == 1) start = trace.points;
    if (ordinal <= 4) {
      const auto d = trace.split(start);
      CCTK_VINFO("J0740_PHYS_SPLIT ordinal=%llu Hdelta2=%.17g Hsrc=%.17g Hgeom=%.17g "
                 "Mdelta2=%.17g Msrc=%.17g Mgeom=%.17g",
                 ordinal, double(d.dh2), double(d.h_src), double(d.h_geom),
                 double(d.dm2), double(d.m_src), double(d.m_geom));
      if (ordinal == 4) start.clear();
    }
  }
#endif
''')
s=s[:a]+part+s[b:]
dest=p.with_name("j0740_stage_phys_trace.hxx")
if dest.exists(): raise ValueError("already installed")
dest.write_bytes(Path(__file__).with_name(dest.name).read_bytes())
p.write_text(s)
print("J0740 opt-in physical stage trace installed")
