#include "j0740_ko_equilibrium.hxx"
#include <cassert>
#include <limits>
#include <thread>
#include <vector>
int main() {
  static j0740ko::Reference r;
  constexpr int c=(32*65+32)*65+32;
  using j0740ko::index;
  assert(index(0.,0.,0.)==c && index(-24.,-24.,-24.)==0);
  assert(index(24.,24.,24.)==65*65*65-1);
  auto fails=[](auto f){try {f();} catch(const std::runtime_error &) {return true;} return false;};
  assert(fails([]{index(-24.75,0.,0.);}));
  assert(fails([]{index(.1,0.,0.);}));
  assert(fails([&]{r.perturbation(c,.125,false);}));
  assert(fails([&]{r.perturbation(c,std::numeric_limits<double>::infinity(),true);}));
  std::vector<std::thread> workers;
  for(int n=0;n<16;++n) workers.emplace_back([&]{assert(r.perturbation(c,.125,true)==0.);});
  for(auto &w:workers) w.join();
  assert(r.perturbation(c,.125,false)==0.);
  assert(r.perturbation(c,.25,false)==.125);
  assert(r.perturbation(c,0.,false)==-.125);
  assert(fails([&]{r.perturbation(c,.25,true);}));
  for(int i=0;i<65*65*65;++i){
    if(i==c)continue;
    double baseline=i/262144.;
    assert(r.perturbation(i,baseline,true)==0.);
    assert(r.perturbation(i,baseline+1./1024,false)==1./1024);
  }
}
