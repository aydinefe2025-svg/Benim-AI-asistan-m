"""Opt-in equilibrium-preserving radiative remainder for only native Z4c chi."""
from pathlib import Path
import sys
root=Path(sys.argv[1])
h=root/"NewRadX/src/newradx.hxx";c=root/"NewRadX/src/newradx.cxx";z=root/"Z4c/src/apply_newrad.cxx"
hs,cs,zs=(p.read_text() for p in (h,c,z))
def first(s,a,b):
    assert s.count(a)==1,a
    return s.replace(a,b)
hs=first(hs,"const CCTK_REAL v0, const CCTK_REAL radpower);",
   "const CCTK_REAL v0, const CCTK_REAL radpower,\n                   bool equilibrium_chi = false);")
cs=first(cs,'#include "newradx.hxx"',
   '#include "newradx.hxx"\n#if !defined(__CUDACC__) && !defined(__HIPCC__)\n#include "j0740_ko_equilibrium.hxx"\n#endif')
cs=first(cs,"const CCTK_REAL v0, const CCTK_REAL radpower) {",
   "const CCTK_REAL v0, const CCTK_REAL radpower,\n                   const bool equilibrium_chi) {")
anchor="  DECLARE_CCTK_ARGUMENTS;\n\n  const auto symmetries"
i=cs.index(anchor)
cs=cs[:i]+cs[i:].replace(anchor,'''  DECLARE_CCTK_ARGUMENTS;
#if !defined(__CUDACC__) && !defined(__HIPCC__)
  static j0740ko::Reference chi_background;
  const bool capture_initial = cctk_iteration==1 && cctk_time==0.;
  if (equilibrium_chi && (cctk_iteration<1 || v0!=1 || radpower!=1 ||
                          CCTK_DELTA_SPACE(0)!=.75 || CCTK_DELTA_SPACE(1)!=.75 ||
                          CCTK_DELTA_SPACE(2)!=.75))
    CCTK_ERROR("J0740 background-radiation requires the pinned validation profile");
#else
  if (equilibrium_chi)
    CCTK_ERROR("J0740 background-radiation requires a CPU build");
#endif

  const auto symmetries''',1)
a="        if (radpower > 0) {"
i=cs.index(a)
cs=cs[:i]+cs[i:].replace(a,'''#if !defined(__CUDACC__) && !defined(__HIPCC__)
        CCTK_REAL inherited_interior_rhs=0.;
#endif
        if (radpower > 0) {''',1)
a="          rhs(p.I) += aux;"
i=cs.index(a)
cs=cs[:i]+cs[i:].replace(a,'''          rhs(p.I) += aux;
#if !defined(__CUDACC__) && !defined(__HIPCC__)
          if (equilibrium_chi)
            inherited_interior_rhs=rhs(intp)*pow(rint/r,radpower);
#endif''',1)
a="      });\n}\n\nvoid NewRadX_Apply"
cs=first(cs,a,'''#if !defined(__CUDACC__) && !defined(__HIPCC__)
        if (equilibrium_chi) {
          try {
            // Preserve the complete interior-to-boundary RHS coupling. Center
            // only the remaining radiative operator around the equilibrium.
            const int j=j0740ko::index(p.x,p.y,p.z);
            rhs(p.I)=inherited_interior_rhs+
              chi_background.perturbation(j,rhs(p.I)-inherited_interior_rhs,capture_initial);
          } catch(const std::exception &e) {
            CCTK_VERROR("J0740 background radiation: %s",e.what());
          }
        }
#endif
      });
}

void NewRadX_Apply''')
zs=first(zs,"#include <newradx.hxx>","#include <newradx.hxx>\n#include <cstdlib>\n#include <cstring>")
zs=first(zs,"  NewRadX_Apply(cctkGH, chi, chi_rhs, 1, 1, n_chi);",'''  const char *mode=std::getenv("J0740_BALANCED_BOUNDARY_CHI");
  if (mode) {
    const char *profile=std::getenv("J0740_BALANCED_EQ_MODE");
    const char *gauge=std::getenv("J0740_STATIONARY_SHIFT_GAUGE");
    if (std::strcmp(mode,"1")!=0 || !profile || std::strcmp(profile,"trace-joint-v3")!=0 ||
        !gauge || std::strcmp(gauge,"1")!=0)
      CCTK_ERROR("Invalid J0740 background-radiation profile");
  }
  NewRadX_Apply(cctkGH, chi, chi_rhs, 1, 1, n_chi, mode!=nullptr);''')
(root/"NewRadX/src/j0740_ko_equilibrium.hxx").write_bytes((root/"Z4c/src/j0740_ko_equilibrium.hxx").read_bytes())
h.write_text(hs);c.write_text(cs);z.write_text(zs)
