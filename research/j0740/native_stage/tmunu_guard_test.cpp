#include "j0740_tmunu_admissibility.hxx"
#include <array>
#include <fstream>
#include <iostream>
#include <string>
using namespace j0740_tmunu_guard;
int main(int argc,char**argv){if(argc!=3)return 3;bool red=std::string(argv[2])=="red";std::ifstream in(argv[1],std::ios::binary);std::array<double,12> r;size_t total=0,invalid=0,changed=0;while(in.read((char*)r.data(),sizeof(r))){bool fallback=!red&&use_second(r[0],r[1],r[2]);const double* a=r.data()+(fallback?6:0);++total;changed+=fallback;invalid+=!valid(a[0],a[1],a[2]);for(int i=3;i<6;i++)if(!finite64(a[i]))return 4;}if(total!=274625||in.gcount()!=0)return 5;int negative=0;negative+=!valid(0,1,1);negative+=!valid(1,-1,1);negative+=!valid(1,1,-1);negative+=!valid(std::numeric_limits<double>::quiet_NaN(),1,1);negative+=!valid(1,std::numeric_limits<double>::infinity(),1);negative+=!valid(1,1,-std::numeric_limits<double>::infinity());std::cout<<"{\"nodes\":"<<total<<",\"fallback\":"<<changed<<",\"invalid\":"<<invalid<<",\"negative_controls\":"<<negative<<"}\n";return invalid||changed!=2962||negative!=6?2:0;}
