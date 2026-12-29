#include <AMReX.H>
#include <AMReX_MultiFab.H>
#include <AMReX_Geometry.H>
#include <algorithm>
#include <utility>
#include <cassert>
#include <cmath>
#include <cstdio>
#include "z4c_node_owner_sync.hxx"
using namespace amrex;
int main(int argc,char** argv) {
  Initialize(argc,argv);
  {
    const Box region(IntVect(0,0,0),IntVect(7,3,3));
    const RealBox physical({0.,0.,0.},{8.,4.,4.});
    const Geometry geom(region,physical,CoordSys::cartesian,{0,0,0});
    const Geometry periodic(region,physical,CoordSys::cartesian,{1,0,0});
    BoxArray cells(region); cells.maxSize(4);
    auto nodes=amrex::convert(cells,IntVect(1,1,1));
    assert(nodes.size()==2);
    DistributionMapping dm(nodes);
    MultiFab u(nodes,dm,1,1);
    const IntVect shared(4,2,2);
    constexpr double first=-3.1278611217580488e-07, other=-3.1278611217693821e-07;
    const auto seed=[&] {
      u.setVal(-999);
      for(MFIter it(u);it.isValid();++it) {
        u[it].setVal(17+it.index(),it.validbox(),0);
        u[it](shared,0)=it.index()==0?first:other;
      }
    };
    auto values=[&] {
      double out[2]{-999,-999};
      for(MFIter it(u);it.isValid();++it) out[it.index()]=u[it](shared,0);
      return std::pair{out[0],out[1]};
    };
    auto same=[](double a,double b) {return std::abs(a-b)<=1e-12*std::max({std::abs(a),std::abs(b),1e-12});};
    seed();
    assert(!same(first,other));
    assert(!CarpetX::j0740_owner_sync(u,geom,false));
    assert(!CarpetX::j0740_owner_sync(u,periodic,true));
    assert(values().second==other);
    MultiFab centered(cells,DistributionMapping(cells),1,1);
    assert(!CarpetX::j0740_owner_sync(centered,geom,true));
    MultiFab one(amrex::convert(BoxArray(region),IntVect(1,1,1)),DistributionMapping(BoxArray(region)),1,1);
    assert(!CarpetX::j0740_owner_sync(one,geom,true));
    assert(CarpetX::j0740_owner_sync(u,geom,true));
    u.FillBoundary(0,1,u.nGrowVect(),geom.periodicity());
    assert(values().first==first && values().second==first && same(values().first,values().second));
    for(MFIter it(u);it.isValid();++it){
      auto i=it.index();
      assert(u[it](IntVect(i==0?3:5,2,2),0)==17+i);
      assert(u[it](IntVect(i==0?5:3,2,2),0)==(i==0?18:17));
    }
    std::puts("same strict shared-node guard accepts both synchronized copies; opt-out, periodic, cell-centered, one box and neighboring nodes preserved");
  }
  Finalize();
}
