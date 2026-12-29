"""Fail-closed CPU-only t=0 integration experiment; no hydrodynamic evolution."""
import sys,hashlib,pathlib
root=pathlib.Path(sys.argv[1])/'AsterX/src'
pins={'prim2con.cxx':'b9810f2111c07d95ab62e1186c59ed4fe5bd6f91','con2prim.cxx':'60f2eee093fe6b938f97cf6240b9e41ccf72ad47','check_prims.cxx':'fb741df7cb5e5f5ddb3c28d369a43d0fb10ab2dd','rhs.cxx':'2611afa0b3a0796287604d5cf2ff51b8245cc632'}
def blob(b):return hashlib.sha1(f'blob {len(b)}\0'.encode()+b).hexdigest()
src={p:(root/p).read_bytes() for p in pins}
for p,b in src.items():assert blob(b)==pins[p],(p,blob(b),pins[p])
def replace(s,old,new):
    assert s.count(old)==1,(old,s.count(old))
    return s.replace(old,new)
texts={p:b.decode() for p,b in src.items()}
old='''const smat<CCTK_REAL, 3> g{calc_avg_v2c(gxx, p), calc_avg_v2c(gxy, p),
                                   calc_avg_v2c(gxz, p), calc_avg_v2c(gyy, p),
                                   calc_avg_v2c(gyz, p), calc_avg_v2c(gzz, p)};'''
new='''const auto jmetric=j0740_cell_metric(gxx,gxy,gxz,gyy,gyz,gzz,p);
        const auto &g=jmetric.g;'''
for p in ('prim2con.cxx','check_prims.cxx'):
    texts[p]=replace(texts[p],old,new)
    texts[p]=replace(texts[p],'namespace AsterX {','#include "j0740_native_volume.hxx"\n\nnamespace AsterX {')
texts['prim2con.cxx']=replace(texts['prim2con.cxx'],'prim2con(g, pv, cv);','prim2con(g, pv, cv);\n        if(jmetric.selected) j0740_scale_hydro(cv,jmetric.point_to_volume);')
s=texts['con2prim.cxx']
s=replace(s,'namespace AsterX {','#include "j0740_native_volume.hxx"\n\nnamespace AsterX {')
s=replace(s,'''const smat<CCTK_REAL, 3> glo(
        [&](int i, int j) ARITH_INLINE { return calc_avg_v2c(gf_g(i, j), p); });''','''const auto jmetric=j0740_cell_metric(gf_g(0,0),gf_g(0,1),gf_g(0,2),gf_g(1,1),gf_g(1,2),gf_g(2,2),p);
    const auto &glo=jmetric.g;''')
s=replace(s,'    // Undensitized magnetic fields','    if(jmetric.selected) j0740_scale_hydro(cv,1/jmetric.point_to_volume);\n\n    // Undensitized magnetic fields')
s=replace(s,'    // Write back cv','    if(jmetric.selected) j0740_scale_hydro(cv,jmetric.point_to_volume);\n\n    // Write back cv')
s=replace(s,'volform(p.I) = sqrt_detg;','volform(p.I) = jmetric.proper_measure;')
s=replace(s,'''if (con2prim_flag(p.I) != CCTK_REAL(C2P_FAIL))
          return;''','''if (con2prim_flag(p.I) != CCTK_REAL(C2P_FAIL))
          return;
        if(p.x*p.x+p.y*p.y+p.z*p.z<=11.5*11.5)
          CCTK_ERROR("J0740 volume C2P failed; preflight rejected");''')
