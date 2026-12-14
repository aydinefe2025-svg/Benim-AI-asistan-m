#pragma once
#include "entropy_recovery.hpp"
namespace j0740 {
// After an entropy-based recovery only: constant recovered specific entropy,
// homogeneous primitive profile, no equilibrium perturbation/slopes. This
// is a local lower-order fallback, never applied to energy-recovered cells.
inline StageProfile prepare_entropy_profile(const EOS&e,const StageCell&c,const V7&recovered){
 require(c.nvolume>0&&c.nvolume<=c.points.size(),"entropy volume count");require(recovered[0]>0&&recovered[5]>=0&&recovered[6]>=0&&recovered[6]<=recovered[0],"entropy profile tracers");std::vector<Node> n;for(size_t i=0;i<c.nvolume;++i){auto&p=c.points[i];n.push_back({p.g.gi,p.g.mu,p.w,p.ref,p.x});}
 V U{recovered[0],recovered[1],recovered[2],recovered[3],recovered[4]};auto p=solve(e,n,U);const auto cs=e.state(p.rho);const double k=recovered[5]/recovered[0];const double eth=k*std::pow(p.rho,.75)/.75;
 // Energy fallback fixed kappa; replay the EOS closure, not the rounded
 // energy root's tiny difference of two near-cold numbers.
 p.eth=eth;p.h=1+cs.ec+cs.pc/p.rho+1.75*eth;
 StageProfile o{};o.r.theta=0;o.tracers={k,recovered[6]/recovered[0]};o.r.nodes.reserve(c.points.size());for(size_t i=0;i<c.points.size();++i){auto&z=c.points[i];Node q{z.g.gi,z.g.mu,i<c.nvolume?z.w:0.,z.ref,z.x};auto u=evaluate(e,q,p);require(admissible(e,q,u),"entropy fallback point inadmissible");for(int j=0;j<5;++j)o.r.mean[j]+=q.w*u[j];o.r.nodes.push_back(u);}double err=0;for(int j=0;j<5;++j)err=std::max(err,std::abs(o.r.mean[j]-U[j])/U[0]);require(err<1e-10,"entropy profile moment mismatch");return o;
}
inline double entropy_profile_integral(const StageCell&c,const StageProfile&p){long double v=0;for(size_t i=0;i<c.nvolume;++i)v+=(long double)c.points[i].w*p.r.nodes[i][0]*p.tracers[0];return (double)v;}
// The same HLLE wave speeds and physical flux are used; only the entropy
// state of a fallback cell uses its explicitly advected specific entropy.
inline V7 seven_hlle_entropy_mode(const EOS&e,const Geometry&g,const V&L,const V&R,const std::array<double,2>&ql,const std::array<double,2>&qr,int d,bool fallbackL,bool fallbackR){auto out=seven_hlle(e,g,L,R,ql,qr,d);if(!fallbackL&&!fallbackR)return out;auto l=physical(e,g,L),r=physical(e,g,R);auto wl=waves(e,g,l,d),wr=waves(e,g,r,d);double a=std::min({wl[0],wr[0],0.}),b=std::max({wl[1],wr[1],0.});require(b>a,"entropy HLLE denominator");double sl=L[0]*(fallbackL?ql[0]:kappa(e,l)),sr=R[0]*(fallbackR?qr[0]:kappa(e,r));out[5]=(b*sl*(g.alpha*l.v[d]-g.beta[d])-a*sr*(g.alpha*r.v[d]-g.beta[d])+a*b*(sr-sl))/(b-a);return out;}
}
