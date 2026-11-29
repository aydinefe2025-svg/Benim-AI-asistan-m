"""Retrospective comparison on the previously viewed holdout; NOT fresh blind validation."""
import hashlib,json,pathlib,urllib.request
import numpy as np
from scipy.io import loadmat
import common_loss as old
import common_loss_calibrated as new
from field_gate import ROOT
from evaluate_common_loss import PINS

def main():
    d={}
    for name,h in PINS.items():
        p=pathlib.Path(name)
        if not p.exists():
            with urllib.request.urlopen(ROOT+name,timeout=90) as r:p.write_bytes(r.read())
        raw=p.read_bytes()
        assert hashlib.sha256(raw).hexdigest()==h
        d.update({k:np.asarray(v).ravel().astype(float) for k,v in loadmat(p).items() if not k.startswith("__")})
    g,v,w,i,j,y=[d[k] for k in ("irr","vdc1","vdc2","idc1","idc2","f_nv")]
    assert len(g)==1373798 and all(len(a)==len(g) for a in (v,w,i,j,y))
    good=np.logical_and.reduce([np.isfinite(a)&(a>=0) for a in (v,w,i,j)])
    with np.errstate(over='ignore',invalid='ignore'):
        p=np.where(good,v*i,np.nan);q=np.where(good,w*j,np.nan)
    ix=np.arange(len(y));train=(ix<len(y)//2)&(y==0);test=(ix>=len(y)//2)&(y==0)
    b0=old.fit(g[train],p[train],q[train]);b1=new.fit(g[train],p[train],q[train])
    assert b0 and b1
    g,p,q=g[test],p[test],q[test]
    eligible=new.valid(g,p,q)
    valid=np.isfinite(g)&np.isfinite(p)&np.isfinite(q)&(g>=0)&(p>=0)&(q>=0)
    invalid=~valid; low=valid&(g<200); high=valid&(g>1400)
    z0=old.predict(b0,g,p,q);z1=new.predict(b1,g,p,q)
    s0=z0!='UNAVAILABLE';s1=z1!='UNAVAILABLE';both=s0&s1
    assert both.any() and np.all(~s1|eligible)
    uncovered=eligible&~s1
    assert int(invalid.sum()+low.sum()+high.sum()+uncovered.sum()+s1.sum())==len(g)
    rows=[]
    fusion_rows=[]
    for f in (1.,.9,.8,.6,.4,0.):
        a=old.predict(b0,g,p*f,q*f);b=new.predict(b1,g,p*f,q*f)
        assert np.array_equal(a!='UNAVAILABLE',s0) and np.array_equal(b!='UNAVAILABLE',s1)
        rows.append(dict(multiplier=f,old_rate_common=float(np.mean(a[both]=='COMMON_LOW')),new_rate_common=float(np.mean(b[both]=='COMMON_LOW')),new_rate_supported=float(np.mean(b[s1]=='COMMON_LOW')),new_alarms=int(np.sum(b=='COMMON_LOW'))))
        # Preserve both previously implemented alarm channels. Missing calibration remains unavailable unless the other channel has reference support.
        alarm=(a=='COMMON_LOW')|(b=='COMMON_LOW'); support=s0|s1
        fusion_rows.append(dict(multiplier=f,rate=float(np.mean(alarm[support])),alarms=int(alarm.sum()),supported=int(support.sum()),rate_common=float(np.mean(alarm[both]))))
    rates={r['multiplier']:r['new_rate_supported'] for r in rows}
    coverage=float(s1.sum()/eligible.sum())
    criteria={'normal_false_alarm_le_1_5pct':rates[1.]<=.015,'synthetic_20pct_loss_ge_90pct':rates[.8]>=.90,'synthetic_40pct_loss_ge_95pct':rates[.6]>=.95,'synthetic_total_loss_100pct':rates[0.]==1.,'daylight_coverage_ge_95pct':coverage>=.95}
    fr={r['multiplier']:r['rate'] for r in fusion_rows}
    fc=float((s0|s1).sum()/eligible.sum())
    fusion_criteria={'normal_false_alarm_le_1_5pct':fr[1.]<=.015,'synthetic_20pct_loss_ge_90pct':fr[.8]>=.90,'synthetic_40pct_loss_ge_95pct':fr[.6]>=.95,'synthetic_total_loss_100pct':fr[0.]==1.,'daylight_coverage_ge_95pct':fc>=.95}
    report={'fusion_daylight_coverage':fc,'fusion_rates':fusion_rows,'fusion_targets':fusion_criteria,'all_fusion_targets_pass':all(fusion_criteria.values()),'source_sha256':PINS,'heldout_normal_rows':len(g),'eligible_daylight':int(eligible.sum()),'invalid':int(invalid.sum()),'low_irradiance':int(low.sum()),'high_irradiance':int(high.sum()),'daylight_missing_calibration':int(uncovered.sum()),'old_supported':int(s0.sum()),'new_supported':int(s1.sum()),'common_support':int(both.sum()),'daylight_coverage':coverage,'bins':b1,'rates':rows,'exploratory_targets':criteria,'all_exploratory_targets_pass':all(criteria.values()),'deployment_authorized':False,'limits':'Previously inspected index holdout reused; no fresh blind or device-held-out evidence. Calibration on first half of original normal rows only, split within each irradiance bin. Loss injections synthetic. No physical actuator interface. Below 200 W/m2 intentionally unavailable. Targets are analyst-chosen engineering gates, not certification.'}
    pathlib.Path('EPS_CALIBRATED_LOSS.json').write_text(json.dumps(report,indent=2,allow_nan=False))
    print(json.dumps(report,indent=2))
if __name__=='__main__':main()
