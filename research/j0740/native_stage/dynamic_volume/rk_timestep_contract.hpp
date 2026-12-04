#pragma once
#include <cmath>
#include <cstdint>
#include <cstring>
#include <limits>
namespace j0740_time {
inline bool finite64(double x) noexcept {
 static_assert(sizeof(double)==sizeof(std::uint64_t)&&std::numeric_limits<double>::is_iec559,"binary64 required");
 std::uint64_t b; std::memcpy(&b,&x,sizeof b); return (b & UINT64_C(0x7ff0000000000000))!=UINT64_C(0x7ff0000000000000);
}
// Absent switch preserves the exact historical 64^3 / 0.1875 step.
// Only explicit 2 or 4 substeps on the same physical interval are permitted.
inline int substeps(const char* v) noexcept {
 if (!v || std::strcmp(v,"1")==0) return 1;
 if (std::strcmp(v,"2")==0) return 2;
 if (std::strcmp(v,"4")==0) return 4;
 return 0;
}
inline constexpr double base_dt=.1875;
inline bool valid_dt(int n,double dt) noexcept {
 return (n==1||n==2||n==4)&&finite64(dt)&&dt==base_dt/n;
}
inline bool stage_time(double time,double start,double dt,int stage) noexcept {
 if(stage<0||stage>3||!finite64(time)||!finite64(start)||!finite64(dt)||dt<=0.) return false;
 constexpr double offset[]={0.,.5,.5,1.};
 const double expected=start+dt*offset[stage];
 return finite64(expected)&&std::abs(time-expected)<1e-12;
}
inline bool next_start(double time,double previous,double dt,bool first) noexcept {
 if(!finite64(time)||!finite64(previous)||!finite64(dt)||dt<=0.)return false;
 const double target=first?0.:previous+dt;
 return finite64(target)&&std::abs(time-target)<1e-12;
}
}
