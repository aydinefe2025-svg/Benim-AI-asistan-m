"""Apply the tested subcell bracket candidate to an isolated replay header only."""
import pathlib,sys
p=pathlib.Path(sys.argv[1]);s=p.read_text()
assert "bracket_admissible" not in s and "struct Result{" in s
a=s.index("struct Result{")
s=s[:a]+'''// Candidate: do not accept subcell moments outside the existing physical energy root bracket.
inline bool bracket_admissible(const EOS&e,const Node&n,const V&U){if(!admissible(e,n,U))return false;try{V3 q{U[1]/U[0],U[2]/U[0],U[3]/U[0]};double A=dot(q,mv(n.gi,q)),B=n.mu*A,bar=n.mu;auto fn=[&](double h){double iw=n.mu*std::sqrt(1+A/(h*h)),r=U[0]/iw;auto c=e.state(r);double eth=(h-1-c.ec-c.pc/r)/1.75,pr=c.pc+.75*r*eth;return r*h*(bar+B/(h*h))-bar*pr;};double target=U[0]+U[4];return fn(1.)<=target+1e-18&&fn(4.)>=target;}catch(const std::domain_error&){return false;}}
'''+s[a:]
a=s.index("inline Result reconstruct")
assert s[a:].count("admissible(e,n[k],")==3
s=s[:a]+s[a:].replace("admissible(e,n[k],","bracket_admissible(e,n[k],")
p.write_text(s)
