"""Research-only SGSC baseline hypotheses and actual-meter residuals.

No individual customer IDs, records or payment instructions are emitted.
Predeclared methods; no tuning on event outcomes. No original tariff claim.
"""
import argparse,io,json,sys
from collections import Counter,defaultdict
from datetime import datetime,timedelta
from decimal import Decimal
from pathlib import Path
from statistics import median
from sgsc_meter_reconcile import EVENTS,HEADER,HALF,inputs,checked_rows

TOL=Decimal('.001')
SHIFTS=(-4,-3,-2,-1,1,2,3,4)
FOCUS=(1000242,1000266)
METHODS=('prior_day','prior_week','immediate_pre_event','weekday_mean5',
         'weekday_mean10','weekday_high3of5','weekday_high5of10','weekday_median5')

def schedule(windows,excluded):
    lookup=defaultdict(list); methods={}; counts={}
    for e,(lo,hi) in windows.items():
        n=int((hi-lo)/HALF); assert n>0 and lo+n*HALF==hi
        counts[e]=n
        days=[i for i in range(1,29) if (lo-timedelta(days=i)).weekday()<5
              and (lo-timedelta(days=i)).date() not in excluded]
        def allowed(i): return [i] if (lo-timedelta(days=i)).date() not in excluded else []
        methods[e]={'prior_day':allowed(1),'prior_week':allowed(7),
          'immediate_pre_event':['pre'],'weekday_mean5':days[:5] if len(days)>=5 else [],
          'weekday_mean10':days[:10] if len(days)>=10 else [],
          'weekday_high3of5':days[:5] if len(days)>=5 else [],
          'weekday_high5of10':days[:10] if len(days)>=10 else [],
          'weekday_median5':days[:5] if len(days)>=5 else []}
        labels={0}
        if e in FOCUS: labels.update('shift:'+str(s) for s in SHIFTS)
        for ds in methods[e].values(): labels.update(ds)
        for label in labels:
            if label=='pre': start=lo-(hi-lo)
            elif isinstance(label,str) and label.startswith('shift:'): start=lo+int(label.split(':')[1])*HALF
            else: start=lo-timedelta(days=label)
            for i in range(n):
                t=start+(i+1)*HALF
                lookup[t.isoformat(sep=' ',timespec='minutes')].append((e,label,1<<i,t))
    return lookup,methods,counts

def prediction(method,values):
    if method=='weekday_median5': return median(values)
    if method=='weekday_high3of5': values=sorted(values,reverse=True)[:3]
    if method=='weekday_high5of10': values=sorted(values,reverse=True)[:5]
    return sum(values,Decimal(0))/len(values)

def study(stream,expected,baseline,windows,excluded):
    lookup,methods,counts=schedule(windows,excluded)
    targets=set(expected); customers={c for c,e in targets}
    states={}; seen=set(); malformed=0; total=0
    h=stream.readline().strip().lstrip('\ufeff').split(',')
    if list(map(str.strip,h))!=HEADER: raise ValueError('meter header mismatch')
    for line in stream:
        total+=1
        # Select dates and target customers before decoding energy.
        parts=line.split(',',4)
        if len(parts)!=5: malformed+=1; continue
        c,t,_,tag,energy=parts
        if c not in customers: continue
        seen.add(c)
        key=t[:16].replace('T',' ')
        selected=lookup.get(key)
        if not selected: continue
        eligible=[(e,label,bit,ts) for e,label,bit,ts in selected if (c,e) in targets]
        if not eligible: continue
        try:
            timestamp=datetime.fromisoformat(t)
            fields=energy.rstrip('\r\n').split(',')
            if len(fields)!=5: raise ValueError('energy field count')
            g,l=map(Decimal,fields[:2])
            if not g.is_finite() or not l.is_finite(): raise ValueError('nonfinite')
        except (ValueError,ArithmeticError):
            timestamp=None; g=Decimal(0)
        for e,label,bit,ts in eligible:
            k=(c,e,label); a=states.setdefault(k,[0,Decimal(0),False])
            if timestamp!=ts or a[0]&bit: a[2]=True
            else: a[0]|=bit; a[1]+=g
    def value(c,e,label):
        a=states.get((c,e,label))
        if a is None:return None,'missing'
        if a[2]:return None,'invalid_or_duplicate'
        if a[0]!=(1<<counts[e])-1:return None,'incomplete'
        return a[1],'complete'
    actual=defaultdict(Counter)
    base=defaultdict(lambda:defaultdict(lambda:{'n':0,'exact':0,'within_0_001':0,'missing':0,'abs_sum':Decimal(0),'signed_sum':Decimal(0)}))
    shift_stats=defaultdict(lambda:defaultdict(Counter))
    common=defaultdict(lambda:{'n':0,'abs_sum':Decimal(0),'signed_sum':Decimal(0),'within_0_001':0})
    for (c,e),reference in expected.items():
        q=actual[e];q['expected']+=1
        v,status=value(c,e,0);q[status]+=1
        if status=='missing':q['customer_seen_anywhere' if c in seen else 'customer_absent_entire_archive']+=1
        if v is not None:
            diff=v-reference;d=abs(diff)
            if not d:q['exact']+=1
            if d<=TOL:q['within_0_001']+=1
            else:
                q['outside_0_001']+=1
                q['higher' if diff>0 else 'lower']+=1
                if d<=Decimal('.01'):q['error_0_001_to_0_01']+=1
                elif d<=Decimal('.1'):q['error_0_01_to_0_1']+=1
                elif d<=1:q['error_0_1_to_1']+=1
                else:q['error_over_1']+=1
        if e in FOCUS:
            original_ok=v is not None and abs(v-reference)<=TOL
            for shift in SHIFTS:
                shifted,st=value(c,e,'shift:'+str(shift)); z=shift_stats[e][shift]
                z['expected']+=1; z[st]+=1
                if shifted is not None and abs(shifted-reference)<=TOL:
                    z['within_0_001']+=1
                    z['preserved_original_match' if original_ok else 'new_candidate_match']+=1
                elif original_ok: z['lost_original_match']+=1
        predictions={}
        for name,ds in methods[e].items():
            a=base[name][e]
            vv=[value(c,e,label)[0] for label in ds]
            if not vv or any(x is None for x in vv):
                a['missing']+=1;continue
            p=prediction(name,vv);predictions[name]=p;delta=p-baseline[(c,e)];d=abs(delta)
            a['n']+=1;a['exact']+=int(d==0);a['within_0_001']+=int(d<=TOL)
            a['abs_sum']+=d;a['signed_sum']+=delta
        if set(predictions)==set(METHODS):
            for name,p in predictions.items():
                q=common[name];delta=p-baseline[(c,e)];d=abs(delta)
                q['n']+=1;q['abs_sum']+=d;q['signed_sum']+=delta;q['within_0_001']+=int(d<=TOL)
    def summarize(a):
        n=a['n']
        return {**{k:v for k,v in a.items() if k not in ('abs_sum','signed_sum')},
                'mae_kwh':str(a['abs_sum']/n) if n else None,
                'mean_signed_error_kwh':str(a['signed_sum']/n) if n else None}
    out={}
    for name,per in base.items():
        agg={k:sum((a[k] for a in per.values())) for k in next(iter(per.values()))}
        out[name]={'totals':summarize(agg),'by_event':{str(e):summarize(a) for e,a in per.items()}}
    return {'meter_rows':total,'malformed_rows':malformed,'target_pairs':len(expected),
            'actual_totals':dict(sum(actual.values(),Counter())),
            'actual_by_event':{str(e):dict(a) for e,a in actual.items()},'baseline_candidates':out,
            'common_support_baseline':{name:summarize(a) for name,a in common.items()},
            'focus_time_shift_diagnostic':{str(e):{str(k):dict(v) for k,v in p.items()} for e,p in shift_stats.items()},
            'warning':'Candidate historical models, not original tariff or counterfactual proof. Weekdays exclude published event dates; no holiday/weather adjustment.'}

