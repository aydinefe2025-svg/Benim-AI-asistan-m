#pragma once
#include "cold_base.hpp"
#include "entropy_recovery.hpp"
namespace j0740 {
// Live spatial measure: same tensor quadrature and one-sided stencil as RHS.
inline double stage_measure(const Snapshot&s,I3 id,const Basis* bs,const std::vector<double>&w){
 using S6=std::array<double,6>;int Q=w.size(),ox=off(id[0]),oy=off(id[1]),oz=off(id[2]);auto&X=bs[ox+2];auto&Y=bs[oy+2];auto&Z=bs[oz+2];
 S6 st[4][4][4],x[16][4][4]{},xy[16][16][4]{};
 for(int i=0;i<4;++i)for(int j=0;j<4;++j)for(int k=0;k<4;++k)std::copy_n(s.vert({id[0]+ox+i,id[1]+oy+j,id[2]+oz+k}).begin()+4,6,st[i][j][k].begin());
 for(int i=0;i<Q;++i)for(int j=0;j<4;++j)for(int k=0;k<4;++k)for(int z=0;z<4;++z)for(int t=0;t<6;++t)x[i][j][k][t]+=X.l[i][z]*st[z][j][k][t];
 for(int i=0;i<Q;++i)for(int j=0;j<Q;++j)for(int k=0;k<4;++k)for(int z=0;z<4;++z)for(int t=0;t<6;++t)xy[i][j][k][t]+=Y.l[j][z]*x[i][z][k][t];
 double mu=0;for(int i=0;i<Q;++i)for(int j=0;j<Q;++j)for(int k=0;k<Q;++k){S6 g{};for(int z=0;z<4;++z)for(int t=0;t<6;++t)g[t]+=Z.l[k][z]*xy[i][j][z][t];mu+=w[i]*w[j]*w[k]*inverse(symmetric(g.data())).first;}require(mu>0&&std::isfinite(mu),"bad stage measure");return mu;
}
inline std::vector<double> stage_measures(const Snapshot&s){Basis vb0[]={Basis(-2,false),Basis(-1,false),Basis(0,false)},vb1[]={Basis(-2,true),Basis(-1,true),Basis(0,true)};auto w0=rule(false).w,w1=rule(true).w;std::vector<double> mu(NC);int bad=0;
#pragma omp parallel for schedule(dynamic,32) reduction(+:bad)
 for(int i=0;i<NC;++i){try{require(s.refine[i]<=1,"mask");mu[i]=stage_measure(s,idof(i),s.refine[i]?vb1:vb0,s.refine[i]?w1:w0);}catch(...){++bad;}}
 require(!bad,"live stage measures failed");return mu;}
inline std::vector<V7> normalize_initial_storage(const Snapshot&s,const std::vector<double>&mu){require(mu.size()==NC,"measure shape");auto out=s.u;for(int i=0;i<NC;++i){if(volume_selected(idof(i)))continue;double f=mu[i]/point_measure(s,idof(i));require(f>0&&std::isfinite(f),"invalid initial storage factor");for(auto&v:out[i])v*=f;}return out;}
// Evolved volume moments are recovered using CURRENT stage geometry, with every
// correction explicitly accounted for; no stale primitive density rescaling.
struct RecoveredStage{std::vector<V7> u,correction;std::vector<Primitive> primitive;std::vector<double> mu;std::vector<unsigned char> mode;double max_moment_error=0,max_roundoff_thermal=0;};
inline RecoveredStage recover_stage(const EOS&e,const Snapshot&s,double C,double om){
 RecoveredStage o;o.mu=stage_measures(s);o.u.resize(NC);o.correction.resize(NC);o.primitive.resize(NC);o.mode.resize(NC);ReferenceEOS re(e,C,om);Rules rules;auto ca=e.state(1e-12);const double cut=1e-12*(1+1e-5);int bad=0;double err=0,roundoff=0;
#pragma omp parallel for schedule(dynamic,16) reduction(+:bad) reduction(max:err,roundoff)
 for(int i=0;i<NC;++i){try{auto u=s.u[i];for(double a:u)require(std::isfinite(a),"nonfinite RK state");require(u[0]>0&&u[6]>=0&&u[6]<=u[0],"invalid RK mass or Ye");double mu=o.mu[i];if(u[5]<0){double bound=-u[5]/u[0]*std::pow(u[0]/mu,.75)/.75;require(bound<=1e-10,"negative entropy exceeds existing thermal tolerance");roundoff=std::max(roundoff,bound);u[5]=0;}
 auto reset=[&](){double D=mu*1e-12;o.u[i]={D,0,0,0,D*ca.ec,0,.5*D};o.primitive[i]={1e-12,0,1+ca.ec+ca.pc/1e-12,{0,0,0}};o.mode[i]=4;};
 if(u[0]/mu<=cut)reset();else{auto id=idof(i);auto c=make_cell(s,id,re,rules,true);std::vector<Node> nodes;nodes.reserve(c.nvolume);for(size_t j=0;j<c.nvolume;++j){auto&p=c.points[j];nodes.push_back({p.g.gi,p.g.mu,p.w,p.ref,p.x});}
 Primitive p{};bool ent=false;try{p=solve(e,nodes,{u[0],u[1],u[2],u[3],u[4]});}catch(const std::domain_error&x){if(std::string(x.what())!="subcold moment"&&std::string(x.what())!="unbracketed energy")throw;auto v=recover_entropy(e,nodes,u);u=v.volume;ent=true;p=solve(e,nodes,{u[0],u[1],u[2],u[3],u[4]});p.rho=v.rho;p.eth=v.eth;auto cs=e.state(p.rho);p.h=1+cs.ec+cs.pc/p.rho+1.75*p.eth;}
 if(p.rho<=cut)reset();else{V v{};for(const auto&n:nodes){auto a=evaluate(e,n,p);for(int k=0;k<5;++k)v[k]+=n.w*a[k];}double d=0;for(int k=0;k<5;++k)d=std::max(d,std::abs(v[k]-u[k])/u[0]);require(d<1e-10,"volume moment recovery mismatch");err=std::max(err,d);o.u[i]=u;o.primitive[i]=p;o.mode[i]=ent?3:1;}}
 for(int k=0;k<7;++k)o.correction[i][k]=o.u[i][k]-s.u[i][k];
 }catch(const std::exception&x){++bad;
#pragma omp critical
 std::cerr<<"stage cell "<<i<<" "<<x.what()<<'\n';}}
 require(!bad,"live geometry volume C2P failed");o.max_moment_error=err;o.max_roundoff_thermal=roundoff;return o;}
}
