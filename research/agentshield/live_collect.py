"""Collect exact-version public OSV/PyPI metadata, never install packages."""
import argparse, hashlib, json, re, sys, urllib.request
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote
from reconcile import normalize, reconcile, valid_strings

OSV='https://api.osv.dev/v1/querybatch'
PYPI='https://pypi.org/pypi/'
PIN=re.compile(r'([A-Za-z0-9][A-Za-z0-9_.-]*)==([0-9][A-Za-z0-9.!+_-]*)\Z')

def require(ok,msg):
    if not ok: raise ValueError(msg)

def checked_pins(pins):
    result=[]; seen=set()
    for n,v in pins:
        require(isinstance(n,str) and isinstance(v,str) and PIN.fullmatch(n+'=='+v),'not an exact literal pin')
        n=normalize(n); require(n not in seen,'duplicate pin');seen.add(n);result.append((n,v))
    require(0<len(result)<=100,'inventory empty or beyond bounded batch')
    return result

def parse_manifest(raw):
    pins=[]
    for line in raw.decode('utf-8').splitlines():
        line=line.strip()
        if not line or line.startswith('#'):continue
        m=PIN.fullmatch(line);require(m is not None,'unsupported manifest line');pins.append(m.groups())
    return checked_pins(pins)

def decode_json(raw):
    def pairs(items):
        d={}
        for k,v in items:require(k not in d,'duplicate JSON key');d[k]=v
        return d
    def bad(_):raise ValueError('nonfinite JSON')
    return json.loads(raw,object_pairs_hook=pairs,parse_constant=bad)

def fetch(url,payload=None):
    body=None if payload is None else json.dumps(payload).encode()
    req=urllib.request.Request(url,data=body,headers={'User-Agent':'CANO-AgentShield-research/1.0','Accept':'application/json','Content-Type':'application/json'})
    with urllib.request.urlopen(req,timeout=20) as response:
        require(response.status==200 and response.geturl()==url,'unexpected HTTP response')
        raw=response.read(10_000_001)
    require(0<len(raw)<=10_000_000,'invalid response size')
    return raw

def collect(pins,transport=fetch):
    pins=checked_pins(pins); sources=[]
    def read(url,payload=None):
        raw=transport(url,payload); doc=decode_json(raw)
        require(isinstance(doc,dict),'invalid response object')
        sources.append({'url':url,'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw)})
        return doc
    batch=read(OSV,{'queries':[{'package':{'ecosystem':'PyPI','name':n},'version':v} for n,v in pins]})
    results=batch.get('results');require(isinstance(results,list) and len(results)==len(pins),'incomplete OSV batch')
    rows=[]
    for (n,v),r in zip(pins,results):
        require(isinstance(r,dict) and set(r)<= {'vulns','next_page_token'} and not r.get('next_page_token'),'incomplete or invalid OSV result')
        osv=r.get('vulns',[]);require(isinstance(osv,list),'invalid OSV advisories')
        ids=[a['id'] for a in osv];valid_strings(ids)
        p=read(PYPI+quote(n,safe='')+'/'+quote(v,safe='')+'/json')
        info=p.get('info');require(isinstance(info,dict) and normalize(info.get('name'))==n and info.get('version')==v,'PyPI identity mismatch')
        vulns=p.get('vulnerabilities');require(isinstance(vulns,list),'missing PyPI advisories')
        active=[];withdrawn=[];seen=set()
        for a in vulns:
            aid=a['id'];valid_strings([aid]);require(aid not in seen,'duplicate PyPI advisory');seen.add(aid)
            aliases=a['aliases'];valid_strings(aliases)
            w=a['withdrawn'];require(w is None or isinstance(w,str) and bool(w.strip()),'invalid withdrawal marker')
            if w is None:active.append([aid,aliases])
            else:withdrawn.append(aid)
        rows.append([n,v,ids,active,withdrawn])
    result=reconcile(pins,rows)
    return {'collected_at':datetime.now(timezone.utc).isoformat(),'rows':rows,'sources':sources,'result':result}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('manifest');p.add_argument('--sha256',required=True);a=p.parse_args()
    try:
        raw=Path(a.manifest).read_bytes();require(hashlib.sha256(raw).hexdigest()==a.sha256,'manifest hash mismatch')
        result=collect(parse_manifest(raw));result['manifest_sha256']=a.sha256
    except (OSError,ValueError,TypeError,KeyError,UnicodeError) as e:
        print(json.dumps({'decision':'BLOCK_INCOMPLETE_OR_INVALID','reason':str(e)}));return 2
    print(json.dumps(result,sort_keys=True));return int(result['result']['decision']=='BLOCK_KNOWN_MATCHES')
if __name__=='__main__':raise SystemExit(main())
