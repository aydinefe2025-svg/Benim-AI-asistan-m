#pragma once
#include "volume_profile.hpp"
namespace j0740 {
struct Geometry{double alpha;V3 beta;M g,gi,K;double mu;};
struct Fluid{V U;double rho,eps,press,E,W;V3 v,S,Su;M stress;};
inline double contract(const M&a,const M&b){double s=0;for(int i=0;i<9;++i)s+=a[i]*b[i];return s;}
inline Fluid physical(const EOS&e,const Geometry&g,const V&U){Node n{g.gi,g.mu,1.,{}, {}};require(admissible(e,n,U),"inadmissible flux state");auto p=solve(e,std::vector<Node>{n},U);auto c=e.state(p.rho);double pr=c.pc+.75*p.rho*p.eth;double W=std::sqrt(1+dot(p.q,mv(g.gi,p.q))/(p.h*p.h));V3 v=mv(g.gi,p.q);for(double &a:v)a/=p.h*W;double E=p.rho*p.h*W*W-pr,H=E+pr;V3 S=mv(g.g,v),Su=v;for(double&a:S)a*=H;for(double&a:Su)a*=H;M stress{};for(int i=0;i<3;++i)for(int j=0;j<3;++j)stress[3*i+j]=H*v[i]*v[j]+pr*g.gi[3*i+j];return {U,p.rho,c.ec+p.eth,pr,E,W,v,S,Su,stress};}
inline V flux(const Geometry&g,const Fluid&p,int j){V f=p.U;for(double&a:f)a*=g.alpha*p.v[j]-g.beta[j];f[j+1]+=g.alpha*g.mu*p.press;f[4]+=g.alpha*g.mu*p.press*p.v[j];return f;}
inline std::array<double,2> waves(const EOS&e,const Geometry&g,const Fluid&p,int j){auto c=e.state(p.rho);double cs=(c.dp+.75*(p.eps-c.ec-p.rho*c.de)+.75*p.press/p.rho)/(1+p.eps+p.press/p.rho);require(cs>0&&cs<1,"acausal sound speed");double v2=dot(p.v,mv(g.g,p.v)),vi=p.v[j],disc=(1-v2)*(g.gi[3*j+j]*(1-v2*cs)-vi*vi*(1-cs));require(disc>0&&v2<1,"invalid characteristics");double a=vi*(1-cs),b=std::sqrt(cs*disc),den=1-v2*cs;return {g.alpha*(a-b)/den-g.beta[j],g.alpha*(a+b)/den-g.beta[j]};}
inline V hlle(const EOS&e,const Geometry&g,const Fluid&l,const Fluid&r,int j){auto L=flux(g,l,j),R=flux(g,r,j);auto wl=waves(e,g,l,j),wr=waves(e,g,r,j);double a=std::min({wl[0],wr[0],0.}),b=std::max({wl[1],wr[1],0.});require(b>a,"HLLE zero denominator");V f;for(int k=0;k<5;++k)f[k]=(b*L[k]-a*R[k]+a*b*(r.U[k]-l.U[k]))/(b-a);return f;}
struct Derivative{double alpha;V3 beta;M g;};
inline V source(const Geometry&g,const Fluid&p,const std::array<Derivative,3>&d){V s{};V3 da;for(int j=0;j<3;++j){da[j]=d[j].alpha;s[j+1]=g.mu*(-p.E*d[j].alpha+dot(p.S,d[j].beta)+.5*g.alpha*contract(p.stress,d[j].g));}s[4]=g.mu*(g.alpha*contract(p.stress,g.K)-dot(p.Su,da));return s;}
}
