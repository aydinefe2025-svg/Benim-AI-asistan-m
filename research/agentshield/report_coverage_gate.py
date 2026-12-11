"""Fail-closed coverage check for pip-audit JSON against an independent pin inventory."""
import argparse, json, re
from pathlib import Path
from packaging.version import Version

NAME=re.compile(r'[A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?\Z')

def require(condition, message):
    if not condition: raise ValueError(message)

def load_json(raw):
    def pairs(items):
        obj={}
        for k,v in items:
            require(k not in obj,'duplicate JSON key')
            obj[k]=v
        return obj
    def reject(x): raise ValueError('nonfinite JSON number')
    return json.loads(raw,object_pairs_hook=pairs,parse_constant=reject)

def identity(item):
    require(isinstance(item,dict),'invalid package record')
    name=item.get('name'); version=item.get('version')
    require(isinstance(name,str) and NAME.fullmatch(name),'invalid package name')
    require(isinstance(version,str) and version==version.strip(),'invalid version')
    return re.sub(r'[-_.]+','-',name).lower(),str(Version(version))

def index(items):
    require(isinstance(items,list) and bool(items),'empty or invalid inventory')
    result={}
    for item in items:
        name,version=identity(item)
        require(name not in result,'duplicate package: '+name)
        result[name]=(version,item)
    return result

def strings(item,key):
    values=item.get(key,[])
    require(isinstance(values,list) and all(isinstance(x,str) and x.strip() and x==x.strip() for x in values),'invalid '+key)
    require(len(set(values))==len(values),'duplicate '+key)
    return values

def inspect(inventory,report,exit_code):
    try:
        require(type(exit_code) is int and exit_code in (0,1),'scanner error or invalid exit')
        expected=index(inventory)
        require(isinstance(report,dict),'invalid report')
        scanned=index(report.get('dependencies'))
        require(expected.keys()==scanned.keys(),'inventory coverage mismatch')
        findings=[]
        for name,(version,entry) in sorted(scanned.items()):
            require(expected[name][0]==version,'version mismatch: '+name)
            require('skip_reason' not in entry,'skipped dependency: '+name)
            vulns=entry.get('vulns');require(isinstance(vulns,list),'invalid findings list')
            seen=set()
            for v in vulns:
                require(isinstance(v,dict),'invalid finding')
                aid=v.get('id');require(isinstance(aid,str) and aid.strip() and aid==aid.strip(),'invalid advisory ID')
                require(aid not in seen,'duplicate advisory ID');seen.add(aid)
                findings.append({'name':name,'version':version,'id':aid,'aliases':strings(v,'aliases'),'fix_versions':strings(v,'fix_versions')})
        require(exit_code==int(bool(findings)),'scanner exit inconsistent with report')
        return {'status':'BLOCK' if findings else 'NO_REPORTED_FINDINGS','coverage':len(scanned),'findings':findings}
    except (ValueError,TypeError,OverflowError) as exc:
        return {'status':'REJECT','reason':str(exc),'findings':[]}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('inventory');p.add_argument('report');p.add_argument('--scanner-exit',type=int,required=True);a=p.parse_args()
    try: r=inspect(load_json(Path(a.inventory).read_text()),load_json(Path(a.report).read_text()),a.scanner_exit)
    except (ValueError,OSError,UnicodeError) as e:r={'status':'REJECT','reason':str(e),'findings':[]}
    print(json.dumps(r,sort_keys=True));return {'NO_REPORTED_FINDINGS':0,'BLOCK':1,'REJECT':2}[r['status']]
if __name__=='__main__':raise SystemExit(main())
