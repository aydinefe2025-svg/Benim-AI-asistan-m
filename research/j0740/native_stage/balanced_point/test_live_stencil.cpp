#include "live_stencil.hpp"
#include <array>
#include <cassert>
#include <cstdio>
using namespace j0740;
int main(){
 constexpr int n=64;
 for(int z=0;z<n;z++)for(int y=0;y<n;y++)for(int x=0;x<n;x++){
  I3 s{x,y,z};bool complete=true;
  for(int d=0;d<3;d++)for(int sign:{-1,1}){
    auto t=s;t[d]+=sign;
    for(int a=0;a<3;++a)if(s[a]-1<0||s[a]+2>n||t[a]-1<0||t[a]+2>n)complete=false;
  }
  assert(complete==dynamic_stencil_supported(s));
 }
 for(int id:{128029,128879,129168,130018,132125,132975,133264,134114}){
  I3 s{id%64,id/64%64,id/4096};assert(!volume_selected(s)&&dynamic_stencil_supported(s));
 }
 assert(!dynamic_stencil_supported({1,32,32})&&!dynamic_stencil_supported({62,32,32}));
 std::puts("All 262144 active-cell support classifications exact; 8 real censored cells need no boundary extrapolation");
}
