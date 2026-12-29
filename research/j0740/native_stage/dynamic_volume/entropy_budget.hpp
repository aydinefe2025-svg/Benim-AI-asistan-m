#pragma once
#include "full_stage.hpp"
#include <limits>
namespace j0740 {
// Conservative scalar-only positivity gate for classical RK4. Keep all five
// hydro fluxes, electron fraction and sources untouched. The limiter uses the
// actual RK base and weighted partial sum, not the immediately preceding stage.
struct RKEntropyBudget {
 std::vector<double> base;
 std::vector<long double> partial;
 int stage=0; double dt=0;
 void begin(const std::vector<V7>&u,double step){
  require(u.size()==NC&&std::isfinite(step)&&step>0,"invalid entropy RK base");
  base.resize(NC);partial.resize(NC);dt=step;stage=0;
  for(int n=0;n<NC;++n){require(std::isfinite(u[n][5])&&u[n][5]>=0,"negative RK base entropy");base[n]=u[n][5];partial[n]=base[n];}
 }
 size_t apply(FullStage&f){
  require(stage>=0&&stage<4&&base.size()==NC&&partial.size()==NC&&f.rhs.size()==NC&&f.source.size()==NC,"entropy RK stage order");
  constexpr double aa[]={.5,.5,1.,0.};constexpr long double bb[]={1.L/6,1.L/3,1.L/3,1.L/6};
  const double h=dt*aa[stage];const long double w=(long double)dt*bb[stage];
  auto ok=[&](int n,double k){return (!h||base[n]+h*k>=0)&&partial[n]+w*k>=0;};
  bool limit=false;for(int n=0;n<NC;++n){require(f.source[n][5]==0&&std::isfinite(f.rhs[n][5]),"nonzero entropy source or invalid RHS");if(!ok(n,f.rhs[n][5]))limit=true;}
  size_t changed=0;
  if(limit){
   std::vector<double> scale(NC,1.);
   for(int n=0;n<NC;++n){auto id=idof(n);long double out=0;for(int d=0;d<3;++d){int k=faceidx(id,d);out+=std::max(0.,-f.flux[d][k][5]);out+=std::max(0.,f.flux[d][k+1][5]);}
    long double cap=partial[n]/w;if(h)cap=std::min(cap,(long double)base[n]/h);require(cap>=0,"negative partial RK entropy budget");cap*=Snapshot::dx;
    // Margin only for arithmetic roundoff; no state clipping or threshold change.
    if(out>cap*(1-64*std::numeric_limits<double>::epsilon()))scale[n]=out>0?(double)(cap*(1-64*std::numeric_limits<double>::epsilon())/out):1.;
   }
   for(int d=0;d<3;++d){require(f.flux[d].size()==NF,"entropy face extent");for(int m=0;m<NF;++m){double&z=f.flux[d][m][5];require(std::isfinite(z),"nonfinite entropy face");if(z==0)continue;I3 id{};id[d]=m%(N+1)-(z>0?1:0);id[(d+1)%3]=m/(N+1)%N;id[(d+2)%3]=m/((N+1)*N);if(id[d]<0||id[d]>=N){require(false,"nonzero entropy inflow outside cold domain");}double v=z*scale[Snapshot::index(id,N)];if(v!=z){++changed;z=v;}}}
   long double sum=0,boundary=0,norm=0;
   for(int n=0;n<NC;++n){double k=0;auto id=idof(n);for(int d=0;d<3;++d){int m=faceidx(id,d);k+=(f.flux[d][m][5]-f.flux[d][m+1][5])/Snapshot::dx;}f.rhs[n][5]=k;sum+=k;norm+=(long double)k*k;}
   for(int d=0;d<3;++d)for(int m=0;m<NF;++m)if(m%(N+1)==0||m%(N+1)==N)boundary+=(m%(N+1)==0?-1:1)*f.flux[d][m][5]/Snapshot::dx;
   f.budget[5]=(double)(sum+boundary);f.norm[5]=std::sqrt((double)norm);require(std::abs(f.budget[5])<1e-12,"entropy flux conservation failed");
  }
  for(int n=0;n<NC;++n){require(ok(n,f.rhs[n][5]),"RK entropy positivity failed");partial[n]+=w*f.rhs[n][5];}
  ++stage;return changed;
 }
};
}
