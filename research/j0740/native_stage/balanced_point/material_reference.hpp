#pragma once
#include "live_grid_stage.hpp"
namespace j0740 {
// The reference is a reconstruction anchor, not the evolved state. Retain
// initial comoving density and covariant h*W*v_i while transporting its
// moments into the *current* spatial metric. Current lapse/shift still
// enter the coordinate tensor and fluxes, not the choice of density anchor.
inline V transport_cold_reference(const ReferenceEOS& ref,const Geometry& anchor,
                                  const Geometry& current,V3 x) {
 const V u=ref.ref(anchor,x);
 if(anchor.g==current.g) return u;
 V3 v{(anchor.beta[0]-ref.om*x[1])/anchor.alpha,
      (anchor.beta[1]+ref.om*x[0])/anchor.alpha,anchor.beta[2]/anchor.alpha};
 const double speed2=dot(v,mv(anchor.g,v));
 require(speed2>=0&&speed2<1,"composition anchor not timelike");
 const double rho=(u[1]==0&&u[2]==0&&u[3]==0 && u[0]==anchor.mu*1e-12)
                    ? 1e-12 : u[0]/anchor.mu*std::sqrt(1-speed2);
 const auto c=ref.e.state(rho);
 const V3 q{u[1]/u[0],u[2]/u[0],u[3]/u[0]};
 return evaluate(ref.e,Node{current.gi,current.mu,0.,{},{}},
                 Primitive{rho,0.,1+c.ec+c.pc/rho,q});
}
inline Geometry reference_geometry(const std::array<G16,64>& stencil, const QuadPoint& quad) {
 G16 v{};
 for(size_t i=0;i<64;++i)for(int j=0;j<10;++j)v[j]+=quad.b[i]*stencil[i][j];
 Geometry g{};g.alpha=v[0];g.beta={v[1],v[2],v[3]};g.g=symmetric(v.data()+4);
 auto inv=inverse(g.g);g.mu=inv.first;g.gi=inv.second;
 return g;
}
inline void apply_material_reference(StageCell& c,const Snapshot& base,const ReferenceEOS& re,
                                     const Rules& r,I3 id) {
 I3 off{};for(int j=0;j<3;++j)off[j]=id[j]==0?0:id[j]==63?-2:-1;
 const bool edge=off!=I3{-1,-1,-1};
 std::array<G16,64> st{};size_t k=0;
 for(int a=0;a<4;++a)for(int b=0;b<4;++b)for(int d=0;d<4;++d)
   st[k++]=base.vert({id[0]+off[0]+a,id[1]+off[1]+b,id[2]+off[2]+d});
 c.Rbar={};k=0;
 auto put=[&](const QuadPoint& orig) {
   auto& p=c.points.at(k); auto q=edge?quadrature_node(orig.x,orig.w,off):orig;
   V3 x{};for(int j=0;j<3;++j)x[j]=-24+Snapshot::dx*(id[j]+q.x[j]);
   p.ref=transport_cold_reference(re,reference_geometry(st,q),p.g,x);
   if(k<c.nvolume)for(int j=0;j<5;++j)c.Rbar[j]+=p.w*p.ref[j];
   ++k;
 };
 const auto& vol=r.vol[base.refine[Snapshot::index(id,64)]!=0];
 require(vol.size()==c.nvolume,"material reference requires same quadrature");
 for(const auto& q:vol)put(q);
 for(const auto& face:r.face)for(const auto& q:face)put(q);
 for(;k<c.points.size();){
   const auto& p=c.points.at(k);
   require(p.w==0.,"extra source points need zero volume weight");
   put(quadrature_node(p.x,0.));
 }
}
}
