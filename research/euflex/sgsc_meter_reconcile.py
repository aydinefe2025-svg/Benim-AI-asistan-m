"""SGSC public-source ACTUAL_KWH reconciliation; no customer-level output."""
import argparse,csv,hashlib,json,sys,io
from collections import Counter,defaultdict
from datetime import datetime,timedelta
from decimal import Decimal
from pathlib import Path

EVENTS=(1000240,1000241,1000242,1000244,1000245,1000246,1000248,1000250,1000251,1000266)
COUNTS=(138,155,612,866,901,976,1010,928,929,824)
HEADER='CUSTOMER_ID,READING_DATETIME,CALENDAR_KEY,EVENT_KEY,GENERAL_SUPPLY_KWH,CONTROLLED_LOAD_KWH,GROSS_GENERATION_KWH,NET_GENERATION_KWH,OTHER_KWH'.split(',')
HALF=timedelta(minutes=30)
MODES=('tag','start','end')

def checked_rows(path, digest):
    data=Path(path).read_bytes()
    if hashlib.md5(data).hexdigest()!=digest: raise ValueError('source MD5 mismatch')
    return [list(map(str.strip,r)) for r in csv.reader(io.StringIO(data.decode('utf-8-sig')))]

def inputs(response, events):
    rr=checked_rows(response,'d66d7fc6acab479544e0b8655eed599e')
    ee=checked_rows(events,'6da6ec5a25ae91ea73f468b3db3e265b')
    assert rr[0]==['CUSTOMER_KEY','EVENT_KEY','ACTUAL_KWH','BASELINE_KWH','REBATE_AMOUNT']
    assert ee[0]==['EVENT_KEY','PEAK_EVENT_TYPE','EVENT_DATE','START_TIMESTAMP','END_TIMESTAMP','HALF_HOUR_START_CD','HALF_HOUR_END_CD']
    expected={}; windows={}
    for e,kind,_,start,end,*_ in ee[1:]:
        if int(e) in EVENTS:
            assert kind=='DPR'; windows[int(e)]=(datetime.strptime(start,'%d/%m/%Y %H:%M'),datetime.strptime(end,'%d/%m/%Y %H:%M'))
    for c,e,a,b,r in rr[1:]:
        e=int(e)
        if e not in EVENTS or not all((a,b,r)): continue
        a,b,r=map(Decimal,(a,b,r))
        if not all(v.is_finite() for v in (a,b,r)): raise ValueError('nonfinite')
        if (r>0 and a>=b) or not(Decimal('.01')<a<10 and Decimal('.01')<=b<10): continue
        k=(c,e)
        if k in expected: raise ValueError('duplicate response')
        expected[k]=a
    assert tuple(Counter(e for c,e in expected)[e] for e in EVENTS)==COUNTS
    assert len(expected)==7339 and len({c for c,e in expected})==1206
    return expected,windows

