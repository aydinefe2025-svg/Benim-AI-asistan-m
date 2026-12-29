// Guarded native t=0 experiment only. Do not enable evolution.
#pragma once
#include "ghost_projection.hpp"
#include <cstdlib>
namespace AsterX {
extern "C" void AsterX_J0740GhostProjection(CCTK_ARGUMENTS){
  DECLARE_CCTK_ARGUMENTSX_AsterX_J0740GhostProjection;
  if(std::getenv("J0740_GHOST_PROJECTION")==nullptr)return;
  if(cctk_iteration!=0||CCTK_nProcs(cctkGH)!=1)CCTK_ERROR("J0740 ghost projection is t=0, one rank only");
  grid.loop_all<1,1,1>(grid.nghostzones,[=] CCTK_HOST(const Loop::PointDesc&p){
    if(std::abs(p.x)<=24.&&std::abs(p.y)<=24.&&std::abs(p.z)<=24.)return;
    if(std::abs(p.x)>26.||std::abs(p.y)>26.||std::abs(p.z)>26.||
       velx(p.I)!=0||vely(p.I)!=0||velz(p.I)!=0||Bvecx(p.I)!=0||Bvecy(p.I)!=0||Bvecz(p.I)!=0||
       std::abs(rho(p.I)/1e-12-1)>1e-12||std::abs(eps(p.I)-1.0168059340443192e-4)>1e-15||Ye(p.I)!=.5)
      CCTK_ERROR("J0740 ghost projection requires the pinned stationary cold atmosphere");
    try{
      const std::array<double,6> g{AsterUtils::calc_avg_v2c(gxx,p),AsterUtils::calc_avg_v2c(gxy,p),AsterUtils::calc_avg_v2c(gxz,p),AsterUtils::calc_avg_v2c(gyy,p),AsterUtils::calc_avg_v2c(gyz,p),AsterUtils::calc_avg_v2c(gzz,p)};
      const auto u=j0740::project_cold_ghost(g,rho(p.I),eps(p.I),entropy(p.I),Ye(p.I));
      dens(p.I)=u[0];momx(p.I)=u[1];momy(p.I)=u[2];momz(p.I)=u[3];tau(p.I)=u[4];DEnt(p.I)=u[5];DYe(p.I)=u[6];
    }catch(const std::exception&e){CCTK_VERROR("J0740 ghost projection failed: %s",e.what());}
  });
}
}