def self_test():
    lo=datetime(2013,1,17,12);hi=lo+2*HALF
    w={1:(lo,hi)}
    exp={('A',1):Decimal('1.2'),('B',1):Decimal('1.2'),('C',1):Decimal('1.2')}
    b={k:Decimal('1.2') for k in exp}
    def row(c,t,g):return f'{c},{t},1,1,{g},0,0,0,0\n'
    h=','.join(HEADER)+'\n'
    data=h+row('A',lo+HALF,'.5')+row('A',hi,'.7')+row('A',lo-HALF,'.5')+row('A',lo,'.7')
    data+=row('B',lo+HALF,'.5')+row('B',lo+HALF,'.5')+row('B',hi,'.7')
    s=study(io.StringIO(data),exp,b,w,{lo.date()})
    a=s['actual_totals'];assert a['exact']==1 and a['invalid_or_duplicate']==1 and a['missing']==1 and a['customer_absent_entire_archive']==1
    x=s['baseline_candidates']['immediate_pre_event']['totals'];assert x['n']==1 and x['exact']==1 and x['missing']==2
    assert prediction('weekday_high3of5',list(map(Decimal,range(1,6))))==4
    assert prediction('weekday_median5',list(map(Decimal,range(1,6))))==3
    # Focus event: known shifted window and original mismatch; no per-pair correction.
    e=FOCUS[0]; w2={e:(lo,hi)}; k=('A',e)
    d=h+row('A',lo+HALF,'.1')+row('A',hi,'.2')+row('A',hi+HALF,'1.0')
    q=study(io.StringIO(d),{k:Decimal('1.2')},{k:Decimal('1.2')},w2,{lo.date()})
    assert q['focus_time_shift_diagnostic'][str(e)]['1']['new_candidate_match']==1
    assert q['actual_totals']['outside_0_001']==1
    print('BASELINE SELF_TEST PASS: end label, duplicate, absent, pre-event, high3, median, shifted window')

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--self-test',action='store_true');p.add_argument('--response');p.add_argument('--events');p.add_argument('--out',default='baseline_receipt.json');a=p.parse_args()
    if a.self_test:self_test()
    else:
        exp,w=inputs(a.response,a.events)
        r=checked_rows(a.response,'d66d7fc6acab479544e0b8655eed599e')
        baseline={(c,int(e)):Decimal(b) for c,e,_,b,_ in r[1:] if (c,int(e)) in exp}
        assert set(baseline)==set(exp)
        events=checked_rows(a.events,'6da6ec5a25ae91ea73f468b3db3e265b')
        excluded={datetime.strptime(x[3],'%d/%m/%Y %H:%M').date() for x in events[1:] if x[3]}
        out=study(sys.stdin,exp,baseline,w,excluded)
        Path(a.out).write_text(json.dumps(out,indent=2)+'\n')
        print(json.dumps(out,indent=2))
        actual=out['actual_totals']
        assert out['meter_rows']==344518791 and actual['expected']==7339
        assert actual['complete']==7300 and actual['within_0_001']==7116 and actual['exact']==4026
