import ast,json,pathlib,subprocess,sys,collections
def emit(x):print(json.dumps(x,sort_keys=True),flush=True)
root=pathlib.Path(sys.argv[1])
scope=root/"homeassistant"
assert scope.is_dir()
uses=[];members=collections.Counter();files=0;errors=[]
for p in scope.rglob("*.py"):
    try:t=ast.parse(p.read_text(encoding="utf-8"))
    except (SyntaxError,UnicodeError) as e:errors.append([str(p.relative_to(root)),str(e)]);continue
    files+=1
    aliases=set();direct={}
    for n in ast.walk(t):
        if isinstance(n,ast.Import):
            aliases.update(a.asname or a.name for a in n.names if a.name=="orjson")
        elif isinstance(n,ast.ImportFrom) and n.module=="orjson":
            direct.update({a.asname or a.name:a.name for a in n.names})
    if not aliases and not direct:continue
    hits=[]
    for n in ast.walk(t):
        if isinstance(n,ast.Attribute) and isinstance(n.value,ast.Name) and n.value.id in aliases:
            hits.append([n.lineno,n.attr]);members[n.attr]+=1
        elif isinstance(n,ast.Name) and n.id in direct:
            hits.append([n.lineno,direct[n.id]]);members[direct[n.id]]+=1
    uses.append({"file":str(p.relative_to(root)),"members":sorted(set(tuple(x) for x in hits))})
assert not errors
rev=subprocess.check_output(["git","-C",str(root),"rev-parse","HEAD"],text=True).strip()
emit({"event":"HA_ORJSON_SURFACE","revision":rev,"files_parsed":files,"direct_import_files":len(uses),"members":dict(members),"uses":uses})
# Strict JSON fallback contract: only approved JSON-native values, no implicit coercion,
# no nonfinite tokens, no duplicate keys, bounded input; incompatible extensions rejected.
import math
def check(v,depth=0):
    if depth>64:raise ValueError("depth")
    if v is None or type(v) in (bool,str):return
    if type(v) is int:
        if not -(2**63)<=v<2**64:raise ValueError("integer range")
        return
    if type(v) is float:
        if not math.isfinite(v):raise ValueError("nonfinite")
        return
    if type(v) is list:
        for x in v:check(x,depth+1)
        return
    if type(v) is dict:
        for k,x in v.items():
            if type(k) is not str:raise TypeError("nonstring key")
            check(x,depth+1)
        return
    raise TypeError("unsupported extension")
def pairs(xs):
    result={}
    for k,v in xs:
        if k in result:raise ValueError("duplicate key")
        result[k]=v
    return result
def const(v):raise ValueError("nonfinite token")
def loads(b):
    if type(b) not in (str,bytes):raise TypeError("input")
    if len(b)>1048576:raise ValueError("size")
    v=json.loads(b,object_pairs_hook=pairs,parse_constant=const);check(v);return v
def dumps(v):
    check(v);return json.dumps(v,ensure_ascii=False,allow_nan=False,separators=(",",":")).encode("utf-8")
cases=[None,True,0,2**64-1,-2**63,1.25,"Türkçe 😀",[],{},{"a":[1,{"b":False}]}]
for x in cases:assert loads(dumps(x))==x
rejects=[b'{"a":1,"a":2}',b'NaN',b'Infinity',b'18446744073709551616',b'{' ,b'['*66+b'0'+b']'*66,b' '*1048577]
for x in rejects:
    try:loads(x)
    except (ValueError,TypeError,RecursionError):pass
    else:raise AssertionError("invalid accepted")
for x in [{1:"x"},float("nan"),float("inf"),b"x",(1,2),2**64]:
    try:dumps(x)
    except (ValueError,TypeError):pass
    else:raise AssertionError("unsupported accepted")
emit({"event":"STRICT_JSON_SCOPE_TEST","roundtrips":len(cases),"rejected_inputs":len(rejects),"rejected_values":6,"status":"PASS","warning":"Restricted adapter contract only; no drop-in compatibility or vulnerability patch claim."})
