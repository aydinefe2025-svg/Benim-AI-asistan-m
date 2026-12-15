"""EU-Flex V2: preserve UKPN V1; add independent NESO settlement audit.
Normalized CSV inputs; no bank payment or production forecast is certified.
"""
import argparse, csv, json
from datetime import datetime, timezone
from decimal import Decimal as D
from zoneinfo import ZoneInfo
from settlement_gate_v1 import reconcile, read, number

CUTOFF='2026-10-07'
HOLDOUT_START='2025-04-01'
FACTOR=D('0.7657204934130232')

def utc(value, zone):
    dt=datetime.fromisoformat(value.replace('Z','+00:00'))
    if dt.tzinfo is not None:
        return dt.astimezone(timezone.utc)
    if not zone: raise ValueError('timezone required for naive time')
    z=ZoneInfo(zone)
    valid={dt.replace(tzinfo=z,fold=f).astimezone(timezone.utc) for f in (0,1) if dt.replace(tzinfo=z,fold=f).astimezone(timezone.utc).astimezone(z).replace(tzinfo=None)==dt}
    if len(valid)!=1: raise ValueError('ambiguous or nonexistent local time; supply explicit offset')
    return valid.pop()

def nullable(r,k):
    v=r[k]
    return None if v is None or not str(v).strip() else number(str(v))

def eligible(r):
    return (HOLDOUT_START<=r['date']<CUTOFF and r['requirement_type']=='Live' and r.get('event_tag')=='Energy' and r.get('event_type')=='Downwards')

