#include "whole_corner.hpp"
#include <fstream>
#include <iostream>
#include <iomanip>
using namespace j0740;
template<class T> void exact(const char*p,T *v,size_t n){std::ifstream f(p,std::ios::binary);f.read(reinterpret_cast<char*>(v),n*sizeof(T));require(bool(f)&&f.peek()==EOF,"input extent");}
template<class T> void save(const char*p,const std::vector<T>&v){std::ofstream f(p,std::ios::binary);f.write(reinterpret_cast<const char*>(v.data()),v.size()*sizeof(T));require(bool(f),"output extent");}
int main(int argc,char**argv){
 require(argc==8,"EOS metric volume canonical-mask modes output C omega (without mode path)");EOS e(argv[1]);Snapshot s;
 constexpr size_t nv=65*65*65,nc=64*64*64,sz=nv+nc;std::vector<double> raw(23*sz);std::vector<V> v(nc);std::vector<unsigned char> m(nc);
 exact(argv[2],raw.data(),raw.size());exact(argv[3],v.data(),nc);exact(argv[4],s.refine.data(),nc);
 for(size_t n=0;n<nv;++n){for(int i=0;i<4;++i)s.vertex[n][i]=raw[(12+i)*sz+n];for(int i=0;i<12;++i)s.vertex[n][4+i]=raw[i*sz+n];}
 for(size_t n=0;n<nc;++n){std::copy_n(v[n].begin(),5,s.u[n].begin());s.u[n][6]=v[n][0]*.5;m[n]=raw[16*sz+nv+n]>1.00001e-12?1:4;}
 auto q=whole_corner(e,s,m,std::stod(argv[6]),std::stod(argv[7]));save(argv[5],q.T);
 std::cout<<std::setprecision(17)<<"{\"active_cells\":"<<q.active<<",\"vertices\":"<<nv<<",\"hot_without_active_corner\":"<<q.hotsurface<<",\"max_profile_mismatch\":"<<q.max_imbalance<<"}\n";
 return q.hotsurface?2:0;
}
