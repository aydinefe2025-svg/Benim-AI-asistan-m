#include "j0740_stage_phys_trace.hxx"
#include <array>
#include <cassert>
#include <cstdio>
#include <thread>
using namespace j0740stage;
int main(){
  auto &r=stage(); assert(r.points.empty()); r.begin();
  std::array<std::jthread,27> jobs;
  for(int q=0;q<27;++q) jobs[q]=std::jthread([q,&r]{
    int i=q%3,j=q/3%3,k=q/9;
    for(int z=20*k;z<std::min(65,20*(k+1)+(k==2?5:0));++z)
      for(int y=20*j;y<std::min(65,20*(j+1)+(j==2?5:0));++y)
        for(int x=20*i;x<std::min(65,20*(i+1)+(i==2?5:0));++x)
          Rx::put(r.points.data(),-24+.75*x,-24+.75*y,-24+.75*z,{1,2,3,4,5,6,7,8,1},&r.duplicates);
  });
  for (auto &t:jobs) t.join();
  auto m=r.sum(); assert(m.cells==205379 && m.bad==0 && m.missing==0 && r.duplicates==0);
  assert(m.hs==m.cells && m.ms==29*m.cells);
  Rx::put(r.points.data(),0,0,0,{177,2,3,4,5,6,7,8,1},&r.duplicates);
  assert(r.duplicates==1 && r.sum().hs==m.hs);
  r.begin(); assert(r.duplicates==0 && r.sum().missing==205379);
  std::puts("27-tile/205379-point reduction, duplicate rejection, and fresh RK epoch: PASS");
}
