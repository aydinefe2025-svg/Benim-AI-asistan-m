"""Offline, fail-closed review gate for the frozen SGSC aggregate CI receipt.
Not a payment service or verifier of independently supplied settlement documents.
"""
import argparse, hashlib, json
from pathlib import Path

SOURCE_SHA='51a29ae353c0ac7bc88edc6dd610b49d6c4caa5603ff68cf81e753ba7048c45e'
RECEIPT_SHA='080437ebd5f008b53d91213db9e2b494e4e4497e5895dcb29c5bebf33dcb6583'
EXPECTED={1000240:138,1000241:155,1000242:612,1000244:866,1000245:901,1000246:976,1000248:1010,1000250:928,1000251:929,1000266:824}
KEYS={'target','complete','exact_end','within_0_001_end','within_0_001_start','within_0_001_end_general_plus_controlled','missing','incomplete'}
RECEIPT_KEYS={'goal_key','source','attribution','archive_bytes','archive_md5','archive_sha256','meter_rows_scanned','pr','head_sha','merge_test_sha','run','job','conclusion','other_ci','totals','by_event','outside_tolerance_complete','not_accepted_total','limitations'}

def require(condition, reason):
    if not condition: raise ValueError(reason)

def assess(receipt):
    require(isinstance(receipt,dict) and set(receipt)==RECEIPT_KEYS,'unexpected receipt schema')
    require(receipt['archive_sha256']==SOURCE_SHA and receipt['archive_md5']=='6ab7591d6183cb91f5abe6c9122d8a9c' and receipt['archive_bytes']==1710859210,'source mismatch')
    require(receipt['run']==49163043348 and receipt['job']==151236194414 and receipt['head_sha']=='bba093550f2996e58042e7b64b038e6ca223b68e' and receipt['conclusion']=='success','unaccepted CI identity')
    require(receipt['meter_rows_scanned']==344518791,'row count mismatch')
    rows=receipt['by_event']; require(isinstance(rows,list) and len(rows)==len(EXPECTED),'event coverage')
    events=[]; seen=set(); sums=dict.fromkeys(KEYS,0)
    for row in rows:
        require(isinstance(row,dict) and set(row)==KEYS|{'event'},'event schema')
        e=row['event']; require(type(e) is int and e in EXPECTED and e not in seen,'invalid or duplicate event')
        seen.add(e)
        require(all(type(row[k]) is int and row[k]>=0 for k in KEYS),'invalid count')
        require(row['target']==EXPECTED[e] and row['complete']+row['missing']+row['incomplete']==row['target'],'invalid coverage partition')
        require(row['exact_end']<=row['within_0_001_end']<=row['complete'],'invalid meter match counts')
        require(row['within_0_001_start']<=row['complete'] and row['within_0_001_end_general_plus_controlled']<=row['complete'],'invalid alternative match counts')
        for k in KEYS:sums[k]+=row[k]
        unresolved=row['target']-row['within_0_001_end']
        events.append({'event':e,'meter_matches':row['within_0_001_end'],'unresolved':unresolved,'meter_review':'HOLD' if unresolved else 'MATCHED_AGGREGATE_ONLY'})
    require(seen==set(EXPECTED),'incomplete events')
    require(isinstance(receipt['totals'],dict) and set(receipt['totals'])==KEYS and all(type(v) is int for v in receipt['totals'].values()) and receipt['totals']==sums,'totals do not reconcile')
    outside=sums['complete']-sums['within_0_001_end']; unresolved=sums['target']-sums['within_0_001_end']
    require(receipt['outside_tolerance_complete']==outside and receipt['not_accepted_total']==unresolved,'unresolved count mismatch')
    return {'decision':'HOLD','scope':'frozen aggregate evidence only; no individual certification or payment execution','meter':{'target':sums['target'],'matches':sums['within_0_001_end'],'complete_outside_tolerance':outside,'missing':sums['missing'],'incomplete':sums['incomplete'],'unresolved':unresolved},'events_held':sum(e['unresolved']>0 for e in events),'events':events,'physical_savings_certified':False,'contract_entitlement_certified':False,'payment_certified':False,'blocking_evidence':['validated counterfactual baseline','original contract/tariff and row-level entitlement','independent settlement/payment record','unresolved meter pairs']}

def main():
    p=argparse.ArgumentParser();p.add_argument('receipt',type=Path);a=p.parse_args()
    b=a.receipt.read_bytes();require(hashlib.sha256(b).hexdigest()==RECEIPT_SHA,'frozen receipt bytes mismatch')
    print(json.dumps(assess(json.loads(b)),indent=2))
if __name__=='__main__':main()
