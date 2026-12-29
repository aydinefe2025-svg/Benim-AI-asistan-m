"""Versioned opt-in equilibrium reference for J0740's stationary trace trial."""
from pathlib import Path
import hashlib,sys
p=Path(sys.argv[1])/'AsterX/src/native_dynamic.hxx'
s=p.read_text()
a='inline double Cvalue(){return balanced_point()?-.34169037183132162:-.34255539924617057;}\ninline double Ovalue(){return balanced_point()?.01072439165389083:.010722034461550636;}'
b='''inline int trace_balanced_reference_profile(){
  static const int selected=[](){
    const char *v=std::getenv("J0740_BALANCED_EQ_MODE");
    if(!v) return 0;
    require(balanced_point() && (std::strcmp(v,"trace-joint-v2")==0 || std::strcmp(v,"trace-joint-v3")==0),
            "invalid J0740 opt-in equilibrium profile");
    return std::strcmp(v,"trace-joint-v3")==0 ? 3 : 2;
  }();
  return selected;
}
inline double Cvalue(){
 return trace_balanced_reference_profile()==3 ? -.34124006974314547 :
        trace_balanced_reference_profile()==2 ? -.34124006117859285 :
        balanced_point() ? -.34169037183132162 : -.34255539924617057;
}
inline double Ovalue(){
 return trace_balanced_reference_profile()==3 ? .010727153351604384 :
        trace_balanced_reference_profile()==2 ? .010726692318274854 :
        balanced_point() ? .01072439165389083 : .010722034461550636;
}'''
assert s.count(a)==1
p.write_text(s.replace(a,b))
print('J0740_TRACE_JOINT_PROFILES',hashlib.sha256(p.read_bytes()).hexdigest())
