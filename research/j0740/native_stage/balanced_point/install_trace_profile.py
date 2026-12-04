"""Second opt-in equilibrium reference for J0740's stationary trace trial."""
from pathlib import Path
import hashlib,sys
p=Path(sys.argv[1])/'AsterX/src/native_dynamic.hxx'
s=p.read_text()
a='inline double Cvalue(){return balanced_point()?-.34169037183132162:-.34255539924617057;}\ninline double Ovalue(){return balanced_point()?.01072439165389083:.010722034461550636;}'
b='''inline bool use_trace_balanced_reference(){
  static const bool selected=[](){
    const char *v=std::getenv("J0740_BALANCED_EQ_MODE");
    if(!v) return false;
    require(balanced_point() && std::strcmp(v,"trace-joint-v2")==0,
            "invalid J0740 opt-in equilibrium profile");
    return true;
  }();
  return selected;
}
inline double Cvalue(){
 return use_trace_balanced_reference() ? -.34124006117859285 :
        balanced_point() ? -.34169037183132162 : -.34255539924617057;
}
inline double Ovalue(){
 return use_trace_balanced_reference() ? .010726692318274854 :
        balanced_point() ? .01072439165389083 : .010722034461550636;
}'''
assert s.count(a)==1
p.write_text(s.replace(a,b))
print('J0740_TRACE_JOINT_V2',hashlib.sha256(p.read_bytes()).hexdigest())
