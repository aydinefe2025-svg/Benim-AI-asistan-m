#include "material_reference.hpp"
#include <cassert>
#include <cstdio>
using namespace j0740;
int main(int ac,char**av){
 assert(ac==2);EOS eos(av[1]);ReferenceEOS r(eos,-.34169037183132162,.01072439165389083);
 Geometry a{.68,{}, {1.2,0,0,0,1.2,0,0,0,1.2},{}, {},0};auto ai=inverse(a.g);a.mu=ai.first;a.gi=ai.second;
 V3 x{1,2,0};const auto v=r.ref(a,x);assert(v[0]>a.mu*1e-12);
 Geometry m=a;m.alpha+=1e-4;m.beta[2]=.01;assert(transport_cold_reference(r,a,m,x)==v);
 m.g[0]+=0.02;auto mi=inverse(m.g);m.mu=mi.first;m.gi=mi.second;
 const auto u=transport_cold_reference(r,a,m,x);assert(u!=v);
 auto b=physical(eos,a,v),c=physical(eos,m,u);
 assert(std::abs(b.rho/c.rho-1.)<2e-13);
 for(int i=1;i<4;++i)assert(std::abs(v[i]/v[0]-u[i]/u[0])<1e-15);
 assert(transport_cold_reference(r,a,m,x)==u);
 std::puts("transport preserved rho and covariant momentum in changed spatial geometry, lapse/shift invariance exact");
}
