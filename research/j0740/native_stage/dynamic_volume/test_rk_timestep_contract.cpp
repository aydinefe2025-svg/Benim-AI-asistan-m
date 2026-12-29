#include "rk_timestep_contract.hpp"
#include <cassert>
#include <iostream>
using namespace j0740_time;
int main(){
 assert(substeps(nullptr)==1&&substeps("1")==1&&substeps("2")==2&&substeps("4")==4);
 for(auto s:{"","0","3","8"," 2","2.0","2x","-2"})assert(substeps(s)==0);
 int checks=0;
 for(int n:{1,2,4}){
  const double dt=base_dt/n;assert(valid_dt(n,dt));
  if(n!=1)assert(!valid_dt(1,dt));
  double last=0;
  for(int step=0;step<n;++step){
   const double t=step*dt;assert(next_start(t,last,dt,step==0));
   for(int k=0;k<4;++k){const double c[]={0.,.5,.5,1.};const double stage=t+c[k]*dt;assert(stage_time(stage,t,dt,k));assert(!stage_time(stage+dt/8,t,dt,k));++checks;}
   assert(!next_start(t+dt/8,last,dt,step==0));last=t;
  }
  assert(last+dt==base_dt);
  for(double x:{std::numeric_limits<double>::quiet_NaN(),std::numeric_limits<double>::infinity(),-std::numeric_limits<double>::infinity(),0.,-dt}){
   assert(!valid_dt(n,x));assert(!stage_time(0,0,x,0));if(x!=0.||!finite64(x)){assert(!stage_time(x,0,dt,0));assert(!stage_time(0,x,dt,0));assert(!next_start(x,0,dt,true));}
  }
  assert(!stage_time(0,0,dt,-1)&&!stage_time(0,0,dt,4));
 }
 std::cout<<"PASS: "<<checks<<" actual RK stage clock positions, three common-endpoint schedules, invalid steps/times rejected\n";
}
