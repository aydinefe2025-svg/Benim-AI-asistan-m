#include "j0740_stage_phys_trace.hxx"
#include <cassert>
#include <limits>
using j0740stage::Rx;
int main(){
 Rx off(false); assert(off.points.empty()&&off.sum().cells==0);
 Rx on(true); auto* raw=on.points.data();
 for(int z=Rx::lo;z<=Rx::hi;++z)for(int y=Rx::lo;y<=Rx::hi;++y)for(int x=Rx::lo;x<=Rx::hi;++x)
  Rx::put(raw,.75*x-24,.75*y-24,.75*z-24,{2,1,2,2,3,2,3,6,1});
 Rx::put(raw,72.,0.,0.,{20,1,2,2,3,2,3,6,1});
 Rx::put(raw,0.02,0.,0.,{20,1,2,2,3,2,3,6,1});
 auto s=on.sum();assert(s.cells==59*59*59&&!s.bad&&!s.missing&&s.hs==4.L*s.cells&&s.ms==9.L*s.cells&&s.ss==49.L*s.cells);
 assert(s.core_ms+s.ext_ms==s.ms);
 const auto reference=on.points;
 auto zero=on.split(reference); assert(zero.dh2==0&&zero.dm2==0);
 auto &p=raw[Rx::index(32,32,32)];
 p.h+=2; p.mx+=3; p.e+=.125; p.sx-=.375;
 auto d=on.split(reference);
 assert(d.dh2==4&&d.dm2==9);
 assert(d.h_src<0&&d.h_geom>4&&d.m_src>9&&d.m_geom<0);
 assert(std::abs(d.h_src+d.h_geom-d.dh2)<1e-15L);
 assert(std::abs(d.m_src+d.m_geom-d.dm2)<1e-15L);
 p=reference[Rx::index(32,32,32)];
 raw[Rx::index(32,32,32)].seen=0;
 assert(on.sum().missing==1);
 raw[Rx::index(32,32,32)]={std::numeric_limits<double>::quiet_NaN(),1,2,2,3,2,3,6,1};
 assert(on.sum().bad==1);
}
