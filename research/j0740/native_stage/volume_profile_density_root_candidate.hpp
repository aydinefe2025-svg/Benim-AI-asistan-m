#pragma once
#include <array>
#include <vector>
#include <cmath>
#include <algorithm>
#include <stdexcept>
#include <fstream>
#include <sstream>
#include <string>
#include <limits>
namespace j0740 {
using V=std::array<double,5>;using V3=std::array<double,3>;using M=std::array<double,9>;
inline void require(bool yes,const char* msg){if(!yes)throw std::domain_error(msg);}
inline double dot(const V3&a,const V3&b){double s=0;for(int j=0;j<3;++j)s+=a[j]*b[j];return s;}
inline V3 mv(const M&a,const V3&b){V3 c{};for(int j=0;j<3;++j)for(int k=0;k<3;++k)c[j]+=a[3*j+k]*b[k];return c;}
struct EOS{
 std::vector<double> e,g;double xmin=std::log10(1e-14),xmax=std::log10(.002721),dx;
 explicit EOS(const std::string&path){std::ifstream f(path);require(bool(f),"missing EOS");std::string line;while(std::getline(f,line)){std::istringstream s(line);double a,b,c;std::string extra;if((s>>a>>b>>c)&&!(s>>extra)){e.push_back(a);g.push_back(b);}}require(e.size()==262145,"wrong EOS rows");dx=(xmax-xmin)/(e.size()-1);}
 struct State{double ec,pc,de,dp;};
 State state(double r)const{const auto x=std::log10(r);require(std::isfinite(x)&&x>=xmin&&x<=xmax,"rho outside EOS");double u=(x-xmin)/dx;size_t i=std::min(size_t(u),e.size()-2);double t=std::clamp(u-i,0.,1.);double ec=e[i]+t*(e[i+1]-e[i]),gam=g[i]+t*(g[i+1]-g[i]),pc=std::pow(r,gam);return {ec,pc,(e[i+1]-e[i])/(dx*r*std::log(10.)),pc/r*(gam+x*(g[i+1]-g[i])/dx)};}
};
// The EOS is tabulated in rest density, not Lorentz-densitized D/mu.
// Intersect the original h interval with the actual admissible rest-density interval.
template<class Density> inline std::pair<double,double> enthalpy_domain(const EOS&e,Density density){double lo=1.,hi=4.;auto x=[&](double h){return std::log10(density(h));};require(std::isfinite(x(lo))&&std::isfinite(x(hi))&&x(lo)<=x(hi),"invalid density map");require(x(hi)>=e.xmin&&x(lo)<=e.xmax,"no EOS rest density in enthalpy bracket");if(x(lo)<e.xmin){double a=lo,b=hi;for(int i=0;i<60;++i){double m=(a+b)*.5;if(x(m)<e.xmin)a=m;else b=m;}lo=b;}if(x(hi)>e.xmax){double a=lo,b=hi;for(int i=0;i<60;++i){double m=(a+b)*.5;if(x(m)>e.xmax)b=m;else a=m;}hi=a;}require(lo<hi&&x(lo)>=e.xmin&&x(hi)<=e.xmax,"empty EOS enthalpy intersection");return {lo,hi};}
struct Node { M gi;double mu,w;V r;V3 x;};
struct Primitive{double rho,eth,h;V3 q;};
inline V evaluate(const EOS&e,const Node&n,const Primitive&p){double W=std::sqrt(1+dot(p.q,mv(n.gi,p.q))/(p.h*p.h));auto c=e.state(p.rho);double pr=c.pc+.75*p.rho*p.eth;double D=n.mu*p.rho*W;return {D,D*p.q[0],D*p.q[1],D*p.q[2],n.mu*(p.rho*p.h*W*W-pr)-D};}
inline Primitive solve(const EOS&e,const std::vector<Node>&n,const V&U){require(U[0]>0&&std::isfinite(U[0]),"invalid density moment");V3 q{U[1]/U[0],U[2]/U[0],U[3]/U[0]};std::vector<double>A(n.size());double B=0,bar=0;for(size_t k=0;k<n.size();++k){A[k]=dot(q,mv(n[k].gi,q));require(A[k]>=0&&std::isfinite(A[k])&&n[k].mu>0,"invalid metric");B+=n[k].w*n[k].mu*A[k];bar+=n[k].w*n[k].mu;}require(bar>0,"invalid measure");auto density=[&](double h){double iw=0;for(size_t k=0;k<n.size();++k)iw+=n[k].w*n[k].mu*std::sqrt(1+A[k]/(h*h));return U[0]/iw;};auto fn=[&](double h){double r=density(h);auto c=e.state(r);double eth=(h-1-c.ec-c.pc/r)/1.75,pr=c.pc+.75*r*eth;return std::pair<double,Primitive>{r*h*(bar+B/(h*h))-bar*pr,{r,eth,h,q}};};double target=U[0]+U[4];auto bounds=enthalpy_domain(e,density);double lo=bounds.first,hi=bounds.second;require(fn(lo).first<=target+1e-18&&fn(hi).first>=target,"unbracketed energy");for(int i=0;i<55;++i){double mid=(lo+hi)/2;if(fn(mid).first>target)hi=mid;else lo=mid;}auto p=fn((lo+hi)/2).second;require(p.eth>=-1e-10,"subcold moment");return p;}
// Validate exactly the original cold lower-bound criterion, not an energy floor.
inline bool admissible(const EOS&e,const Node&n,const V&U){for(double a:U)if(!std::isfinite(a))return false;if(!(U[0]>0&&n.mu>0))return false;double d=U[0]/n.mu;V3 q{U[1]/U[0],U[2]/U[0],U[3]/U[0]};double A=dot(q,mv(n.gi,q));if(!(A>=0&&A<1e6&&d>=1e-14))return false;try{auto density=[&](double h){return d/std::sqrt(1+A/(h*h));};auto bounds=enthalpy_domain(e,density);double h=bounds.first;auto cold_h=[&](double H){double r=density(H);auto c=e.state(r);return 1+c.ec+c.pc/r;};for(int i=0;i<10;++i){double next=cold_h(h);if(next<bounds.first||next>bounds.second)break;h=next;}
 // Retain the original fast path and physical tolerance, but finish a slowly
 // converging cold fixed point by a bracketed solve rather than rejecting it.
 if(std::abs(h-cold_h(h))>=1e-11){double lo=bounds.first,hi=bounds.second;if(lo-cold_h(lo)>0||hi-cold_h(hi)<0)return false;for(int i=0;i<60;++i){double mid=(lo+hi)*.5;if(mid-cold_h(mid)>0)hi=mid;else lo=mid;}h=(lo+hi)*.5;}
 double W=std::sqrt(1+A/(h*h)),r=d/W;auto c=e.state(r);double hc=1+c.ec+c.pc/r,emin=n.mu*(r*hc*W*W-c.pc);return std::abs(h-hc)<1e-11&&U[4]+U[0]>=emin-2e-12*U[0];}catch(const std::domain_error&){return false;}}
// Candidate: do not accept subcell moments outside the existing physical energy root bracket.
inline bool bracket_admissible(const EOS&e,const Node&n,const V&U){if(!admissible(e,n,U))return false;try{V3 q{U[1]/U[0],U[2]/U[0],U[3]/U[0]};double A=dot(q,mv(n.gi,q)),B=n.mu*A,bar=n.mu;auto fn=[&](double h){double iw=n.mu*std::sqrt(1+A/(h*h)),r=U[0]/iw;auto c=e.state(r);double eth=(h-1-c.ec-c.pc/r)/1.75,pr=c.pc+.75*r*eth;return r*h*(bar+B/(h*h))-bar*pr;};double target=U[0]+U[4];auto bounds=enthalpy_domain(e,[&](double h){return U[0]/(n.mu*std::sqrt(1+A/(h*h)));});return fn(bounds.first)<=target+1e-18&&fn(bounds.second)>=target;}catch(const std::domain_error&){return false;}}
struct Result{std::vector<V> nodes;V mean{};double theta;};
inline Result reconstruct(const EOS&e,const std::vector<Node>&n,const V&U,const V&Rbar,const std::array<V,3>&slope){Result o;o.nodes.resize(n.size());o.theta=1;if(U==Rbar){for(size_t k=0;k<n.size();++k)o.nodes[k]=n[k].r;}else{auto p=solve(e,n,U),pr=solve(e,n,Rbar);std::vector<V> F(n.size()),C(n.size());for(size_t k=0;k<n.size();++k){F[k]=evaluate(e,n[k],p);auto fr=evaluate(e,n[k],pr);for(int j=0;j<5;++j){C[k][j]=n[k].r[j]-fr[j];for(int d=0;d<3;++d)C[k][j]+=(n[k].x[d]-.5)*slope[d][j];}require(bracket_admissible(e,n[k],F[k]),"fallback not admissible");}
 auto valid=[&](double t){for(size_t k=0;k<n.size();++k){V v;for(int j=0;j<5;++j)v[j]=F[k][j]+t*C[k][j];if(!bracket_admissible(e,n[k],v))return false;}return true;};if(!valid(1)){double lo=0,hi=1;for(int it=0;it<28;++it){double mid=(lo+hi)/2;if(valid(mid))lo=mid;else hi=mid;}o.theta=lo;}
 for(size_t k=0;k<n.size();++k)for(int j=0;j<5;++j)o.nodes[k][j]=F[k][j]+o.theta*C[k][j];}
 for(size_t k=0;k<n.size();++k){require(bracket_admissible(e,n[k],o.nodes[k]),"final profile invalid");for(int j=0;j<5;++j)o.mean[j]+=n[k].w*o.nodes[k][j];}return o;}
}
