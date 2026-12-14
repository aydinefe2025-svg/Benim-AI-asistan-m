#pragma once
#include "live_grid_stage.hpp"
namespace j0740 {
struct PointSource{double E;V3 S;M covstress;};
inline PointSource project_source(const EOS&e,const Geometry&g,const V&u){
 auto p=physical(e,g,u);auto v=mv(g.g,p.v);M t{};
 for(int i=0;i<3;++i)for(int j=0;j<3;++j)t[3*i+j]=(p.E+p.press)*v[i]*v[j]+p.press*g.g[3*i+j];
 return {p.E,p.S,t};
}
// Add a physical cell corner as a zero-weight sample of *the same* limited profile.
// This function does not alter the stored volume. Only interior lattice cells supported.
inline void append_corner(StageCell&c,const Snapshot&s,const ReferenceEOS&e,I3 id,I3 side){
 std::array<G16,64> st{};size_t k=0;
 for(int x=-1;x<=2;++x)for(int y=-1;y<=2;++y)for(int z=-1;z<=2;++z)st[k++]=s.vert({id[0]+x,id[1]+y,id[2]+z});
 c.points.push_back(make_point(st,quadrature_node({double(side[0]),double(side[1]),double(side[2])},0.),id,e));
}
// Treat exchange differences below double-precision roundoff as the exact equilibrium.
// The physical-volume receipt is still compared against the original target.
inline StageProfile prepare_corner(const EOS&e, StageCell c){
 double diff=0.;
 for(int j=0;j<5;++j)diff=std::max(diff,std::abs(c.U[j]-c.Rbar[j]));
 const V wanted=c.U;
 if(diff<=32*std::numeric_limits<double>::epsilon()*c.U[0])c.U=c.Rbar;
 auto p=prepare(e,c);
 for(int j=0;j<5;++j)require(std::abs(p.r.mean[j]-wanted[j])/wanted[0]<1e-10,"corner profile changed volume");
 return p;
}
}
