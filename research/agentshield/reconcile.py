"""Reconcile advisory identifiers for an exact, externally supplied package inventory.

Source fetch/identity/pagination checks must be performed before creating the
snapshot. This offline stage rejects missing or inconsistent inventory rows and
never treats absence of a known advisory as proof of safety.
"""
import json
import re
import sys
from pathlib import Path


def normalize(name):
    if not isinstance(name,str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*',name):
        raise ValueError('invalid package name')
    return re.sub(r'[-_.]+','-',name.lower())


def valid_strings(seq):
    if not isinstance(seq,list) or any(not isinstance(x,str) or not x or x.strip()!=x for x in seq):
        raise ValueError('missing or invalid advisory identifiers')
    if len(set(seq))!=len(seq):
        raise ValueError('duplicate advisory identifier')
    return set(seq)


def reconcile(pins, rows):
    expected = {}
    for n,v in pins:
        k=normalize(n)
        if k in expected or not isinstance(v,str) or not v:
            raise ValueError('duplicate or invalid inventory pin')
        expected[k]=v
    if not expected:
        raise ValueError('empty expected inventory')
    found={}
    for row in rows:
        if not isinstance(row,list) or len(row)!=5:
            raise ValueError('invalid snapshot row')
        n,v,osv,pypi,withdrawn=row
        k=normalize(n)
        if k in found or k not in expected or expected[k]!=v:
            raise ValueError('snapshot identity mismatch or duplicate')
        a=valid_strings(osv)
        w=valid_strings(withdrawn)
        if not isinstance(pypi,list):
            raise ValueError('missing PyPI source')
        p={}
        for entry in pypi:
            if not isinstance(entry,list) or len(entry)!=2:
                raise ValueError('invalid PyPI entry')
            x,aliases=entry
            valid_strings([x])
            if x in p:
                raise ValueError('duplicate PyPI advisory')
            p[x]=valid_strings(aliases)
        if set(p)&w:
            raise ValueError('active/withdrawn source conflict')
        found[k]=(a,p,w)
    if set(found)!=set(expected):
        raise ValueError('missing inventory row')
    stats=dict(pins=len(expected),flagged=0,osv=0,pypi=0,raw_osv_only=0,
               raw_pypi_only=0,alias_groups=0,groups_osv_only=0,groups_pypi_only=0)
    details=[]; source_only=[]; withdrawn_conflicts=0
    for n,(a,p,w) in sorted(found.items()):
        b=set(p)
        stats['flagged']+=bool(a|b)
        stats['osv']+=len(a);stats['pypi']+=len(b)
        stats['raw_osv_only']+=len(a-b);stats['raw_pypi_only']+=len(b-a)
        withdrawn_conflicts+=len(a&w)
        # A separate union-find for each package/version: IDs shared by several
        # packages must not erase the affected-package relationship.
        parent={}
        def root(x):
            parent.setdefault(x,x)
            while parent[x]!=x:
                parent[x]=parent[parent[x]];x=parent[x]
            return x
        def join(x,y):
            x,y=root(x),root(y)
            if x!=y:parent[max(x,y)]=min(x,y)
        for x in a|b:root(x)
        for x,aliases in p.items():
            for y in aliases:join(x,y)
        groups={}
        for x in sorted(a|b):groups.setdefault(root(x),set()).add(x)
        grouped=[]
        for members in sorted(groups.values(),key=lambda s:sorted(s)):
            in_a=sorted(members&a);in_b=sorted(members&b)
            stats['alias_groups']+=1
            stats['groups_osv_only']+=not in_b
            stats['groups_pypi_only']+=not in_a
            grouped.append({'osv':in_a,'pypi':in_b})
        if any(not g['osv'] or not g['pypi'] for g in grouped):source_only.append(n)
        details.append({'name':n,'version':expected[n],'groups':grouped,
                        'raw_osv_only':sorted(a-b),'raw_pypi_only':sorted(b-a),
                        'withdrawn_conflict':sorted(a&w),
                        'status':'BLOCK_KNOWN_MATCHES' if a|b else 'NO_KNOWN_MATCH_IN_SNAPSHOT'})
    return {'stats':stats,'decision':'BLOCK_KNOWN_MATCHES' if stats['flagged'] else 'NO_KNOWN_MATCH_IN_SNAPSHOT',
            'no_known_match_count':stats['pins']-stats['flagged'],
            'source_only_packages':source_only,'withdrawn_conflicts':withdrawn_conflicts,
            'details':details}


def main():
    if len(sys.argv)!=3:raise SystemExit('usage: python reconcile.py pins.txt snapshot.json')
    try:
        pins=[tuple(x.split('==')) for x in Path(sys.argv[1]).read_text().splitlines() if x]
        snapshot=json.loads(Path(sys.argv[2]).read_text())
        result=reconcile(pins,snapshot['rows'])
    except (ValueError,TypeError,KeyError,OSError) as exc:
        print(json.dumps({'decision':'BLOCK_INCOMPLETE_OR_INVALID','reason':str(exc)},sort_keys=True))
        return 2
    print(json.dumps(result,sort_keys=True,indent=2))
    return 1 if result['decision']=='BLOCK_KNOWN_MATCHES' else 0

if __name__=='__main__':raise SystemExit(main())