texts['con2prim.cxx']=s
texts['rhs.cxx']=replace(texts['rhs.cxx'],'extern "C" void AsterX_RHS(CCTK_ARGUMENTS) {','extern "C" void AsterX_RHS(CCTK_ARGUMENTS) {\n  CCTK_ERROR("J0740 experimental volume preflight: evolution is disabled");')
headers={'volume_metric_live.hpp':'''#pragma once
#include <array>
#include <cmath>
#include <stdexcept>
namespace j0740 {
using Sym=std::array<double,6>;
using Stencil=std::array<Sym,64>;
using Metric=std::array<double,7>;
inline double det(const Sym& g){return g[0]*(g[3]*g[5]-g[4]*g[4])-g[1]*(g[1]*g[5]-g[2]*g[4])+g[2]*(g[1]*g[4]-g[2]*g[3]);}
inline Metric volume_metric(const Stencil& a){
  constexpr int N=6;
  constexpr std::array<double,N> q{.033765242898423975,.16939530676686776,.38069040695840156,.61930959304159849,.83060469323313224,.96623475710157603};
  constexpr std::array<double,N> w{.08566224618958517,.18038078652406930,.23395696728634552,.23395696728634552,.18038078652406930,.08566224618958517};
  static const auto l=[q](){std::array<std::array<double,4>,N> l{}; for(int k=0;k<N;k++)for(int i=0;i<4;i++){l[k][i]=1.;for(int j=0;j<4;j++)if(i!=j)l[k][i]*=(q[k]-(j-1))/double(i-j);}return l;}();
  std::array<Sym,N*4*4> b{};std::array<Sym,N*N*4> c{};
  for(int i=0;i<N;i++)for(int j=0;j<4;j++)for(int k=0;k<4;k++)for(int v=0;v<4;v++)for(int s=0;s<6;s++)b[16*i+4*j+k][s]+=l[i][v]*a[16*v+4*j+k][s];
  for(int i=0;i<N;i++)for(int j=0;j<N;j++)for(int k=0;k<4;k++)for(int v=0;v<4;v++)for(int s=0;s<6;s++)c[4*(N*i+j)+k][s]+=l[j][v]*b[16*i+4*v+k][s];
  Metric out{};
  for(int i=0;i<N;i++)for(int j=0;j<N;j++)for(int k=0;k<N;k++){
    Sym m{};for(int v=0;v<4;v++)for(int s=0;s<6;s++)m[s]+=l[k][v]*c[4*(N*i+j)+v][s];
    const double d=det(m);if(!(m[0]>0&&m[0]*m[3]-m[1]*m[1]>0&&d>0&&std::isfinite(d)))throw std::domain_error("invalid interpolated metric");
    const double measure=w[i]*w[j]*w[k]*std::sqrt(d);out[6]+=measure;for(int s=0;s<6;s++)out[s]+=measure*m[s];
  }
  for(int s=0;s<6;s++)out[s]/=out[6];
  return out;
}
}
''','j0740_native_volume.hxx':'''// Experimental nonmagnetized CPU t=0 preflight only. Not an evolution method.
#pragma once
#if defined(__CUDACC__) || defined(__HIPCC__)
#error "J0740 volume preflight is CPU only"
#endif
#include "aster_utils.hxx"
#include "volume_metric_live.hpp"
namespace AsterX {
struct J0740CellMetric {
  Arith::smat<CCTK_REAL,3> g;
  CCTK_REAL proper_measure;
  CCTK_REAL point_to_volume;
  bool selected;
};
template<class F>
inline J0740CellMetric j0740_cell_metric(const F &xx,const F &xy,const F &xz,
    const F &yy,const F &yz,const F &zz,const Loop::PointDesc &p) {
  const bool selected=p.x*p.x+p.y*p.y+p.z*p.z<=11.5*11.5;
  if(!selected) {
    const Arith::smat<CCTK_REAL,3> g{AsterUtils::calc_avg_v2c(xx,p),AsterUtils::calc_avg_v2c(xy,p),AsterUtils::calc_avg_v2c(xz,p),AsterUtils::calc_avg_v2c(yy,p),AsterUtils::calc_avg_v2c(yz,p),AsterUtils::calc_avg_v2c(zz,p)};
    return {g,std::sqrt(AsterUtils::calc_det(g)),1,false};
  }
  j0740::Stencil a{};
  for(int i=-1;i<=2;i++)for(int j=-1;j<=2;j++)for(int k=-1;k<=2;k++) {
    const auto idx=p.I+i*p.DI[0]+j*p.DI[1]+k*p.DI[2];
    a[16*(i+1)+4*(j+1)+(k+1)]={xx(idx),xy(idx),xz(idx),yy(idx),yz(idx),zz(idx)};
  }
  const auto m=j0740::volume_metric(a);
  const Arith::smat<CCTK_REAL,3> g{m[0],m[1],m[2],m[3],m[4],m[5]};
  const CCTK_REAL scale=m[6]/std::sqrt(AsterUtils::calc_det(g));
  if(!(std::isfinite(scale)&&scale>0)) CCTK_ERROR("J0740 invalid volume measure");
  return {g,m[6],scale,true};
}
template<class U> inline void j0740_scale_hydro(U &cv,CCTK_REAL factor) {
  if(cv.dBvec(0)!=0||cv.dBvec(1)!=0||cv.dBvec(2)!=0)
    CCTK_ERROR("J0740 preflight requires zero magnetic field");
  cv.dens*=factor;cv.mom*=factor;cv.tau*=factor;cv.DYe*=factor;cv.DEnt*=factor;
}
}
'''}
for p in headers:assert not (root/p).exists(),p
for p,s in {**texts,**headers}.items():
    (root/p).write_text(s)
    print(p,hashlib.sha256(s.encode()).hexdigest(),flush=True)
print('SOURCE_PATCH_APPLIED_T0_ONLY')
