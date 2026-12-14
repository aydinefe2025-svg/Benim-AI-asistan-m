"""Opt-in single-box chi KO dissipation on perturbations of the captured equilibrium."""
from pathlib import Path
import sys
root=Path(sys.argv[1])/"Z4c/src"
deriv=root/"derivs.hxx"
rhs=root/"rhs.cxx"
s,t=deriv.read_text(),rhs.read_text()
a="} // namespace Z4c\n\n#endif"
assert s.count(a)==1
b="  apply_upwind_diss(cctkGH, gf_chi1, gf_betaG1, gf_chi_rhs1);"
assert t.count(b)==1
g=r'''
#if !defined(__CUDACC__) && !defined(__HIPCC__)
template<int Field,class T> CCTK_ATTRIBUTE_NOINLINE
void apply_j0740_chi_ko(const cGH *restrict const cctkGH,
                       const GF3D2<const T> &field,
                       const vec<GF3D2<const T>, dim> &beta,
                       const GF3D2<T> &rhs) {
  DECLARE_CCTK_ARGUMENTS;
  DECLARE_CCTK_PARAMETERS;
  const vec<CCTK_REAL, dim> dx([&](int a) { return CCTK_DELTA_SPACE(a); });
  if (dx(0)!=.75 || dx(1)!=.75 || dx(2)!=.75 || epsdiss!=.32)
    CCTK_ERROR("J0740 KO reference is restricted to the pinned validation lattice and coefficient");
  const bool initial = cctk_iteration==1 && cctk_time==0.;
  static_assert(Field>=0 && Field<=6);
  static j0740ko::Reference reference;
  static_assert(std::is_same_v<CCTK_REAL,double>);
  using V=simd<CCTK_REAL>;
  using B=simdl<CCTK_REAL>;
  constexpr size_t W=tuple_size_v<V>;
  const Loop::GridDescBaseDevice grid(cctkGH);
  grid.loop_int_device<0,0,0,W>(grid.nghostzones, [=](const PointDesc &p) {
    auto mask=mask_for_loop_tail<B>(p.i,p.imax);
    const V raw=diss(mask,field,p.I,dx);
    const V perturb([&](int lane){
      if (!mask[lane]) return 0.;
      try {
        return reference.perturbation(j0740ko::index(p.x+lane*.75,p.y,p.z),raw[lane],initial);
      } catch(const std::exception &e) {
        CCTK_VERROR("J0740 KO reference: %s",e.what());
      }
      return 0.;
    });
    rhs.store(mask,p.I,rhs(mask,p.I)+deriv_upwind(mask,field,p.I,beta(mask,p.I),dx)+epsdiss*perturb);
  });
}

template<int Component,class T> CCTK_ATTRIBUTE_NOINLINE
void apply_j0740_stationary_shift_gauge(const cGH *restrict const cctkGH,
                                        const GF3D2<T> &rhs) {
  DECLARE_CCTK_ARGUMENTS;
  static_assert(Component>=0 && Component<3);
  static j0740ko::Reference reference;
  const bool initial=cctk_iteration==1 && cctk_time==0.;
  using V=simd<CCTK_REAL>;
  using B=simdl<CCTK_REAL>;
  constexpr size_t W=tuple_size_v<V>;
  const Loop::GridDescBaseDevice grid(cctkGH);
  grid.loop_int_device<0,0,0,W>(grid.nghostzones,[=](const PointDesc &p) {
    auto mask=mask_for_loop_tail<B>(p.i,p.imax);
    const V native=rhs(mask,p.I);
    std::array<CCTK_REAL,W> out{};
    for (size_t lane=0;lane<W;++lane) {
      if (!mask[lane]) continue;
      try {
        out[lane]=reference.perturbation(
          j0740ko::index(p.x+lane*.75,p.y,p.z),native[lane],initial);
      } catch(const std::exception &e) {
        CCTK_VERROR("J0740 stationary shift gauge: %s",e.what());
      }
    }
    rhs.store(mask,p.I,maskz_loadu(mask,out.data()));
  });
}
#endif

'''
# Use the vec-shaped SIMD load interface if the scalar-lane constructor is absent.
g=g.replace('const V perturb([&](int lane){','std::array<CCTK_REAL,W> lanes{};\n    const auto perturb_lane=[&](int lane)->CCTK_REAL {').replace('      return 0.;\n    });\n    rhs.store','      return 0.;\n    };\n    for (size_t lane=0;lane<W;++lane) lanes[lane]=perturb_lane(lane);\n    const V perturb=maskz_loadu(mask,lanes.data());\n    rhs.store')
branch=r'''#if !defined(__CUDACC__) && !defined(__HIPCC__)
  const char *ref_ko=std::getenv("J0740_WELL_BALANCED_CHI_KO");
  if (ref_ko) {
    const char *profile=std::getenv("J0740_BALANCED_EQ_MODE");
    if (std::strcmp(ref_ko,"1")!=0 || !profile || (std::strcmp(profile,"trace-joint-v2")!=0 && std::strcmp(profile,"trace-joint-v3")!=0))
      CCTK_ERROR("Invalid J0740 opt-in well-balanced chi KO mode");
    apply_j0740_chi_ko<0>(cctkGH,gf_chi1,gf_betaG1,gf_chi_rhs1);
  } else
#endif
    apply_upwind_diss(cctkGH, gf_chi1, gf_betaG1, gf_chi_rhs1);'''
