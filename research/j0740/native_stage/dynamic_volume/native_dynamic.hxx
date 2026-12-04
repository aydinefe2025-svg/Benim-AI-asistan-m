// Explicit short-run candidate. Old guarded diagnostic and main model untouched.
#pragma once
#include "j0740_dynamic/dynamic_storage.hpp"
#include "j0740_dynamic/full_stage.hpp"
#include "j0740_dynamic/entropy_budget.hpp"
#include "j0740_dynamic/rk_timestep_contract.hpp"
#include <mutex>
#include <memory>
#include <cstdlib>
#include <cstring>
#include <filesystem>
namespace AsterX {
namespace J0740Dyn {
using namespace j0740_dyn;
// Named first mismatch for the existing shared-vertex fatal; no state repair.
struct VertexOwner { int level,patch,component,local[3]; };
struct VertexDisagreement { size_t field; double abs_delta, threshold; };
inline VertexDisagreement first_vertex_disagreement(const G16& old,const G16& now) {
 for(size_t k=0;k<old.size();++k){
  const double diff=std::abs(old[k]-now[k]);
  const double tol=1e-12*std::max({std::abs(old[k]),std::abs(now[k]),1e-12});
  if(!std::isfinite(old[k])||!std::isfinite(now[k])||diff>tol) return {k,diff,tol};
 }
 return {old.size(),0,0};
}
inline constexpr const char* vertex_fields[]={"alp","betax","betay","betaz","gxx","gxy","gxz","gyy","gyz","gzz","kxx","kxy","kxz","kyy","kyz","kzz","unknown"};
struct State {
 std::vector<VertexOwner> first_vertex_owner;
 Snapshot s;
 std::vector<unsigned char> cell_seen,vertex_seen,restored,mode;
 std::vector<V7> canonical,mixed;
 std::vector<double> mu;
 std::unique_ptr<RecoveredStage> recovery;
 std::unique_ptr<FullStage> full;
 std::unique_ptr<EOS> eos;
 std::mutex lock;
 size_t cells=0,vertices=0,nrestore=0,nrhs=0,sequence=0;
 bool initialized=false;
 RKEntropyBudget entropy_budget;
 double rk_start_time=0;
 int configured_substeps=0;
 double max_native_error=0;
 State():first_vertex_owner((N+1)*(N+1)*(N+1)),cell_seen(NC),vertex_seen(s.vertex.size()),restored(NC),mode(NC),canonical(NC),mixed(NC){}
};
inline State& state(){static State s;return s;}
inline constexpr double C=-.34255539924617057,om=.010722034461550636;
inline bool coord(double x,double y,double z,const I3&center,I3&out){double v[]={x,y,z};for(int d=0;d<3;++d){double q=(v[d]+24.)/.75-.5*center[d],r=std::round(q);if(!std::isfinite(q)||std::abs(q-r)>1e-10||r<0||r>=65-center[d])return false;out[d]=int(r);}return true;}
inline size_t cellidx(double x,double y,double z){I3 i;if(!coord(x,y,z,{1,1,1},i))CCTK_ERROR("J0740 dynamic cell coordinate outside pinned grid");return Snapshot::index(i,N);}
inline const V7& face(int d,double x,double y,double z){I3 i,cc{1,1,1};cc[d]=0;if(!coord(x,y,z,cc,i))CCTK_ERROR("J0740 dynamic face outside pinned grid");return state().full->flux[d][faceidx(i,d)];}
inline void complete_capture(){auto&a=state();require(a.cells==NC&&a.vertices==a.s.vertex.size(),"dynamic snapshot incomplete");}
inline void save_ledger(const char*kind,const std::vector<V7>&u,const std::vector<V7>*second=nullptr,const std::vector<V7>*third=nullptr){auto&a=state();const char* dir=std::getenv("J0740_DYNAMIC_LEDGER_DIR");require(dir&&std::filesystem::is_directory(dir),"dynamic ledger directory required");auto p=std::filesystem::path(dir)/(std::to_string(a.sequence)+"_"+kind+".bin");require(!std::filesystem::exists(p),"refuse overwrite dynamic ledger");std::ofstream f(p,std::ios::binary);for(auto*v:{&u,second,third})if(v)f.write(reinterpret_cast<const char*>(v->data()),v->size()*sizeof(V7));f.close();require(bool(f),"dynamic ledger write failed");}
inline void save_failed_snapshot(){auto&a=state();const char*dir=std::getenv("J0740_DYNAMIC_LEDGER_DIR");require(dir&&std::filesystem::is_directory(dir),"dynamic ledger directory required");auto p=std::filesystem::path(dir)/(std::to_string(a.sequence)+"_failed.snapshot");require(!std::filesystem::exists(p),"refuse overwrite failed snapshot");std::ofstream f(p,std::ios::binary);f.write(reinterpret_cast<const char*>(a.s.u.data()),a.s.u.size()*sizeof(V7));f.write(reinterpret_cast<const char*>(a.s.vertex.data()),a.s.vertex.size()*sizeof(G16));f.write(reinterpret_cast<const char*>(a.s.refine.data()),a.s.refine.size());f.close();require(bool(f),"failed snapshot write failed");}
inline void save_entropy_faces(const std::vector<double>&raw,const FullStage&f){auto&a=state();const char*dir=std::getenv("J0740_DYNAMIC_LEDGER_DIR");require(dir&&std::filesystem::is_directory(dir),"dynamic ledger directory required");auto p=std::filesystem::path(dir)/(std::to_string(a.sequence)+"_entropy_faces.bin");require(!std::filesystem::exists(p),"refuse overwrite entropy faces");std::ofstream out(p,std::ios::binary);out.write(reinterpret_cast<const char*>(raw.data()),raw.size()*sizeof(double));for(const auto&v:f.flux)for(const auto&z:v)out.write(reinterpret_cast<const char*>(&z[5]),sizeof(double));out.close();require(bool(out),"entropy face ledger write failed");}
}
extern "C" void AsterX_J0740DynReset(CCTK_ARGUMENTS){
 DECLARE_CCTK_ARGUMENTS_AsterX_J0740DynReset;
 DECLARE_CCTK_PARAMETERS;
 using namespace J0740Dyn;
 auto&a=state();
 const char* opt=std::getenv("J0740_ENABLE_DYNAMIC_CANDIDATE");
 int levels_type=0,reflux_type=0;
 const auto* levels=static_cast<const CCTK_INT*>(CCTK_ParameterGet("max_num_levels","CarpetX",&levels_type));
 const auto* reflux=static_cast<const CCTK_INT*>(CCTK_ParameterGet("do_reflux","CarpetX",&reflux_type));
 if(!opt||std::strcmp(opt,"1")!=0||!levels||*levels!=1||!reflux||*reflux||CCTK_nProcs(cctkGH)!=1||cctk_iteration>4||use_subcycling||freeze_evolution||interpolate_failed_c2p||add_dissipation||!update_tmunu||!CCTK_EQUALS(recon_type,"z_vec")||j0740_full_rhs_diagnostic||std::getenv("J0740_STAGE_EOS")||!std::getenv("J0740_GHOST_PROJECTION")||!std::getenv("J0740_TMUNU_SIGN_GATE"))
  CCTK_ERROR("J0740 dynamic candidate requires explicit opt-in, single-level nonreflux nonmagnetic short run and physical source guards");
 try{if(!a.eos){const char* p=std::getenv("J0740_DYNAMIC_EOS"),*m=std::getenv("J0740_DYNAMIC_REFINE");require(p&&m,"dynamic EOS/mask required");a.eos=std::make_unique<EOS>(p);std::ifstream f(m,std::ios::binary);f.read(reinterpret_cast<char*>(a.s.refine.data()),NC);require(bool(f)&&f.peek()==EOF&&std::count(a.s.refine.begin(),a.s.refine.end(),1)==1952&&std::all_of(a.s.refine.begin(),a.s.refine.end(),[](auto x){return x<=1;}),"invalid dynamic quadrature mask");}
 a.full.reset();a.recovery.reset();std::fill(a.cell_seen.begin(),a.cell_seen.end(),0);std::fill(a.vertex_seen.begin(),a.vertex_seen.end(),0);std::fill(a.restored.begin(),a.restored.end(),0);a.cells=a.vertices=a.nrestore=a.nrhs=0;a.max_native_error=0;++a.sequence;
 }catch(const std::exception&e){CCTK_VERROR("J0740 dynamic reset: %s",e.what());}
}
extern "C" void AsterX_J0740DynCapture(CCTK_ARGUMENTS){
 DECLARE_CCTK_ARGUMENTSX_AsterX_J0740DynCapture;
 using namespace J0740Dyn;
 grid.loop_int<1,1,1>(grid.nghostzones,[=] CCTK_HOST(const Loop::PointDesc&p){auto&a=state();size_t i=cellidx(p.x,p.y,p.z);V7 u{dens(p.I),momx(p.I),momy(p.I),momz(p.I),tau(p.I),DEnt(p.I),DYe(p.I)};if(dBx(p.I)!=0||dBy(p.I)!=0||dBz(p.I)!=0||!J0740Capture::consistent(u,u))CCTK_ERROR("J0740 dynamic magnetic or nonfinite state");std::lock_guard<std::mutex>lock(a.lock);if(a.cell_seen[i])CCTK_ERROR("J0740 duplicate physical cell");a.cell_seen[i]=1;a.s.u[i]=u;++a.cells;});
 grid.loop_int<0,0,0>(grid.nghostzones,[=] CCTK_HOST(const Loop::PointDesc&p){auto&a=state();I3 id;if(!coord(p.x,p.y,p.z,{0,0,0},id))CCTK_ERROR("J0740 dynamic vertex coordinate");size_t i=Snapshot::index(id,N+1);G16 v{alp(p.I),betax(p.I),betay(p.I),betaz(p.I),gxx(p.I),gxy(p.I),gxz(p.I),gyy(p.I),gyz(p.I),gzz(p.I),kxx(p.I),kxy(p.I),kxz(p.I),kyy(p.I),kyz(p.I),kzz(p.I)};std::lock_guard<std::mutex>lock(a.lock);if(!J0740Capture::consistent(v,v))CCTK_ERROR("J0740 dynamic nonfinite geometry");const VertexOwner current{p.level,p.patch,p.component,{p.I[0],p.I[1],p.I[2]}};
 if(a.vertex_seen[i]){
  if(!J0740Capture::consistent(v,a.s.vertex[i])){
   const auto& first=a.first_vertex_owner[i];
   const auto& prior=a.s.vertex[i];
   const auto m=first_vertex_disagreement(prior,v);
   if(m.field>=v.size()) CCTK_ERROR("J0740 dynamic inconsistent shared vertex (no component identified)");
   CCTK_VERROR("J0740 dynamic inconsistent shared vertex seq=%zu iteration=%d time=%.17g global=(%d,%d,%d) xyz=(%.17g,%.17g,%.17g) first_level_patch_component=(%d,%d,%d) first_local=(%d,%d,%d) second_level_patch_component=(%d,%d,%d) second_local=(%d,%d,%d) field=%s field_index=%zu old=%.17g new=%.17g abs_delta=%.17g max_allowed=%.17g",
    a.sequence,int(cctk_iteration),double(cctk_time),id[0],id[1],id[2],double(p.x),double(p.y),double(p.z),
    first.level,first.patch,first.component,first.local[0],first.local[1],first.local[2],
    current.level,current.patch,current.component,current.local[0],current.local[1],current.local[2],
    vertex_fields[m.field],m.field,prior[m.field],v[m.field],m.abs_delta,m.threshold);
  }
  return;
 }
 a.vertex_seen[i]=1;a.first_vertex_owner[i]=current;a.s.vertex[i]=v;++a.vertices;});
}
extern "C" void AsterX_J0740DynRecover(CCTK_ARGUMENTS){
 DECLARE_CCTK_ARGUMENTS_AsterX_J0740DynRecover;
 using namespace J0740Dyn;auto&a=state();try{complete_capture();if(!a.initialized){require(cctk_iteration==0&&cctk_time==0,"dynamic initial state must start at t0");a.mu=stage_measures(a.s);a.mixed=a.s.u;}else{a.recovery=std::make_unique<RecoveredStage>(recover_stage(*a.eos,a.s,C,om));a.mu=a.recovery->mu;a.mixed=a.recovery->u;for(int i=0;i<NC;++i)if(!volume_selected(idof(i))){double f=point_measure(a.s,idof(i))/a.mu[i];for(double&v:a.mixed[i])v*=f;}save_ledger("recovery",a.s.u,&a.recovery->u,&a.recovery->correction);}
 }catch(const std::exception&e){try{if(a.cells==NC&&a.vertices==a.s.vertex.size())save_failed_snapshot();}catch(const std::exception&x){CCTK_VWARN(1,"J0740 failed snapshot save: %s",x.what());}CCTK_VERROR("J0740 dynamic recovery: %s",e.what());}
}
extern "C" void AsterX_J0740DynMixedWrite(CCTK_ARGUMENTS){
 DECLARE_CCTK_ARGUMENTSX_AsterX_J0740DynMixedWrite;
 using namespace J0740Dyn;grid.loop_int<1,1,1>(grid.nghostzones,[=] CCTK_HOST(const Loop::PointDesc&p){const auto&u=state().mixed[cellidx(p.x,p.y,p.z)];dens(p.I)=u[0];momx(p.I)=u[1];momy(p.I)=u[2];momz(p.I)=u[3];tau(p.I)=u[4];DEnt(p.I)=u[5];DYe(p.I)=u[6];});
}
extern "C" void AsterX_J0740DynRestore(CCTK_ARGUMENTS){
 DECLARE_CCTK_ARGUMENTSX_AsterX_J0740DynRestore;
 using namespace J0740Dyn;
 grid.loop_int<1,1,1>(grid.nghostzones,[=] CCTK_HOST(const Loop::PointDesc&p){auto&a=state();size_t i=cellidx(p.x,p.y,p.z);V7 u{dens(p.I),momx(p.I),momy(p.I),momz(p.I),tau(p.I),DEnt(p.I),DYe(p.I)};double err=0.;int flag=int(con2prim_flag(p.I));
 if(!J0740Capture::consistent(u,u)||flag<1||flag>4||u[0]<=0)CCTK_ERROR("J0740 native C2P failed during volume bridge");
 if(!volume_selected(idof(i))){double f=a.mu[i]/point_measure(a.s,idof(i));for(double&v:u)v*=f;}
 if(a.initialized){if(!a.recovery)CCTK_ERROR("J0740 missing stage recovery");const auto&target=a.recovery->u[i];for(int k:{0,1,2,3,4,6})err=std::max(err,std::abs(u[k]-target[k])/target[0]);if(err>=1e-10||((flag==4)!=(a.recovery->mode[i]==4)))CCTK_ERROR("J0740 native point closure changed physical volume moments or atmosphere classification");u=target;flag=a.recovery->mode[i];}
 else{if(u[5]<0){double bound=-u[5]/u[0]*std::pow(u[0]/a.mu[i],.75)/.75;if(bound>1e-10)CCTK_ERROR("J0740 initial entropy exceeds thermal tolerance");u[5]=0;}if(flag==2)flag=1;}
 if(u[5]<0||u[6]<0||u[6]>u[0])CCTK_ERROR("J0740 restored volume tracers invalid");
 dens(p.I)=u[0];momx(p.I)=u[1];momy(p.I)=u[2];momz(p.I)=u[3];tau(p.I)=u[4];DEnt(p.I)=u[5];DYe(p.I)=u[6];con2prim_flag(p.I)=flag;volform(p.I)=a.mu[i];
 std::lock_guard<std::mutex>lock(a.lock);if(a.restored[i])CCTK_ERROR("J0740 duplicate stage restore");a.canonical[i]=u;a.mode[i]=flag;a.restored[i]=1;++a.nrestore;a.max_native_error=std::max(a.max_native_error,err);
 });
}
extern "C" void AsterX_J0740DynRestoreVerify(CCTK_ARGUMENTS){
 DECLARE_CCTK_ARGUMENTS_AsterX_J0740DynRestoreVerify;
 using namespace J0740Dyn;auto&a=state();try{require(a.nrestore==NC,"dynamic restore incomplete");save_ledger("restored",a.canonical);a.initialized=true;CCTK_VINFO("J0740_DYNAMIC_RESTORE seq=%zu cells=%zu native_error=%.17g t=%.17g",a.sequence,a.nrestore,a.max_native_error,double(cctk_time));}catch(const std::exception&e){CCTK_VERROR("J0740 dynamic restore: %s",e.what());}
}
extern "C" void AsterX_J0740DynRHSFinalize(CCTK_ARGUMENTS){
 DECLARE_CCTK_ARGUMENTS_AsterX_J0740DynRHSFinalize;
 using namespace J0740Dyn;auto&a=state();try{complete_capture();require(a.initialized&&a.s.u==a.canonical,"live RHS state differs from recovered volume state");const int substeps=j0740_time::substeps(std::getenv("J0740_DYNAMIC_SUBSTEPS"));
 require(substeps!=0,"invalid J0740_DYNAMIC_SUBSTEPS");
 if(a.configured_substeps==0)a.configured_substeps=substeps;
 require(substeps==a.configured_substeps,"dynamic timestep mode changed mid-run");
 const double dt=double(cctk_delta_time);
 require(j0740_time::valid_dt(substeps,dt),"unexpected actual timestep for J0740 substep mode");
 const bool first=a.entropy_budget.base.empty();
 if(first||a.entropy_budget.stage==4){
  require(j0740_time::next_start(double(cctk_time),a.rk_start_time,dt,first),"unexpected next RK4 start time");
  a.rk_start_time=double(cctk_time);a.entropy_budget.begin(a.s.u,dt);
  CCTK_VINFO("J0740_DYNAMIC_SUBSTEPS n=%d actual_dt=%.17g start=%.17g",substeps,dt,a.rk_start_time);
 }
 require(j0740_time::stage_time(double(cctk_time),a.rk_start_time,dt,a.entropy_budget.stage),"unexpected RK4 stage time");
 a.full=std::make_unique<FullStage>(full_stage(*a.eos,a.s,C,om,&a.mode));std::vector<double> raw;raw.reserve(3*NF);for(const auto&v:a.full->flux)for(const auto&z:v)raw.push_back(z[5]);size_t limited=a.entropy_budget.apply(*a.full);if(limited)save_entropy_faces(raw,*a.full);CCTK_VINFO("J0740_RK_ENTROPY_BUDGET stage=%d limited_faces=%zu budget=%.17g",a.entropy_budget.stage,limited,a.full->budget[5]);save_ledger("rhs",a.full->rhs,&a.full->source);CCTK_VINFO("J0740_DYNAMIC_RHS seq=%zu cells=%zu faces=%d t=%.17g",a.sequence,a.full->rhs.size(),3*NF,double(cctk_time));}catch(const std::exception&e){CCTK_VERROR("J0740 dynamic RHS: %s",e.what());}
}
extern "C" void AsterX_J0740DynRHSWrite(CCTK_ARGUMENTS){
 DECLARE_CCTK_ARGUMENTSX_AsterX_J0740DynRHSWrite;
 using namespace J0740Dyn;if(!state().full)CCTK_ERROR("J0740 missing live RHS");
 grid.loop_int<1,1,1>(grid.nghostzones,[=] CCTK_HOST(const Loop::PointDesc&p){auto&a=state();size_t i=cellidx(p.x,p.y,p.z);const auto&v=a.full->rhs[i];densrhs(p.I)=v[0];momxrhs(p.I)=v[1];momyrhs(p.I)=v[2];momzrhs(p.I)=v[3];taurhs(p.I)=v[4];DEntrhs(p.I)=v[5];DYe_rhs(p.I)=v[6];theta_tot(p.I)=a.full->theta[i];std::lock_guard<std::mutex>lock(a.lock);if(a.restored[i])CCTK_ERROR("J0740 duplicate RHS cell");a.restored[i]=1;++a.nrhs;});
 grid.loop_int<0,1,1>(grid.nghostzones,[=] CCTK_HOST(const Loop::PointDesc&p){const auto&v=face(0,p.x,p.y,p.z);fxdens(p.I)=v[0];fxmomx(p.I)=v[1];fxmomy(p.I)=v[2];fxmomz(p.I)=v[3];fxtau(p.I)=v[4];fxDEnt(p.I)=v[5];fxDYe(p.I)=v[6];fxBx(p.I)=fxBy(p.I)=fxBz(p.I)=0.;});
 grid.loop_int<1,0,1>(grid.nghostzones,[=] CCTK_HOST(const Loop::PointDesc&p){const auto&v=face(1,p.x,p.y,p.z);fydens(p.I)=v[0];fymomx(p.I)=v[1];fymomy(p.I)=v[2];fymomz(p.I)=v[3];fytau(p.I)=v[4];fyDEnt(p.I)=v[5];fyDYe(p.I)=v[6];fyBx(p.I)=fyBy(p.I)=fyBz(p.I)=0.;});
 grid.loop_int<1,1,0>(grid.nghostzones,[=] CCTK_HOST(const Loop::PointDesc&p){const auto&v=face(2,p.x,p.y,p.z);fzdens(p.I)=v[0];fzmomx(p.I)=v[1];fzmomy(p.I)=v[2];fzmomz(p.I)=v[3];fztau(p.I)=v[4];fzDEnt(p.I)=v[5];fzDYe(p.I)=v[6];fzBx(p.I)=fzBy(p.I)=fzBz(p.I)=0.;});
 grid.loop_int<1,0,0>(grid.nghostzones,[=] CCTK_HOST(const Loop::PointDesc&p){if(Avec_x(p.I)!=0)CCTK_ERROR("J0740 nonzero A_x");Avec_x_rhs(p.I)=0.;});
 grid.loop_int<0,1,0>(grid.nghostzones,[=] CCTK_HOST(const Loop::PointDesc&p){if(Avec_y(p.I)!=0)CCTK_ERROR("J0740 nonzero A_y");Avec_y_rhs(p.I)=0.;});
 grid.loop_int<0,0,1>(grid.nghostzones,[=] CCTK_HOST(const Loop::PointDesc&p){if(Avec_z(p.I)!=0)CCTK_ERROR("J0740 nonzero A_z");Avec_z_rhs(p.I)=0.;});
 grid.loop_int<0,0,0>(grid.nghostzones,[=] CCTK_HOST(const Loop::PointDesc&p){if(Psi(p.I)!=0||IG(p.I)!=0)CCTK_ERROR("J0740 nonzero gauge state");Psi_rhs(p.I)=IG_rhs(p.I)=0.;});
}
extern "C" void AsterX_J0740DynRHSVerify(CCTK_ARGUMENTS){DECLARE_CCTK_ARGUMENTS_AsterX_J0740DynRHSVerify;using namespace J0740Dyn;if(state().nrhs!=NC)CCTK_ERROR("J0740 incomplete RK RHS transfer");}
}
