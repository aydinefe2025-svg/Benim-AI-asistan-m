// Experimental diagnostic only. Never changes a grid function or enables RK.
#pragma once
#include "live_grid_stage.hpp"
#include <mutex>
#include <cstdlib>
#include <cstdio>
#include <iomanip>
namespace AsterX {
namespace J0740Capture {
struct State {
  j0740::Snapshot s;
  std::vector<unsigned char> cell_seen, vertex_seen;
  std::mutex lock;
  size_t cells=0, vertices=0, duplicate_cells=0, duplicate_vertices=0;
  bool done=false, bad=false;
  State(): cell_seen(s.u.size()),vertex_seen(s.vertex.size()){}
};
inline State& state(){static State x;return x;}
inline bool enabled(){return std::getenv("J0740_STAGE_EOS")!=nullptr;}
inline bool index(double x,double y,double z,bool cell,size_t& out){
  double xyz[]={x,y,z};j0740::I3 id{};int n=cell?64:65;
  for(int d=0;d<3;++d){if(!std::isfinite(xyz[d]))return false;double u=(xyz[d]+24.)/.75-(cell?.5:0.);double r=std::round(u);if(std::abs(u-r)>1e-10||r<0||r>=n)return false;id[d]=int(r);}
  out=j0740::Snapshot::index(id,n);return true;
}
template<size_t N> inline bool consistent(const std::array<double,N>&a,const std::array<double,N>&b){for(size_t i=0;i<N;++i)if(!std::isfinite(a[i])||!std::isfinite(b[i])||std::abs(a[i]-b[i])>1e-12*std::max({std::abs(a[i]),std::abs(b[i]),1e-12}))return false;return true;}
inline void cell(double x,double y,double z,const j0740::V7&v,double bx,double by,double bz){auto& s=state();std::lock_guard<std::mutex> guard(s.lock);size_t i;if(!index(x,y,z,true,i)||!consistent(v,v)||bx!=0||by!=0||bz!=0){s.bad=true;return;}if(s.cell_seen[i]){++s.duplicate_cells;if(!consistent(v,s.s.u[i]))s.bad=true;return;}s.cell_seen[i]=1;s.s.u[i]=v;++s.cells;}
inline void vertex(double x,double y,double z,const j0740::G16&v){auto& s=state();std::lock_guard<std::mutex> guard(s.lock);size_t i;if(!index(x,y,z,false,i)||!consistent(v,v)){s.bad=true;return;}if(s.vertex_seen[i]){++s.duplicate_vertices;if(!consistent(v,s.s.vertex[i]))s.bad=true;return;}s.vertex_seen[i]=1;s.s.vertex[i]=v;++s.vertices;}
}
extern "C" void AsterX_J0740StageCapture(CCTK_ARGUMENTS){
  DECLARE_CCTK_ARGUMENTSX_AsterX_J0740StageCapture;
  if(!J0740Capture::enabled())return;
  if(cctk_iteration!=0||CCTK_nProcs(cctkGH)!=1)CCTK_ERROR("J0740 stage diagnostic requires iteration zero and one MPI rank");
  if(J0740Capture::state().done)return;
  grid.loop_int<1,1,1>(grid.nghostzones,[=] CCTK_HOST(const Loop::PointDesc&p){
    J0740Capture::cell(p.x,p.y,p.z,{dens(p.I),momx(p.I),momy(p.I),momz(p.I),tau(p.I),DEnt(p.I),DYe(p.I)},Bvecx(p.I),Bvecy(p.I),Bvecz(p.I));
  });
  grid.loop_int<0,0,0>(grid.nghostzones,[=] CCTK_HOST(const Loop::PointDesc&p){
    J0740Capture::vertex(p.x,p.y,p.z,{alp(p.I),betax(p.I),betay(p.I),betaz(p.I),gxx(p.I),gxy(p.I),gxz(p.I),gyy(p.I),gyz(p.I),gzz(p.I),kxx(p.I),kxy(p.I),kxz(p.I),kyy(p.I),kyz(p.I),kzz(p.I)});
  });
}
extern "C" void AsterX_J0740StageFinalize(CCTK_ARGUMENTS){
  DECLARE_CCTK_ARGUMENTS_AsterX_J0740StageFinalize;
  if(!J0740Capture::enabled())return;
  auto &a=J0740Capture::state();if(a.done)return;
  try{
    j0740::require(cctk_iteration==0&&CCTK_nProcs(cctkGH)==1,"invalid native diagnostic stage");
    j0740::require(!a.bad&&a.cells==a.s.u.size()&&a.vertices==a.s.vertex.size(),"native capture missing/conflicting fields");
    const char*mask=std::getenv("J0740_STAGE_REFINE");j0740::require(mask!=nullptr,"missing immutable quadrature mask");
    std::ifstream in(mask,std::ios::binary);in.read(reinterpret_cast<char*>(a.s.refine.data()),a.s.refine.size());
    j0740::require(bool(in)&&in.peek()==EOF,"invalid mask length");
    j0740::require(std::count(a.s.refine.begin(),a.s.refine.end(),1)==1952&&std::all_of(a.s.refine.begin(),a.s.refine.end(),[](auto v){return v<=1;}),"invalid reference quadrature mask");
    j0740::EOS eos(std::getenv("J0740_STAGE_EOS"));
    CCTK_VINFO("J0740_NATIVE_STAGE_CAPTURE cells=%zu vertices=%zu duplicate_cells=%zu duplicate_vertices=%zu",a.cells,a.vertices,a.duplicate_cells,a.duplicate_vertices);
    for(const auto &b:std::vector<std::pair<std::string,j0740::I3>>{{"core",{31,31,31}},{"surface",{40,31,31}}}){
      const auto r=j0740::run_block(eos,a.s,b.second);
      j0740::require(r.cells==81&&r.interior==27&&r.unique==108&&r.reused==54&&r.max_ref_delta<1e-10&&r.telescope<1e-12,"native block gate failed");
      CCTK_VINFO("J0740_NATIVE_STAGE_BLOCK %s cells=%zu interior=%zu faces=%zu shared=%zu theta=%.17g telescope=%.17g ref=%.17g entropy_old=%.17g entropy_projected=%.17g rhs=%.17g,%.17g,%.17g,%.17g,%.17g,%.17g,%.17g",b.first.c_str(),r.cells,r.interior,r.unique,r.reused,r.theta,r.telescope,r.max_ref_delta,r.old_entropy,r.projected_entropy,r.norm[0],r.norm[1],r.norm[2],r.norm[3],r.norm[4],r.norm[5],r.norm[6]);
    }
    if(const char*path=std::getenv("J0740_STAGE_SNAPSHOT")){
      std::ofstream out(path,std::ios::binary);out.write(reinterpret_cast<const char*>(a.s.u.data()),a.s.u.size()*sizeof(j0740::V7));out.write(reinterpret_cast<const char*>(a.s.vertex.data()),a.s.vertex.size()*sizeof(j0740::G16));out.write(reinterpret_cast<const char*>(a.s.refine.data()),a.s.refine.size());out.close();j0740::require(bool(out),"snapshot write failed");
    }
    a.done=true;CCTK_INFO("J0740_NATIVE_LIVE_STAGE_DIAGNOSTIC_PASS_NO_EVOLUTION");
  }catch(const std::exception&e){CCTK_VERROR("J0740 native stage diagnostic failed: %s",e.what());}
}
}
