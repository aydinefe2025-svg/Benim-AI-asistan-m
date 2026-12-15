"""EU-Flex published-source acceptance gate. No bank or physical-delivery claim."""
import base64, csv, gzip, hashlib, io, json, sys
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

FIELDS = ('Event ID','Event Type','Event Tag','Delivery Date','From_Local','To_Local','From_UTC','To_UTC','Service Requirement Type','Service Requirement MW','DFS Procured MW','DFS Provider Bids Accepted Total Cost GBP','Settled Volume MW','Settled Cost GBP')
NUMERIC = {0,9,10,11,12,13}

def require(condition, message):
    if not condition: raise ValueError(message)

def canonical(row):
    require(set(row)-{'_id'}==set(FIELDS),'source schema')
    values=[]
    for i,k in enumerate(FIELDS):
        x=row[k]
        if x is None or x=='':
            require(i in (12,13),'unexpected null'); x=None
        elif i==3:
            x=(datetime.strptime(x,'%d/%m/%Y').date() if '/' in x else date.fromisoformat(x)).isoformat()
        elif i in NUMERIC:
            x=Decimal(str(x)); require(x.is_finite(),'nonfinite number')
        else: require(isinstance(x,str),'invalid text')
        values.append(x)
    require((values[12] is None)==(values[13] is None),'half settlement')
    require(values[0]>0 and values[0]==values[0].to_integral_value(),'event id')
    require(all(values[i] is None or values[i]*100==(values[i]*100).to_integral_value() for i in (11,13)),'subpenny value')
    return tuple(values)

def index(rows):
    result={}
    for row in rows:
        item=canonical(row); key=item[:9]
        require(key not in result,'duplicate business key'); result[key]=item
    require(bool(result),'empty source')
    return result

def load_bundle(path):
    package=json.loads(Path(path).read_text()); sources=package['sources']; require(set(sources)=={'csv','json'},'missing source')
    raw={}
    for k,v in sources.items():
        require(0<v['bytes']<=8_000_000,'size bound')
        with gzip.GzipFile(fileobj=io.BytesIO(base64.b64decode(v['base64'],validate=True))) as f: b=f.read(v['bytes']+1)
        require(len(b)==v['bytes'] and hashlib.sha256(b).hexdigest()==v['sha256'],'source integrity')
        raw[k]=b
    j=json.loads(raw['json'],parse_float=Decimal); records=j['result']['records']
    require(j['success'] is True and len(records)==j['result']['total'],'API incomplete')
    require(len({r['_id'] for r in records})==len(records),'duplicate API row')
    reader=csv.DictReader(io.StringIO(raw['csv'].decode('utf-8-sig'),newline=''))
    require(tuple(reader.fieldnames)==FIELDS,'CSV schema')
    a,b=index(records),index(reader); require(a==b,'CSV/API mismatch')
    return a

def totals(rows):
    items=list(rows.values())
    return {'rows':len(items),'published_rows':sum(r[13] is not None for r in items),'pending_rows':sum(r[13] is None for r in items),'accepted_bid_pence':sum(int(r[11]*100) for r in items),'reported_settlement_pence':sum(int(r[13]*100) for r in items if r[13] is not None),'pending_bid_pence':sum(int(r[11]*100) for r in items if r[13] is None)}

def gate(previous,current):
    removed=sorted(previous.keys()-current.keys()); added=sorted(current.keys()-previous.keys()); changed=sorted(k for k in previous.keys() & current.keys() if previous[k]!=current[k]); blocked=bool(removed or changed)
    active=previous if blocked else current
    return {'decision':'QUARANTINE' if blocked else 'ACCEPT_PUBLISHED_DATA','active_snapshot':'previous' if blocked else 'current','removed':len(removed),'added':len(added),'changed':len(changed),'removed_keys':removed,'changed_keys':changed,'active_totals':totals(active),'candidate_totals':totals(current),'cash_payment_verified':False,'commercial_acceptance':False,'live_forecast_enabled':False,'attribution':'Supported by National Energy SO Open Data'}

def main():
    if len(sys.argv)!=3: raise SystemExit('usage: snapshot_gate.py PREVIOUS.json CURRENT.json')
    result=gate(load_bundle(sys.argv[1]),load_bundle(sys.argv[2])); print(json.dumps(result,default=str,indent=2)); return 2 if result['decision']=='QUARANTINE' else 0
if __name__=='__main__': raise SystemExit(main())
