import hashlib,json,pathlib,sys,urllib.request,subprocess,os,venv
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name
from packaging.version import Version
BASE="https://raw.githubusercontent.com/home-assistant/core/2025.11.0/"
PINS={"aiohttp":"3.14.5","anyio":"4.16.0","apprise":"2.4.0","async-upnp-client":"0.49.2","asyncssh":"2.24.2","cryptography":"51.0.1","geopy":"2.5.0","h2":"4.4.1","httplib2":"0.32.1","lxml":"6.2.1","mcp":"2.3.0","pillow":"13.0.0","protobuf":"7.37.0","pyjwt":"2.15.1","pynacl":"1.6.2","pyopenssl":"26.5.1","requests":"2.34.2","restrictedpython":"9.0","sqlparse":"0.6.1","uv":"0.13.15","yt-dlp":"2026.12.12","zeroconf":"0.154.1"}
def emit(x):print(json.dumps(x,sort_keys=True),flush=True)
def fetch(path,sha):
    b=urllib.request.urlopen(BASE+path,timeout=60).read()
    assert hashlib.sha256(b).hexdigest()==sha
    return b.decode()
def sources():
    core=fetch("requirements.txt","bf44a5921cea7717458607e2d3f00f847a4b082439b120bacd45124e2aad057f")
    cons=fetch("homeassistant/package_constraints.txt","c6c8a8400ef469c8d973afedf4d30b70772c9bfb17befab7e9e2f68c6b51c09b")
    return core,cons
def requirements(text):
    return [Requirement(l.strip()) for l in text.splitlines() if l.strip() and not l.lstrip().startswith(("#","-"))]
def revise(req):
    n=canonicalize_name(req.name)
    if n not in PINS:return str(req)
    return req.name+("["+",".join(sorted(req.extras))+"]" if req.extras else "")+"=="+PINS[n]+("; "+str(req.marker) if req.marker else "")
def run(cmd):
    p=subprocess.run(cmd,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=600)
    return p.returncode,p.stdout[-16000:]
def audit():
    core,cons=sources()
    orig=requirements(core);constraints=requirements(cons)
    conflicts=[]
    for r in orig+constraints:
        n=canonicalize_name(r.name)
        if n in PINS and (r.marker is None or r.marker.evaluate()) and not r.specifier.contains(Version(PINS[n])):
            conflicts.append({"name":n,"original":str(r),"candidate":PINS[n]})
    emit({"event":"ORIGINAL_PIN_CONFLICTS","count":len(conflicts),"conflicts":conflicts})
    # A clean candidate-only environment does not represent the HA release.
    root=pathlib.Path("work");root.mkdir(exist_ok=True)
    cfile=root/"candidate.txt";cfile.write_text("\n".join(n+"=="+v for n,v in sorted(PINS.items()))+"\n")
    rfile=root/"core.txt";rfile.write_text("\n".join(revise(r) for r in orig)+"\n")
    kfile=root/"constraints.txt";kfile.write_text("\n".join(revise(r) for r in constraints)+"\n")
    for name,req,extra in [("candidate-only",cfile,[]),("modified-ha-core",rfile,["-c",str(kfile)])]:
        report=root/(name+".json")
        rc,out=run([sys.executable,"-m","pip","install","--dry-run","--ignore-installed","--only-binary=:all:","--report",str(report),"-r",str(req),*extra])
        emit({"event":"RESOLUTION","scope":name,"returncode":rc,"status":"PASS" if rc==0 else "BLOCKED","output":out})
        if rc==0:
            j=json.loads(report.read_text());xs=[{"name":canonicalize_name(x["metadata"]["name"]),"version":x["metadata"]["version"],"sha256":x.get("download_info",{}).get("archive_info",{}).get("hashes",{}).get("sha256")} for x in j["install"]]
            emit({"event":"RESOLVED","scope":name,"count":len(xs),"packages":xs})
            # Installed check only for isolated candidate scope; no production and no HA service launch.
            if name=="candidate-only":
                env=root/"env";venv.create(env,with_pip=True)
                exe=str(env/"bin/python")
                rc,out=run([exe,"-m","pip","install","--only-binary=:all:","-r",str(req)])
                emit({"event":"INSTALL","scope":name,"returncode":rc,"output":out})
                if rc==0:
                    rc,out=run([exe,"-m","pip","check"]);emit({"event":"PIP_CHECK","returncode":rc,"output":out,"status":"PASS" if rc==0 else "FAIL"})
                    rc,out=run([exe,"-c","import importlib.metadata as m; import json; print(json.dumps(sorted((d.metadata['Name'],d.version) for d in m.distributions())))"])
                    emit({"event":"INSTALLED_METADATA","returncode":rc,"output":out})
if __name__=="__main__":audit()
