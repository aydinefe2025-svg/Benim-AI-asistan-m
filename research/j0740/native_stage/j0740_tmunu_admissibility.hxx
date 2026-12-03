#pragma once
#include <cstdint>
#include <cstring>
#include <limits>
namespace j0740_tmunu_guard {
// IEEE binary64 finite check remains valid with the pinned -ffast-math build.
inline bool finite64(double x){static_assert(sizeof(double)==8&&std::numeric_limits<double>::is_iec559,"binary64 required");std::uint64_t bits;std::memcpy(&bits,&x,sizeof(bits));return (bits&UINT64_C(0x7ff0000000000000))!=UINT64_C(0x7ff0000000000000);}
inline bool valid(double rho,double eps,double p){return finite64(rho)&&finite64(eps)&&finite64(p)&&rho>0&&eps>=0&&p>=0;}
inline bool use_second(double rho,double eps,double p){return !valid(rho,eps,p);}
}
