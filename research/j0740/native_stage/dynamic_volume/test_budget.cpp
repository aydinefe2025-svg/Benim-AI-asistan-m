#include "entropy_budget.hpp"
#include <iostream>
#include <iomanip>
using namespace j0740;
static FullStage read_ledger(const char* p){FullStage f;f.rhs.resize(NC);f.source.resize(NC);for(auto&a:f.flux)a.resize(NF);std::ifstream s(p,std::ios::binary);s.read((char*)f.rhs.data(),NC*sizeof(V7));s.read((char*)f.source.data(),NC*sizeof(V7));for(auto&a:f.flux)s.read((char*)a.data(),NF*sizeof(V7));require(bool(s),"read ledger");return f;}
static std::vector<V7> read_u(const char*p){std::vector<V7> u(NC);std::ifstream s(p,std::ios::binary);s.read((char*)u.data(),NC*sizeof(V7));require(bool(s)&&s.peek()==EOF,"base read");return u;}
static void scalar_rhs(FullStage&f){for(int n=0;n<NC;++n){double v=0;auto id=idof(n);for(int d=0;d<3;++d){int m=faceidx(id,d);v+=(f.flux[d][m][5]-f.flux[d][m+1][5])/Snapshot::dx;}f.rhs[n][5]=v;}}
static void invariant(const FullStage&a,const FullStage&b){for(int n=0;n<NC;++n){for(int j:{0,1,2,3,4,6})require(a.rhs[n][j]==b.rhs[n][j],"physical RHS changed");require(a.source[n]==b.source[n],"source changed");}for(int d=0;d<3;++d)for(int m=0;m<NF;++m)for(int j:{0,1,2,3,4,6})require(a.flux[d][m][j]==b.flux[d][m][j],"physical face changed");}
int main(int argc,char**argv){require(argc==3,"base and actual face ledger");auto u=read_u(argv[1]);auto f=read_ledger(argv[2]);auto orig=f;RKEntropyBudget b;b.begin(u,.1875);size_t changes=0;for(int s=0;s<4;++s){f=orig;changes+=b.apply(f);invariant(orig,f);}long double init=0,fin=0;for(int n=0;n<NC;++n){init+=u[n][5];fin+=b.partial[n];require(b.partial[n]>=0,"final negative");}require(std::abs(fin-init)<1e-12,"total entropy changed");std::cout<<std::setprecision(17)<<"actual_initial_face_replay changes="<<changes<<" budget="<<(double)(fin-init)<<" hydro_unchanged=1\n";
 // Manufactured deliberate overshoot: a positive donor with two outgoing
 // faces, zero-entropy neighbour and an RK weighted budget. The old method
 // would give a negative donor even if the instantaneous stage is positive.
 FullStage z;z.rhs.resize(NC);z.source.resize(NC);for(auto&a:z.flux)a.resize(NF);std::vector<V7> x(NC);I3 id{31,31,31};int n=Snapshot::index(id,N);x[n][5]=1;RKEntropyBudget c;c.begin(x,.1875);for(int s=0;s<4;++s){for(auto&a:z.flux)std::fill(a.begin(),a.end(),V7{});z.flux[0][faceidx(id,0)+1][5]=8;z.flux[1][faceidx(id,1)+1][5]=8;scalar_rhs(z);auto raw=z;require(s!=0||x[n][5]+.09375*z.rhs[n][5]<0,"manufactured red missing");require(c.apply(z)>0,"limiter did not engage");invariant(raw,z);}long double sum=0;for(auto v:c.partial){require(v>=0,"manufactured negative");sum+=v;}require(std::abs(sum-1)<1e-14,"manufactured nonconservation");std::cout<<"manufactured_overshoot_repaired=1 total="<<(double)sum<<"\n";
}
