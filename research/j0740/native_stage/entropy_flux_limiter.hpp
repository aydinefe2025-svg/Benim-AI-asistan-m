#pragma once
#include <algorithm>
#include <cmath>
#include <limits>
#include <stdexcept>
#include <vector>
namespace j0740 {
// Independent adiabatic scalar-only candidate; not a shock-heating closure.
// Cell n denotes an external reservoir, with explicit supplied kappa.
struct EntropyFace {size_t left,right;double mass_flux;};
struct EntropyFluxResult {std::vector<double> rhs,flux,scale;};
inline EntropyFluxResult limited_entropy_flux(const std::vector<EntropyFace>&faces,const std::vector<double>&kappa,const std::vector<double>&base,double dt,double dx,double ghost_kappa=0.){
 const size_t n=base.size();auto check=[](bool b,const char*m){if(!b)throw std::domain_error(m);};check(n==kappa.size()&&dt>0&&dx>0&&std::isfinite(dt)&&std::isfinite(dx)&&ghost_kappa>=0&&std::isfinite(ghost_kappa),"invalid entropy limiter input");
 EntropyFluxResult out;out.rhs.assign(n,0.);out.flux.resize(faces.size());out.scale.assign(n+1,1.);std::vector<double> outgoing(n,0.);std::vector<size_t> donor(faces.size());
 for(size_t i=0;i<n;++i)check(std::isfinite(base[i])&&base[i]>=0&&std::isfinite(kappa[i])&&kappa[i]>=0,"inadmissible entropy state");
 for(size_t j=0;j<faces.size();++j){const auto f=faces[j];check(f.left<=n&&f.right<=n&&f.left!=f.right&&std::isfinite(f.mass_flux),"invalid entropy face");size_t d=f.mass_flux>=0?f.left:f.right;donor[j]=d;double F=f.mass_flux*(d==n?ghost_kappa:kappa[d]);check(std::isfinite(F),"nonfinite entropy flux");out.flux[j]=F;if(d<n)outgoing[d]+=std::abs(F)/dx;}
 for(size_t i=0;i<n;++i){check(std::isfinite(outgoing[i]),"nonfinite outgoing entropy");if(dt*outgoing[i]>base[i])out.scale[i]=std::nextafter(base[i]/(dt*outgoing[i]),0.);}
 for(size_t j=0;j<faces.size();++j){const auto f=faces[j];double F=out.flux[j]*out.scale[donor[j]];out.flux[j]=F;if(f.left<n)out.rhs[f.left]-=F/dx;if(f.right<n)out.rhs[f.right]+=F/dx;}
 for(size_t i=0;i<n;++i)check(std::isfinite(out.rhs[i])&&base[i]+dt*out.rhs[i]>=0,"entropy stage positivity failed");return out;
}
}
