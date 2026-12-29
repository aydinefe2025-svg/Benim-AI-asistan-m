#pragma once
#include "volume_flux.hpp"
#include <map>
#include <tuple>
namespace j0740 {
using V7=std::array<double,7>;
struct StagePoint {Geometry g; std::array<Derivative,3> d; V ref; V3 x; double w;};
struct StageCell {V U,Rbar; std::array<V,3> slope{}; std::array<double,2> tracers; std::vector<StagePoint> points; size_t nvolume;};
struct StageProfile {Result r; std::array<double,2> tracers;};
inline StageProfile prepare(const EOS& e,const StageCell& c){require(c.nvolume>0&&c.nvolume<=c.points.size(),"invalid volume count");require(c.U[0]>0,"invalid stage density");std::vector<Node> n;n.reserve(c.points.size());double w=0;for(size_t i=0;i<c.points.size();++i){const auto&p=c.points[i];double weight=i<c.nvolume?p.w:0.;w+=weight;n.push_back({p.g.gi,p.g.mu,weight,p.ref,p.x});}require(std::abs(w-1)<1e-12,"wrong volume weights");auto r=reconstruct(e,n,c.U,c.Rbar,c.slope);double err=0;for(int a=0;a<5;++a)err=std::max(err,std::abs(r.mean[a]-c.U[a])/c.U[0]);require(err<1e-10,"stage moment mismatch");for(auto q:c.tracers)require(std::isfinite(q),"nonfinite passive conservative variable");require(c.tracers[1]>=0&&c.tracers[1]<=c.U[0],"invalid electron fraction");return {std::move(r),{c.tracers[0]/c.U[0],c.tracers[1]/c.U[0]}};}
// The pinned energy-based C2P overwrites DEnt = D*kappa after a successful recovery.
// In a volume cell it must be the integral of the recovered subcell kappa,
// not the kappa of an effective cell-centred primitive.
inline double kappa(const EOS& e,const Fluid&p){return .75*(p.eps-e.state(p.rho).ec)*std::pow(p.rho,-.75);}
inline V7 seven_hlle(const EOS&e,const Geometry&g,const V&L,const V&R,const std::array<double,2>&ql,const std::array<double,2>&qr,int d){auto l=physical(e,g,L),r=physical(e,g,R);auto f=hlle(e,g,l,r,d);V7 out{};std::copy(f.begin(),f.end(),out.begin());auto wl=waves(e,g,l,d),wr=waves(e,g,r,d);double a=std::min({wl[0],wr[0],0.}),b=std::max({wl[1],wr[1],0.});require(b>a,"HLLE scalar denominator");double vl=g.alpha*l.v[d]-g.beta[d],vr=g.alpha*r.v[d]-g.beta[d];for(int k=0;k<2;++k){double sl=L[0]*(k==0?kappa(e,l):ql[k]),sr=R[0]*(k==0?kappa(e,r):qr[k]);out[5+k]=(b*sl*vl-a*sr*vr+a*b*(sr-sl))/(b-a);}return out;}
inline V7 integrate_source(const EOS&e,const StageCell&c,const StageProfile&p,double* ent=nullptr){V7 out{};if(ent)*ent=0.;for(size_t i=0;i<c.nvolume;++i){auto fl=physical(e,c.points[i].g,p.r.nodes[i]);if(ent)*ent+=c.points[i].w*p.r.nodes[i][0]*kappa(e,fl);auto f=source(c.points[i].g,fl,c.points[i].d);for(int a=0;a<5;++a)out[a]+=c.points[i].w*f[a];}return out;}
// Common face quadrature nodes are paired in a single, canonical orientation.
inline V7 integrate_face(const EOS&e,const StageCell&l,const StageProfile&lp,size_t il,const StageCell&r,const StageProfile&rp,size_t ir,size_t n,int d){V7 out{};double w=0;require(il+n<=l.points.size()&&ir+n<=r.points.size(),"face extent");for(size_t k=0;k<n;++k){auto &a=l.points[il+k];auto &b=r.points[ir+k];require(std::abs(a.w-b.w)<1e-14&&std::abs(a.g.mu-b.g.mu)<1e-12&&std::abs(a.g.alpha-b.g.alpha)<1e-12,"common face metric mismatch");for(int j=0;j<9;++j)require(std::abs(a.g.g[j]-b.g.g[j])<1e-12,"face metric mismatch");for(int j=0;j<3;++j)require(std::abs(a.g.beta[j]-b.g.beta[j])<1e-12,"face shift mismatch");w+=a.w;auto f=seven_hlle(e,a.g,lp.r.nodes[il+k],rp.r.nodes[ir+k],lp.tracers,rp.tracers,d);for(int j=0;j<7;++j)out[j]+=a.w*f[j];}require(std::abs(w-1)<1e-12,"wrong face quadrature");return out;}
}
