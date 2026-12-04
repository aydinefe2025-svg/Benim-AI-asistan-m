"""Research-only, offline diagnostic admission; never actuates hardware.
Uncertainty envelope is conditional on supplied verified bounds, not a prediction interval.
"""
import math, json, pathlib, hashlib
MODEL_SHA='3c5b1af0855d7d555611c3e4f011cbd74fe81cd0c677666152be0e8a7763f9ce'
MODEL_PATH=pathlib.Path(__file__).parent.parent/'gka_xjtu_batch6_frozen_5min.json'
M5=([0.11291355599214145,0.036559921414538316],[0.03983734602650468,0.010325110292285127],[0.09558782400771206,-0.412854926168426],1.5346322566470205)
def model():
    raw=MODEL_PATH.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=MODEL_SHA:raise ValueError('model hash')
    return json.loads(raw)
def weights(m):
    u=m['coef'][0]/m['scale'][0]; w=m['coef'][1]/m['scale'][1]
    p,q=[a/b for a,b in zip(M5[2],M5[1])]
    return (u+w*p,w*(-p+q),-w*q)
def estimate(a,m):
    d=[a[0]-a[1],a[1]-a[2]]
    scalar=M5[3]+math.fsum((x-u)/s*w for x,u,s,w in zip(d,*M5[:3]))
    return m['intercept']+math.fsum((x-u)/s*w for x,u,s,w in zip([a[0],scalar],m['mean'],m['scale'],m['coef']))
def budget(md,m):
    w=weights(m)
    return (math.fsum(map(abs,w))*md['independent_voltage_bound_v']+abs(math.fsum(w))*md['common_voltage_bound_v']+md['reference_bound_ah']+md['other_bound_ah'])
def finite_number(x):
    if type(x) not in (int,float):return False
    try:return math.isfinite(x)
    except OverflowError:return False

def gate(metadata,anchors):
    def reject(reason):return {'status':'REJECT','reason':reason,'physical_safety_certified':False}
    if type(metadata) is not dict or type(anchors) not in (list,tuple):return reject('malformed diagnostic input')
    if metadata.get('chemistry')!='NMC523' or metadata.get('cell_family')!='LISHEN_18650_2Ah':return reject('unqualified cell identity')
    if not finite_number(metadata.get('current_a')) or not finite_number(metadata.get('cutoff_v')) or metadata.get('current_a')!=1.0 or metadata.get('cutoff_v')!=3.2:return reject('unqualified nominal protocol')
    if metadata.get('calibration_verified') is not True:return reject('calibration not verified')
    keys=('independent_voltage_bound_v','common_voltage_bound_v','reference_bound_ah','other_bound_ah')
    for k in keys:
        x=metadata.get(k)
        if not finite_number(x) or x<0:return reject('missing or invalid uncertainty bound')
    if len(anchors)!=3 or not all(finite_number(x) and 3.2<=x<=4.3 for x in anchors) or not 3.9<=anchors[0]<=4.3:return reject('voltage anchor outside reference domain')
    try:m=model();b=budget(metadata,m)
    except (OSError,ValueError,TypeError,KeyError,OverflowError):return reject('model or uncertainty unavailable')
    # Proposed engineering allocation, not a calibrated chain or certification.
    if not math.isfinite(b) or b>0.025:return reject('measurement allocation exceeds 25 mAh')
    q=estimate(anchors,m)
    # Provisional 110% nominal-capacity screening bound, not a manufacturer
    # specification or a calibrated prediction interval.
    if not math.isfinite(q) or q-b<=0 or q+b>2.2:return reject('estimate outside provisional research domain')
    return {'status':'RESEARCH_ESTIMATE_ALLOWED','estimated_ah':q,'lower_ah':q-b,'upper_ah':q+b,'measurement_budget_ah':b,'physical_safety_certified':False}
