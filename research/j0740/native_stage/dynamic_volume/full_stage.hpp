#pragma once
#include "cold_base.hpp"
#include "entropy_profile.hpp"
#include <atomic>
namespace j0740 {
// One complete volume RHS on a captured, nonmagnetic 64^3 stage. For now
// physical boundary and exterior are required to be the measured cold state.
// Neither this function nor the native analysis bridge authorizes evolution.
struct FullStage {std::vector<V7> rhs,source;std::array<std::vector<V7>,3> flux;std::vector<double> measure,entropy,theta;size_t active=0,cold=0,interfaces=0;V7 norm{},budget{};double max_cold_error=0;};
inline FullStage full_stage(const EOS&e,const Snapshot&s,double C,double omega,const std::vector<unsigned char>*mode=nullptr){
  require(s.u.size()==NC&&s.vertex.size()==size_t(65*65*65)&&s.refine.size()==NC,"stage shape");
  require(!mode||mode->size()==NC,"dynamic recovery modes");ReferenceEOS re(e,C,omega);Rules rules;auto cs=e.state(1e-12);Cold ca{1e-12,cs.ec,cs.pc};
  Basis vb0[]={Basis(-2,false),Basis(-1,false),Basis(0,false)},vb1[]={Basis(-2,true),Basis(-1,true),Basis(0,true)};
  auto w0=rule(false).w,w1=rule(true).w;FullStage out;out.rhs.resize(NC);out.source.resize(NC);out.measure.resize(NC);out.entropy.resize(NC);out.theta.assign(NC,1.);
  for(auto&f:out.flux)f.resize(NF);
  std::vector<int> ids,idx(NC,-1),halo;std::vector<unsigned char> need(NC);
  for(int n=0;n<NC;++n){const auto &u=s.u[n];for(double x:u)require(std::isfinite(x),"nonfinite stage state");require(u[0]>0&&u[6]>=0&&u[6]<=u[0]&&s.refine[n]<=1,"invalid stage density or Ye");auto id=idof(n);
    bool cold=u[1]==0&&u[2]==0&&u[3]==0&&std::abs(u[4]/u[0]-ca.eps)<1e-10&&u[6]/u[0]==.5&&std::abs(.0+u[5]/u[0]*std::pow(ca.r,.75)/.75)<1e-10;
    if(mode){require((*mode)[n]==1||(*mode)[n]==3||(*mode)[n]==4,"bad stage mode");require((*mode)[n]!=4||cold,"stage recovery/atmosphere mismatch");cold=(*mode)[n]==4;}
    if(cold&&!mode&&!volume_selected(id))require(std::abs(u[0]/(point_measure(s,id)*ca.r)-1)<1e-12,"exterior density not cold floor");
    if(!cold){require(volume_selected(id),"active exterior needs dynamic boundary/storage integration");idx[n]=ids.size();ids.push_back(n);need[n]=1;for(int d=0;d<3;++d)for(int z:{-1,1}){auto q=id;q[d]+=z;need[Snapshot::index(q,N)]=1;}}
  }
  out.active=ids.size();out.cold=NC-out.active;for(int n=0;n<NC;++n)if(need[n])halo.push_back(n);
  std::vector<V> delta(NC),nodes(ids.size()*1536);std::vector<std::array<double,2>> tracers(ids.size());std::atomic<int> bad{0};
  // All cold-cell source terms and the actual proper measure are evaluated;
  // this specialization is forbidden if the recovered density differs.
double max_cold_error=0;
#pragma omp parallel for schedule(dynamic,16) reduction(max:max_cold_error)
  for(int n=0;n<NC;++n)if(idx[n]<0){try{auto id=idof(n);double mu=0;out.source[n]=coldsource(s,id,s.refine[n]?vb1:vb0,s.refine[n]?w1:w0,ca,mu);out.measure[n]=mu;double stored_mu=(mode||volume_selected(id))?mu:point_measure(s,id);double err=std::abs(s.u[n][0]/(ca.r*stored_mu)-1);require(err<1e-12,"cold volume density mismatch");max_cold_error=std::max(max_cold_error,err);}catch(...){++bad;}}
  require(!bad,"cold stage source/measure failed");out.max_cold_error=max_cold_error;
#pragma omp parallel for schedule(dynamic,4)
  for(int j=0;j<(int)halo.size();++j){int n=halo[j];try{auto c=make_cell(s,idof(n),re,rules,mode!=nullptr);for(int a=0;a<5;++a)delta[n][a]=c.U[a]-c.Rbar[a];}catch(...){++bad;}}
  require(!bad,"stage reference delta failed");
#pragma omp parallel for schedule(dynamic,4)
  for(int j=0;j<(int)ids.size();++j){int n=ids[j];try{auto id=idof(n);auto c=make_cell(s,id,re,rules,mode!=nullptr);for(int d=0;d<3;++d){auto l=id,r=id;--l[d];++r[d];auto &ld=delta[Snapshot::index(l,N)],&rd=delta[Snapshot::index(r,N)];for(int a=0;a<5;++a){double x=delta[n][a]-ld[a],y=rd[a]-delta[n][a];c.slope[d][a]=x*y>0?std::copysign(std::min(std::abs(x),std::abs(y)),x):0;}}auto p=mode&&(*mode)[n]==3?prepare_entropy_profile(e,c,s.u[n]):prepare(e,c);for(size_t k=0;k<c.nvolume;++k)out.measure[n]+=c.points[k].w*c.points[k].g.mu;out.source[n]=integrate_source(e,c,p,&out.entropy[n]);out.theta[n]=p.r.theta;tracers[j]=p.tracers;std::copy_n(p.r.nodes.begin()+c.nvolume,1536,nodes.begin()+size_t(j)*1536);}catch(...){++bad;}}
  require(!bad,"active stage profile failed");
  long interfaces=0;
#pragma omp parallel for schedule(dynamic,16) reduction(+:interfaces)
  for(int f=0;f<3*NF;++f){int d=f/NF,m=f%NF;I3 lo{};lo[d]=m%(N+1)-1;lo[(d+1)%3]=m/(N+1)%N;lo[(d+2)%3]=m/((N+1)*N);auto hi=lo;++hi[d];int L=lo[d]<0?-1:idx[Snapshot::index(lo,N)],R=hi[d]==N?-1:idx[Snapshot::index(hi,N)];try{
    if(L<0&&R<0){out.flux[d][m]=coldface(s,lo,d,vb1,w1,ca);continue;}
    require(lo[d]>=0&&hi[d]<N,"active physical boundary unsupported");
    std::array<G16,64> st{},rt{};size_t q=0;for(int i=0;i<4;++i)for(int j=0;j<4;++j)for(int k=0;k<4;++k,++q){st[q]=s.vert({lo[0]+i-1,lo[1]+j-1,lo[2]+k-1});rt[q]=s.vert({hi[0]+i-1,hi[1]+j-1,hi[2]+k-1});}
    V7 F{};for(int k=0;k<256;++k){auto l=make_point(st,rules.face[2*d+1][k],lo,re),r=make_point(rt,rules.face[2*d][k],hi,re);require(std::abs(l.w-r.w)<1e-14&&std::abs(l.g.mu-r.g.mu)<1e-12&&std::abs(l.g.alpha-r.g.alpha)<1e-12,"common face measure");for(int a=0;a<9;++a)require(std::abs(l.g.g[a]-r.g.g[a])<1e-12,"common face metric");for(int a=0;a<3;++a)require(std::abs(l.g.beta[a]-r.g.beta[a])<1e-12,"common face shift");V c{l.g.mu*ca.r,0,0,0,l.g.mu*ca.r*ca.eps};const V &uL=L<0?c:nodes[size_t(L)*1536+(2*d+1)*256+k],&uR=R<0?c:nodes[size_t(R)*1536+2*d*256+k];auto z=seven_hlle_entropy_mode(e,l.g,uL,uR,L<0?std::array<double,2>{0,.5}:tracers[L],R<0?std::array<double,2>{0,.5}:tracers[R],d,mode&&L>=0&&(*mode)[ids[L]]==3,mode&&R>=0&&(*mode)[ids[R]]==3);for(int a=0;a<7;++a)F[a]+=l.w*z[a];}out.flux[d][m]=F;if(L<0||R<0)++interfaces;
  }catch(...){++bad;}}
  require(!bad,"full stage common face failed");out.interfaces=interfaces;
  std::array<long double,7> sum{},src{},boundary{},norm{};for(int n=0;n<NC;++n){auto id=idof(n);auto v=out.source[n];for(int d=0;d<3;++d){int f=faceidx(id,d);for(int a=0;a<7;++a)v[a]+=(out.flux[d][f][a]-out.flux[d][f+1][a])/Snapshot::dx;}out.rhs[n]=v;for(int a=0;a<7;++a){require(std::isfinite(v[a]),"nonfinite full RHS");sum[a]+=v[a];src[a]+=out.source[n][a];norm[a]+=(long double)v[a]*v[a];}}
  for(int d=0;d<3;++d)for(int m=0;m<NF;++m)if(m%(N+1)==0||m%(N+1)==N){int sign=m%(N+1)==0?-1:1;for(int a=0;a<7;++a)boundary[a]+=sign*out.flux[d][m][a]/Snapshot::dx;}
  for(int a=0;a<7;++a){out.norm[a]=std::sqrt((double)norm[a]);out.budget[a]=(double)(sum[a]+boundary[a]-src[a]);require(std::abs(out.budget[a])<1e-12,"full shared-face budget failed");}
  return out;
}
}
