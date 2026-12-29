#include "j0740_ko_equilibrium.hxx"
#include <cassert>
#include <cmath>
using j0740ko::Reference;
static Reference fixed;
int main() {
  const double w=.86;
  const double bkg=.00013;
  const double inside_eq=.00000002;
  const double inside_pert=-.004;
  const double outgoing=.023;
  auto rhs=[&](double boundary,double inside,bool initial) {
    return w*inside+fixed.perturbation(1,boundary,initial);
  };
  assert(std::abs(rhs(bkg,inside_eq,true)-w*inside_eq)<1e-17);
  assert(std::abs(rhs(bkg,inside_eq,false)-w*inside_eq)<1e-17);
  assert(std::abs(rhs(bkg+outgoing,inside_pert,false)-(w*inside_pert+outgoing))<1e-17);
  assert(std::abs(rhs(bkg,0,false))<1e-17);
  assert(rhs(bkg-outgoing,0,false)<0);
  assert(rhs(bkg+outgoing,0,false)>0);
}
