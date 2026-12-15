"""Bounded multi-batch OSV/PyPI audit; no target packages installed."""
import argparse, hashlib, json
from pathlib import Path
from datetime import datetime, timezone
from live_collect import OSV, PIN, fetch, decode_json, require, collect
from reconcile import normalize, valid_strings, reconcile

MAX_PINS=1000
BATCH_SIZE=100
MAX_PAGES=8

def checked_inventory(pins):
    result=[]; seen=set()
    for n,v in pins:
        require(isinstance(n,str) and isinstance(v,str) and PIN.fullmatch(n+'=='+v),'not an exact literal pin')
        n=normalize(n); require(n not in seen,'duplicate inventory pin');seen.add(n);result.append((n,v))
        require(len(result)<=MAX_PINS,'inventory limit exceeded')
    require(bool(result),'empty inventory')
    return result

def parse_inventory(raw):
    pins=[]
    for line in raw.decode('utf-8').splitlines():
        line=line.strip()
        if not line or line.startswith('#'):continue
        m=PIN.fullmatch(line);require(m is not None,'unsupported manifest line');pins.append(m.groups())
    return checked_inventory(pins)

def collect_inventory(pins,transport=fetch):
    pins=checked_inventory(pins); sources=[];rows=[]
    def read(url,payload=None):
        raw=transport(url,payload)
        require(isinstance(raw,bytes) and 0<len(raw)<=10_000_000,'invalid response size')
        sources.append({'url':url,'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),
                        'request_sha256':hashlib.sha256(b'' if payload is None else json.dumps(payload).encode()).hexdigest()})
        return raw
    def complete(url,payload=None):
        if url!=OSV:return read(url,payload)
        queries=payload['queries']; pending=list(enumerate(queries)); ids=[[] for _ in queries];tokens=[set() for _ in queries]
        for _ in range(MAX_PAGES):
            doc=decode_json(read(url,{'queries':[q for _,q in pending]}))
            require(isinstance(doc,dict) and set(doc)=={'results'},'invalid OSV batch object')
            results=doc['results'];require(isinstance(results,list) and len(results)==len(pending),'incomplete OSV batch')
            next_pending=[]
            for (i,q),r in zip(pending,results):
                require(isinstance(r,dict) and set(r)<= {'vulns','next_page_token'},'invalid OSV result')
                v=r.get('vulns',[]);require(isinstance(v,list) and all(isinstance(a,dict) for a in v),'invalid advisory list')
                new=[a.get('id') for a in v];valid_strings(new)
                require(not set(ids[i])&set(new),'duplicate advisory across pages');ids[i].extend(new)
                if 'next_page_token' in r:
                    token=r['next_page_token'];require(isinstance(token,str) and 0<len(token)<=8192 and token not in tokens[i],'invalid or repeated page token')
                    tokens[i].add(token);next_pending.append((i,{**q,'page_token':token}))
            if not next_pending:
                return json.dumps({'results':[{'vulns':[{'id':a} for a in group]} for group in ids]}).encode()
            pending=next_pending
        raise ValueError('OSV page budget exhausted')
    for i in range(0,len(pins),BATCH_SIZE):
        result=collect(pins[i:i+BATCH_SIZE],complete)
        rows.extend(result['rows'])
    return {'collected_at':datetime.now(timezone.utc).isoformat(),'rows':rows,'sources':sources,'result':reconcile(pins,rows)}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('manifest');p.add_argument('--sha256',required=True);a=p.parse_args()
    try:
        raw=Path(a.manifest).read_bytes();require(hashlib.sha256(raw).hexdigest()==a.sha256,'manifest hash mismatch')
        result=collect_inventory(parse_inventory(raw));result['manifest_sha256']=a.sha256
    except (OSError,ValueError,TypeError,KeyError,UnicodeError) as e:
        print(json.dumps({'decision':'BLOCK_INCOMPLETE_OR_INVALID','reason':str(e)}));return 2
    print(json.dumps(result,sort_keys=True));return int(result['result']['decision']=='BLOCK_KNOWN_MATCHES')
if __name__=='__main__':raise SystemExit(main())
