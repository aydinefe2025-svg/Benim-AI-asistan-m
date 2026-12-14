#pragma once
#include <array>
#include <atomic>
#include <cstdlib>
#include <cstring>
#include <bit>
#include <cstdint>
#include <cmath>
#include <cstddef>
#include <cstdio>
#include <stdexcept>
#include <vector>

namespace j0740stage {
// Thread-safe disjoint writes for unique, single-box SIMD lanes. All norms
// are evaluated later in one fixed-order serial traversal.
inline bool finite64(double x) {
  return (std::bit_cast<std::uint64_t>(x) & 0x7ff0000000000000ULL)
          != 0x7ff0000000000000ULL;
}
struct Sample {
  double h, mx, my, mz, e, sx, sy, sz;
  unsigned char seen;
};
struct Rx {
  static constexpr int n=65, lo=3, hi=61;
  std::vector<Sample> points;
  std::atomic<int> duplicates{0};
  void begin(){ points.assign(n*n*n,Sample{}); duplicates.store(0); }
  explicit Rx(bool on):points(on ? n*n*n : 0) {}
  static int index(int x,int y,int z) {return (z*n+y)*n+x;}
  static int lattice(double x) {
    const double q=(x+24.)/.75;
    if (!finite64(q) || q<-1. || q>66.) return -1;
    const int i=static_cast<int>(std::lround(q));
    return (i>=0&&i<n&&std::abs(q-i)<1e-10)?i:-1;
  }
  static void put(Sample *dest, double x,double y,double z,Sample s,std::atomic<int> *duplicates = nullptr) {
    if (!dest) return;
    const int i=lattice(x),j=lattice(y),k=lattice(z);
    if (i<lo||i>hi||j<lo||j>hi||k<lo||k>hi) return;
    auto &slot=dest[index(i,j,k)];
    if (duplicates && std::atomic_ref<unsigned char>(slot.seen).exchange(1, std::memory_order_relaxed)) {
      ++*duplicates;
      return;
    }
    // Do not copy the ownership flag with a non-atomic access.
    slot.h=s.h; slot.mx=s.mx; slot.my=s.my; slot.mz=s.mz;
    slot.e=s.e; slot.sx=s.sx; slot.sy=s.sy; slot.sz=s.sz;
    if (!duplicates) slot.seen=s.seen;
  }
  struct Stats {
    long double hs=0.,ms=0.,es=0.,ss=0.,core_ms=0.,ext_ms=0.;
    int cells=0,bad=0,missing=0;
  };
  struct Split {
    // Sum of projections onto the change in the original residual.
    // source + geometry == residual norm squared (within roundoff).
    long double dh2=0, dm2=0, h_src=0, h_geom=0, m_src=0, m_geom=0;
  };
  Split split(const std::vector<Sample> &start) const {
    if (start.size()!=points.size() || start.empty())
      throw std::invalid_argument("stage baseline grid mismatch");
    Split out;
    constexpr long double pi=3.141592653589793238462643383279502884L;
    for(int z=lo;z<=hi;++z)for(int y=lo;y<=hi;++y)for(int x=lo;x<=hi;++x){
      const int i=index(x,y,z);
      const auto &a=start[i];
      const auto &b=points[i];
      const long double dh=(long double)b.h-a.h;
      const long double eh=-16*pi*((long double)b.e-a.e);
      out.dh2+=dh*dh;
      out.h_src+=dh*eh;
      out.h_geom+=dh*(dh-eh);
      const std::array<double,3> am{a.mx,a.my,a.mz}, bm{b.mx,b.my,b.mz},
                                 as{a.sx,a.sy,a.sz}, bs{b.sx,b.sy,b.sz};
      for(int j=0;j<3;++j){
        const long double dm=(long double)bm[j]-am[j];
        const long double sm=-8*pi*((long double)bs[j]-as[j]);
        out.dm2+=dm*dm;
        out.m_src+=dm*sm;
        out.m_geom+=dm*(dm-sm);
      }
    }
    return out;
  }
  Stats sum()const {
    Stats out;
    if(points.empty())return out;
    for(int z=lo;z<=hi;++z)for(int y=lo;y<=hi;++y)for(int x=lo;x<=hi;++x){
      const auto &s=points[index(x,y,z)];
      if(!s.seen){++out.missing;continue;}
      ++out.cells;
      for(double v:{s.h,s.mx,s.my,s.mz,s.e,s.sx,s.sy,s.sz})
        if(!finite64(v)) ++out.bad;
      const long double mm=(long double)s.mx*s.mx+(long double)s.my*s.my+(long double)s.mz*s.mz;
      out.hs+=(long double)s.h*s.h;out.ms+=mm;
      out.es+=(long double)s.e*s.e;
      out.ss+=(long double)s.sx*s.sx+(long double)s.sy*s.sy+(long double)s.sz*s.sz;
      const double rx=.75*(x-32),ry=.75*(y-32),rz=.75*(z-32);
      (rx*rx+ry*ry+rz*rz<=11.5*11.5?out.core_ms:out.ext_ms)+=mm;
    }
    return out;
  }
};
inline Rx& stage(){static Rx s(false); return s;}
inline bool enabled(){
 const auto one=[](const char *n){const auto *p=std::getenv(n);return p&&std::strcmp(p,"1")==0;};
 return one("J0740_PHYS_STAGE_AUDIT") && one("J0740_ENABLE_DYNAMIC_CANDIDATE");
}
}
