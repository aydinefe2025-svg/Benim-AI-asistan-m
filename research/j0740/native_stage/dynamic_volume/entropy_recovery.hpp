#pragma once
#include "stage_operator.hpp"
namespace j0740 {
// CPU, nonmagnetized, hybrid thermal EOS: DEnt = integral(D*kappa).
// This fallback uses a constant kappa = DEnt/D, preserves D,S,DYe,DEnt
// and explicitly records the changed total energy. No arbitrary energy floor.
struct EntropyRecovery {V7 volume;double rho,eth,energy_delta,max_moment_error;};
inline EntropyRecovery recover_entropy(const EOS&e,const std::vector<Node>&nodes,const V7&u){
 for(auto a:u)require(std::isfinite(a),"nonfinite entropy input");require(u[0]>0&&u[5]>=0&&u[6]>=0&&u[6]<=u[0],"inadmissible entropy fallback input");
 const double k=u[5]/u[0];const V3 q{u[1]/u[0],u[2]/u[0],u[3]/u[0]};double mu=0;std::vector<double>A(nodes.size());for(size_t i=0;i<nodes.size();++i){mu+=nodes[i].w*nodes[i].mu;A[i]=dot(q,mv(nodes[i].gi,q));require(A[i]>=0&&std::isfinite(A[i])&&nodes[i].mu>0,"entropy metric");}require(mu>0,"entropy volume");
 auto candidate=[&](double r){auto c=e.state(r);double eth=k*std::pow(r,.75)/.75,h=1+c.ec+c.pc/r+1.75*eth;double D=0;for(size_t i=0;i<nodes.size();++i)D+=nodes[i].w*nodes[i].mu*r*std::sqrt(1+A[i]/(h*h));return std::pair<double,Primitive>{D,{r,eth,h,q}};};
 double lo=1.00000000000001e-14,hi=std::min(.002721*(1-1e-14),u[0]/mu*(1+1e-14));require(lo<hi&&candidate(lo).first<=u[0]&&candidate(hi).first>=u[0],"entropy root unbracketed");for(int i=0;i<80;++i){double mid=lo+(hi-lo)*.5;if(candidate(mid).first>u[0])hi=mid;else lo=mid;}auto p=candidate(lo+(hi-lo)*.5).second;V m{};for(auto &n:nodes){auto a=evaluate(e,n,p);require(admissible(e,n,a),"entropy reconstructed state inadmissible");for(int j=0;j<5;++j)m[j]+=n.w*a[j];}double err=0;for(int j=0;j<4;++j)err=std::max(err,std::abs(m[j]-u[j])/u[0]);require(err<1e-10,"entropy recovery changed density/momentum");V7 v=u;v[4]=m[4];require(v[4]>=u[4],"entropy fallback decreased energy");auto check=solve(e,nodes,{v[0],v[1],v[2],v[3],v[4]});require(check.eth>=-1e-10,"entropy energy replay inadmissible");return {v,p.rho,p.eth,v[4]-u[4],err};}
}