s=s.replace("#include <type_traits>","#include <type_traits>\n#if !defined(__CUDACC__) && !defined(__HIPCC__)\n#include \"j0740_ko_equilibrium.hxx\"\n#endif").replace(a,g+a)
old_at='      apply_upwind_diss(cctkGH, gf_At1(a, b), gf_betaG1, gf_At_rhs1(a, b));'
assert t.count(old_at)==1
new_at=r'''#if !defined(__CUDACC__) && !defined(__HIPCC__)
      if (const char *at_ko=std::getenv("J0740_WELL_BALANCED_AT_KO")) {
        if (std::strcmp(at_ko,"1")!=0 || !ref_ko || std::strcmp(ref_ko,"1")!=0)
          CCTK_ERROR("Invalid J0740 opt-in well-balanced At KO mode");
        const int slot=(a==0 ? b+1 : a==1 ? b+3 : 6);
        switch (slot) {
          case 1: apply_j0740_chi_ko<1>(cctkGH,gf_At1(a,b),gf_betaG1,gf_At_rhs1(a,b)); break;
          case 2: apply_j0740_chi_ko<2>(cctkGH,gf_At1(a,b),gf_betaG1,gf_At_rhs1(a,b)); break;
          case 3: apply_j0740_chi_ko<3>(cctkGH,gf_At1(a,b),gf_betaG1,gf_At_rhs1(a,b)); break;
          case 4: apply_j0740_chi_ko<4>(cctkGH,gf_At1(a,b),gf_betaG1,gf_At_rhs1(a,b)); break;
          case 5: apply_j0740_chi_ko<5>(cctkGH,gf_At1(a,b),gf_betaG1,gf_At_rhs1(a,b)); break;
          case 6: apply_j0740_chi_ko<6>(cctkGH,gf_At1(a,b),gf_betaG1,gf_At_rhs1(a,b)); break;
          default: CCTK_ERROR("Invalid J0740 tensor component");
        }
      } else
#endif
        apply_upwind_diss(cctkGH, gf_At1(a, b), gf_betaG1, gf_At_rhs1(a, b));'''
old_beta='    apply_upwind_diss(cctkGH, gf_betaG1(a), gf_betaG1, gf_betaG_rhs1(a));'
assert t.count(old_beta)==1
new_beta=old_beta+r'''
#if !defined(__CUDACC__) && !defined(__HIPCC__)
  // Add a fixed coordinate-gauge source, not an Einstein or matter source.
  if (const char *gauge_mode=std::getenv("J0740_STATIONARY_SHIFT_GAUGE")) {
    const char *at_mode=std::getenv("J0740_WELL_BALANCED_AT_KO");
    if (std::strcmp(gauge_mode,"1")!=0 || !ref_ko || std::strcmp(ref_ko,"1")!=0 ||
        !at_mode || std::strcmp(at_mode,"1")!=0)
      CCTK_ERROR("Invalid J0740 stationary shift gauge mode");
    apply_j0740_stationary_shift_gauge<0>(cctkGH,gf_betaG_rhs1(0));
    apply_j0740_stationary_shift_gauge<1>(cctkGH,gf_betaG_rhs1(1));
    apply_j0740_stationary_shift_gauge<2>(cctkGH,gf_betaG_rhs1(2));
  }
#endif
'''
t="#include <cstdlib>\n#include <cstring>\n"+t.replace(b,branch).replace(old_at,new_at).replace(old_beta,new_beta)
(root/"j0740_ko_equilibrium.hxx").write_text(Path(__file__).with_name("j0740_ko_equilibrium.hxx").read_text())
deriv.write_text(s);rhs.write_text(t)
