#pragma once
#include "corner_source.hpp"
#include "entropy_profile.hpp"
#include <atomic>
namespace j0740 {
using Tensor10=std::array<double,10>;
inline Tensor10 coordinate_T(const PointSource&p,const Geometry&g){
 V3 Tb=mv(p.covstress,g.beta);
 return {g.alpha*g.alpha*p.E-2*g.alpha*dot(p.S,g.beta)+dot(g.beta,Tb),
   Tb[0]-g.alpha*p.S[0],Tb[1]-g.alpha*p.S[1],Tb[2]-g.alpha*p.S[2],
   p.covstress[0],p.covstress[1],p.covstress[2],p.covstress[4],p.covstress[5],p.covstress[8]};
}
struct CornerTable {std::vector<Tensor10> T;std::vector<unsigned char> count;size_t active=0,hotsurface=0;double max_imbalance=0.;};
inline CornerTable whole_corner(const EOS&e,const Snapshot&s,const std::vector<unsigned char>&mode,double C,double om){
 const size_t nc=s.u.size(),nv=s.vertex.size();require(nc==64*64*64&&nv==65*65*65&&mode.size()==nc,"corner shape");
 auto idof=[](size_t n){return I3{int(n%64),int(n/64%64),int(n/(64*64))};};
 ReferenceEOS ref(e,C,om); Rules rules;std::vector<size_t> active,halo;std::vector<unsigned char> need(nc);
 for(size_t n=0;n<nc;++n){
  require(mode[n]==1||mode[n]==3||mode[n]==4,"corner unexpected mode");
  if(mode[n]==4)continue;auto idx=idof(n);require(volume_selected(idx),"corner active exterior");
  active.push_back(n);need[n]=1;
  for(int k=0;k<3;++k)for(int sign:{-1,1}){auto t=idx;t[k]+=sign;need[Snapshot::index(t,64)]=1;}
 }
 for(size_t n=0;n<nc;++n)if(need[n])halo.push_back(n);
 std::vector<V> delta(nc);std::atomic<int> bad{0};
 #pragma omp parallel for schedule(dynamic,5)
 for(size_t k=0;k<halo.size();++k){
  auto n=halo[k];try{
   auto c=make_cell(s,idof(n),ref,rules,true);
   for(int i=0;i<5;++i)delta[n][i]=c.U[i]-c.Rbar[i];
  }catch(...){++bad;}
 }
 require(!bad,"corner reference halo failed");
 std::vector<std::array<Tensor10,8>> contributions(active.size());
 std::vector<double> err(active.size());
 #pragma omp parallel for schedule(dynamic,5)
 for(size_t q=0;q<active.size();++q){try{
  const auto n=active[q];auto id=idof(n);auto c=make_cell(s,id,ref,rules,true);
  for(int k=0;k<3;++k){auto l=id,h=id;--l[k];++h[k];for(int v=0;v<5;++v){
   double x=delta[n][v]-delta[Snapshot::index(l,64)][v],y=delta[Snapshot::index(h,64)][v]-delta[n][v];
   c.slope[k][v]=x*y>0?std::copysign(std::min(std::abs(x),std::abs(y)),x):0.;
  }}
  const auto start=c.points.size();
  for(int i=0;i<8;++i)append_corner(c,s,ref,id,{i&1,(i>>1)&1,i>>2});
  auto p=mode[n]==3?prepare_entropy_profile(e,c,s.u[n]):prepare_corner(e,c);
  for(int j=0;j<5;++j)err[q]=std::max(err[q],std::abs(p.r.mean[j]-c.U[j])/c.U[0]);
  for(int j=0;j<8;++j){const auto& pt=c.points[start+j];contributions[q][j]=coordinate_T(project_source(e,pt.g,p.r.nodes[start+j]),pt.g);}
 }catch(...){++bad;}}
 require(!bad,"corner actual volume projection failed");
 CornerTable out;out.T.resize(nv);out.count.resize(nv);out.active=active.size();
 auto cold=e.state(1e-12);
 // Atmosphere is an authoritative recovered state. Active corners, if any,
 // determine the nodal value; atmosphere must not dilute a physical shared node.
 for(size_t q=0;q<active.size();++q){
  auto id=idof(active[q]);for(int k=0;k<8;++k){auto n=Snapshot::index({id[0]+(k&1),id[1]+((k>>1)&1),id[2]+(k>>2)},65);
   ++out.count[n];for(int j=0;j<10;++j)out.T[n][j]+=contributions[q][k][j];}
  out.max_imbalance=std::max(out.max_imbalance,err[q]);
 }
 for(size_t n=0;n<nv;++n){
  const auto&v=s.vertex[n];Geometry g{};g.alpha=v[0];g.beta={v[1],v[2],v[3]};g.g=symmetric(v.data()+4);auto inv=inverse(g.g);g.gi=inv.second;g.mu=inv.first;g.K=symmetric(v.data()+10);
  if(out.count[n])for(double& x:out.T[n])x/=out.count[n];
  else{
   M t=g.g;for(double&x:t)x*=cold.pc;out.T[n]=coordinate_T({1e-12*(1+cold.ec),{},t},g);
   const V3 x{-24+.75*(n%65),-24+.75*(n/65%65),-24+.75*(n/(65*65))};
   if(dot(x,x)<11.5*11.5&&ref.ref(g,x)[0]>1.00001e-12*g.mu)++out.hotsurface;
  }
 }
 return out;
}
}