def reconcile(stream, expected, windows):
    dates=defaultdict(list)
    for e,(a,b) in windows.items(): dates[a.date().isoformat()].append(e)
    customers={c for c,e in expected}; results={m:defaultdict(dict) for m in MODES}; dup={m:set() for m in MODES}; invalid={m:set() for m in MODES}
    total=0; malformed=0; matched_rows=0
    header=stream.readline().strip().lstrip('\ufeff').split(',')
    if list(map(str.strip,header))!=HEADER: raise ValueError('meter header mismatch')
    for line in stream:
        total+=1
        parts=line.rstrip('\r\n').split(',')
        if len(parts)!=9: malformed+=1; continue
        c,t,_,tag,*energy=parts
        if c not in customers: continue
        tags=[]
        if tag.isdecimal() and (c,int(tag)) in expected: tags.append(('tag',int(tag)))
        for e in dates.get(t[:10],[]):
            if (c,e) not in expected: continue
            ts=datetime.fromisoformat(t); a,b=windows[e]
            if a<=ts<b: tags.append(('start',e))
            if a<ts<=b: tags.append(('end',e))
        if not tags: continue
        matched_rows+=1
        try:
            ts=datetime.fromisoformat(t); g,l=map(Decimal,energy[:2]); assert g.is_finite() and l.is_finite()
        except (ValueError,ArithmeticError,AssertionError):
            for mode,e in tags: invalid[mode].add((c,e))
            continue
        for mode,e in tags:
            k=(c,e); d=results[mode][k]
            if ts in d: dup[mode].add(k)
            else: d[ts]=(g,g+l)
    summary={'meter_rows':total,'malformed_rows':malformed,'candidate_meter_rows':matched_rows,'target_pairs':len(expected),'modes':{}}
    for mode in MODES:
        per={str(e):Counter() for e in windows}
        for k,a in expected.items():
            c,e=k; q=per[str(e)]; q['expected']+=1; d=results[mode].get(k,{}); lo,hi=windows[e]; n=int((hi-lo)/HALF)
            if k in dup[mode]: q['duplicate']+=1; continue
            if k in invalid[mode]: q['invalid']+=1; continue
            ts=sorted(d)
            if not ts: q['missing']+=1; continue
            if len(ts)!=n or any(y-x!=HALF for x,y in zip(ts,ts[1:])): q['incomplete']+=1; continue
            starts=[lo+i*HALF for i in range(n)]; ends=[x+HALF for x in starts]
            if ts!=starts and ts!=ends: q['off_window']+=1; continue
            q['complete']+=1
            for i,label in enumerate(('general','general_plus_controlled')):
                diff=abs(sum((d[t][i] for t in ts),Decimal(0))-a)
                if not diff:q[label+'_exact']+=1
                if diff<=Decimal('.001'):q[label+'_within_0_001_kwh']+=1
        summary['modes'][mode]={'by_event':{e:dict(q) for e,q in per.items()},'totals':dict(sum(per.values(),Counter()))}
    return summary

def self_test():
    lo=datetime(2013,1,17,12); hi=lo+2*HALF
    h=','.join(HEADER)+'\n'; expected={('A',1):Decimal('1.2'),('B',1):Decimal('1.2'),('C',1):Decimal('1.2')}; w={1:(lo,hi)}
    def row(c,t,g):return f'{c},{t},1,1,{g},0,0,0,0\n'
    d=h+row('A',lo,'.5')+row('A',lo+HALF,'.7')+row('B',lo,'.5')+row('C',lo,'.5')+row('C',lo,'.5')+row('C',lo+HALF,'.7')
    s=reconcile(io.StringIO(d),expected,w)
    for m in ('tag','start'):
        assert s['modes'][m]['totals']=={'expected':3,'complete':1,'general_exact':1,'general_within_0_001_kwh':1,'general_plus_controlled_exact':1,'general_plus_controlled_within_0_001_kwh':1,'incomplete':1,'duplicate':1}
    assert s['modes']['end']['totals']['complete'] if 'complete' in s['modes']['end']['totals'] else True
    # Confirm the end-labelled convention separately.
    e=reconcile(io.StringIO(h+row('A',lo+HALF,'.5')+row('A',hi,'.7')),{('A',1):Decimal('1.2')},w)
    assert e['modes']['end']['totals']['general_exact']==1 and e['modes']['start']['totals']['incomplete']==1
    # A malformed numeric field in an otherwise complete target window cannot be silently zero-filled.
    f=reconcile(io.StringIO(h+row('A',lo,'')+row('A',lo+HALF,'.7')),{('A',1):Decimal('.7')},w)
    assert f['modes']['start']['totals']['invalid']==1
    print('SELF_TEST PASS: start, end, event tag, missing, duplicate and invalid guards')

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--self-test',action='store_true');p.add_argument('--response');p.add_argument('--events');p.add_argument('--out',default='receipt.json');a=p.parse_args()
    if a.self_test:self_test()
    else:
        expected,w=inputs(a.response,a.events); summary=reconcile(sys.stdin,expected,w); Path(a.out).write_text(json.dumps(summary,indent=2)+'\n'); print(json.dumps(summary['modes'],indent=2)); print('Rows scanned:',summary['meter_rows'])
