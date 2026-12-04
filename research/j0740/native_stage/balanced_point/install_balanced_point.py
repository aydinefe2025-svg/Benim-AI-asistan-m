"""Post-installer for pinned AsterX CPU with the dynamic volume branch."""
import pathlib,sys,hashlib
r=pathlib.Path(sys.argv[1])/'AsterX/src';here=pathlib.Path(__file__).resolve().parent
def replace(data,old,new):
 if data.count(old)!=1:raise ValueError(f"wrong patch basis: {old[:56]} has {data.count(old)} matches")
 return data.replace(old,new)
for n in ('corner_source.hpp','whole_corner.hpp'):
 f=r/'j0740_dynamic'/n
 assert not f.exists()
 f.write_text((here/n).read_text().replace('namespace j0740 {','namespace j0740_dyn {'))
p=r/'native_dynamic.hxx';s=p.read_text()
s=replace(s,'#include "j0740_dynamic/entropy_budget.hpp"','#include "j0740_dynamic/entropy_budget.hpp"\n#include "j0740_dynamic/whole_corner.hpp"')
s=replace(s,'inline constexpr double C=-.34255539924617057,om=.010722034461550636;', '''inline bool balanced_point(){return std::getenv("J0740_BALANCED_POINT_SOURCE") != nullptr;}
inline double Cvalue(){return balanced_point()?-.34169037183132162:-.34255539924617057;}
inline double Ovalue(){return balanced_point()?.01072439165389083:.010722034461550636;}
struct PointCache {
  std::vector<G16> geometry;
  CornerTable table;
  double time=0.;
  int iteration=-1;
};
inline PointCache &cache(){static PointCache data;return data;}''')
s=s.replace(',a.s,C,om)',',a.s,Cvalue(),Ovalue())').replace(',a.s,C,om,',',a.s,Cvalue(),Ovalue(),')
mark='DECLARE_CCTK_ARGUMENTS_AsterX_J0740DynRestoreVerify;'
assert s.count(mark)==1
# Keep the existing verify body as-is, append cache only after it passes.
line='extern "C" void AsterX_J0740DynRHSFinalize(CCTK_ARGUMENTS){'
i=s.index(line); j=s.rfind('}',0,i)
s=s[:j]+'''  if (balanced_point()) {
    auto &a=state();
    try {
      auto &p=cache();
      a.s.u=a.canonical;
      // The canonical outside state is volume storage; active+halo never touch exterior.
      p.table=whole_corner(*a.eos,a.s,a.mode,Cvalue(),Ovalue());
      p.geometry=a.s.vertex;
      p.time=cctk_time;
      p.iteration=cctk_iteration;
      require(p.table.hotsurface==0,"physical reference is uncovered by active cells");
      CCTK_VINFO("J0740_BALANCED_POINT seq=%zu it=%d t=%.17g active=%zu residual=%.17g",a.sequence,p.iteration,p.time,p.table.active,p.table.max_imbalance);
    } catch(const std::exception& e) {CCTK_VERROR("J0740 balanced point source: %s",e.what());}
  }
}

bool J0740ReadTensor(double x,double y,double z,int it,double time,const double *g,double *t){
 using namespace J0740Dyn;
 if(!balanced_point())return false;
 const auto &p=cache();
 // CCTK_INITIAL calls Tmunu before the first conservative capture. It is
 // recomputed in POSTINITIAL before the acceptance monitor or evolution.
 if(p.iteration<0 && it==0 && time==0.) return false;
 require(p.iteration==it && std::abs(p.time-time)<1e-12,"stale point source epoch");
 I3 i;require(coord(x,y,z,{0,0,0},i),"source vertex outside lattice");
 size_t n=Snapshot::index(i,N+1);
 const auto &v=p.geometry.at(n);
 for(size_t k=0;k<10;++k)require(std::abs(g[k]-v[k])<=1e-12*std::max({std::abs(g[k]),std::abs(v[k]),1.}),"stale point source geometry");
 std::copy_n(p.table.T.at(n).data(),10,t);
 return true;
''' +s[j:]
assert s.count('Cvalue()')>=4 and s.count('Ovalue()')>=4
p.write_text(s)
p=r/'tmunu.cxx';s=p.read_text()
s=replace(s,'namespace AsterX {','namespace AsterX {\nbool J0740ReadTensor(double,double,double,int,double,const double*,double*);')
old='        CCTK_REAL rho_avg = calc_avg_c2v<interp_order>(rho, p);'
fields=('eTtt','eTtx','eTty','eTtz','eTxx','eTxy','eTxz','eTyy','eTyz','eTzz')
s=replace(s,old,'''        if (j0740_balanced_point) {
          const double gauge[10]={alp(p.I),betax(p.I),betay(p.I),betaz(p.I),gxx(p.I),gxy(p.I),gxz(p.I),gyy(p.I),gyz(p.I),gzz(p.I)};
          double tensor[10];
          bool ready=false;
          try {ready=J0740ReadTensor(p.x,p.y,p.z,point_iteration,point_time,gauge,tensor);}
          catch(const std::exception& e){CCTK_VERROR("invalid J0740 point source: %s",e.what());}
          if (ready) {
'''+''.join(f'            {f}(p.I) = {f}(p.I) + tensor[{i}];\n' for i,f in enumerate(fields))+'''            return;
          }
        }
'''+old)
s=replace(s,'#include <cstdlib>','#include <cstdlib>\n#include <exception>')
s=replace(s,'  const bool j0740_sign_gate =','''  const bool j0740_balanced_point=std::getenv("J0740_BALANCED_POINT_SOURCE")!=nullptr;
  if(j0740_balanced_point && (!j0740_volume_evolution_candidate||CCTK_nProcs(cctkGH)!=1))
     CCTK_ERROR("J0740 point source requires dynamic volume one-rank CPU");
  const int point_iteration=cctk_iteration;
  const double point_time=cctk_time;
  const bool j0740_sign_gate =''')
p.write_text(s)
for f in (r/'tmunu.cxx',r/'native_dynamic.hxx',r/'j0740_dynamic/whole_corner.hpp',r/'j0740_dynamic/corner_source.hpp'):
 print(f,hashlib.sha256(f.read_bytes()).hexdigest())