def audit(rows, zone=None):
    seen=set(); intervals=set(); groups={}
    for r in rows:
        resource=r['resource']; raw_id=r['row_id']
        if raw_id is None or isinstance(raw_id,bool): raise ValueError('invalid source row ID')
        rid=str(raw_id).strip()
        if not rid.isascii() or not rid.isdecimal() or int(rid)<=0: raise ValueError('invalid source row ID')
        rid=str(int(rid))
        if resource not in ('archive','current') or not rid: raise ValueError('invalid source identity')
        k=resource,rid
        if k in seen: raise ValueError('duplicate source row')
        seen.add(k)
        day=datetime.strptime(r['date'],'%Y-%m-%d').date().isoformat()
        if r['date']!=day: raise ValueError('noncanonical delivery date')
        if r['requirement_type'] not in ('Live','Test'): raise ValueError('unknown service requirement')
        start=utc(day+'T'+r['start'] if 'T' not in r['start'] else r['start'],zone)
        end=utc(day+'T'+r['end'] if 'T' not in r['end'] else r['end'],zone)
        # Delivery date must agree with the start time in the declared source zone.
        local_start=start.astimezone(ZoneInfo(zone)) if zone else datetime.fromisoformat(r['start'].replace('Z','+00:00'))
        if local_start.date().isoformat()!=day: raise ValueError('delivery date conflicts with timestamp')
        h=D(str((end-start).total_seconds()))/3600
        if h!=D('0.5'): raise ValueError('expected explicit 30 minute interval')
        event=str(r.get('event_id') or '').strip()
        if resource=='current':
            if not event.isascii() or not event.isdecimal() or int(event)<=0: raise ValueError('invalid current event ID')
            event=str(int(event))
            tag,direction=r.get('event_tag'),r.get('event_type')
            # Legacy CSVs omit both classifications; such rows are not forecast eligible.
            if not (tag in (None,'') and direction in (None,'')) and (tag not in ('Energy','System') or direction not in ('Upwards','Downwards')):
                raise ValueError('unknown or incomplete current classification')
        if event or resource=='archive':
            # Classifications describe the event; they cannot create a second identity.
            ik=(resource,event if resource=='current' else None,start,end,r['requirement_type'])
            if ik in intervals: raise ValueError('duplicate event interval/group; resolve source grain')
            intervals.add(ik)
        a,b=number(str(r['procured_mw'])),number(str(r['bid_gbp']))
        s,c=nullable(r,'settled_mw'),nullable(r,'settled_gbp')
        if a<0: raise ValueError('negative procured magnitude; normalize direction explicitly')
        g=groups.setdefault(resource,dict(rows=0,matched_rows=0,pending_rows=0,positive_matched_rows=0,matched_bid_gbp=D(0),reported_settlement_gbp=D(0),pending_bid_gbp=D(0),negative_settled_volume_rows=0,negative_settled_amount_rows=0,negative_settled_amount_gbp=D(0),negative_amount_nonnegative_volume_rows=0,negative_amount_missing_volume_rows=0,zero_settled_amount_rows=0,positive_settled_amount_rows=0,missing_settled_amount_rows=0,reported_signed_settled_mwh=D(0),positive_target_mwh=D(0),positive_delivered_mwh=D(0),historical_model_eligible=0,model_matched_rows=0,baseline_abs_error_gbp=D(0),historical_model_abs_error_gbp=D(0)))
        g['rows']+=1
        # Preserve signed source values; their physical interpretation is not certified.
        if s is not None and s<0:g['negative_settled_volume_rows']+=1
        # Financial sign is independent of physical volume and pair completeness.
        if c is None:g['missing_settled_amount_rows']+=1
        elif c<0:
            g['negative_settled_amount_rows']+=1;g['negative_settled_amount_gbp']+=c
            if s is None:g['negative_amount_missing_volume_rows']+=1
            elif s>=0:g['negative_amount_nonnegative_volume_rows']+=1
        elif c==0:g['zero_settled_amount_rows']+=1
        else:g['positive_settled_amount_rows']+=1
        allowed=eligible(r)
        if allowed:g['historical_model_eligible']+=1
        if s is None or c is None:
            g['pending_rows']+=1;g['pending_bid_gbp']+=b;continue
        g['matched_rows']+=1;g['matched_bid_gbp']+=b;g['reported_settlement_gbp']+=c
        g['reported_signed_settled_mwh']+=s*h
        if a>0 and s>=0:
            g['positive_matched_rows']+=1;g['positive_target_mwh']+=a*h;g['positive_delivered_mwh']+=s*h
        if allowed:
            g['model_matched_rows']+=1;g['baseline_abs_error_gbp']+=abs(b-c);g['historical_model_abs_error_gbp']+=abs(b*FACTOR-c)
    if not seen: raise ValueError('empty dataset')
    for g in groups.values():
        g['delivery_ratio']=g['positive_delivered_mwh']/g['positive_target_mwh'] if g['positive_target_mwh'] else None
        g['settlement_to_bid_ratio']=g['reported_settlement_gbp']/g['matched_bid_gbp'] if g['matched_rows'] and g['matched_bid_gbp'] else None
        if not g['matched_rows']:
            g['reported_settlement_gbp']=None
            g['reported_signed_settled_mwh']=None
        n=g['model_matched_rows']
        base, model=g.pop('baseline_abs_error_gbp'),g.pop('historical_model_abs_error_gbp')
        g['baseline_mae_gbp']=base/n if n else None
        g['historical_model_mae_gbp']=model/n if n else None
    return {'groups':groups,'source_rows':len(seen),'cash_payment_verified':False,'commercial_acceptance':False,'live_forecast_enabled':False,'amount_sign_scope':'Source amount signs include incomplete volume pairs; no interpretation as actual cash or penalties','delivery_ratio_scope':'Matched positive-procurement rows with nonnegative reported settled volume only; signed source values retained separately, not physical certification','model_scope':'retrospective only; 2025-04-01 through 2026-10-06 Live/Energy/Downwards; missing classifications excluded'}

if __name__=='__main__':
    p=argparse.ArgumentParser(); sub=p.add_subparsers(dest='mode',required=True)
    a=sub.add_parser('neso');a.add_argument('csv');a.add_argument('--timezone',help='Only if publisher confirms naive timestamp zone')
    b=sub.add_parser('ukpn');b.add_argument('dispatch');b.add_argument('settlement')
    args=p.parse_args()
    result=audit(read(args.csv),args.timezone) if args.mode=='neso' else reconcile(read(args.dispatch),read(args.settlement))
    print(json.dumps(result,default=str,indent=2))
