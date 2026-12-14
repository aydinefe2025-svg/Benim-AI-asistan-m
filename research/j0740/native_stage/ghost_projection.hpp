#pragma once
#include <array>
#include <cmath>
#include <stdexcept>
namespace j0740 {
// Cold, stationary, unmagnetized exterior only. Metric order xx,xy,xz,yy,yz,zz.
inline std::array<double,7> project_cold_ghost(const std::array<double,6>&g,double rho,double eps,double entropy,double ye){
  for(double x:g)if(!std::isfinite(x))throw std::domain_error("nonfinite ghost metric");
  const double a=g[0],b=g[1],c=g[2],d=g[3],e=g[4],f=g[5];
  const double det=a*(d*f-e*e)-b*(b*f-c*e)+c*(b*e-c*d);
  if(!(a>0&&a*d-b*b>0&&det>0&&std::isfinite(det)))throw std::domain_error("non-SPD ghost metric");
  if(!(rho>0&&std::isfinite(rho)&&eps>=0&&std::isfinite(eps)&&std::isfinite(entropy)&&ye>=0&&ye<=1))throw std::domain_error("invalid ghost primitives");
  const double D=std::sqrt(det)*rho;
  std::array<double,7> u{D,0,0,0,D*eps,D*entropy,D*ye};
  for(double x:u)if(!std::isfinite(x))throw std::domain_error("nonfinite ghost moment");
  return u;
}
}
