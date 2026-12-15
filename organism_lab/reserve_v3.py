"""Opt-in, finite offline reserve calendar; historical V1/V2 bytes are immutable.
The fixed 120-tick supply scenario is hypothetical. No network or job creation.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
from .audit_store import _exclusive_lock
from .calendar_cycle import _day_and_tick, _report_for_day
from .genome_checkpoint import _snapshot, _serialize, MAX_TICKS
from .versioned_calendar import (V2, _construct, _replayed, _maintenance_step,
    _hash, _signed, _report_v2, _save_checkpoint, _atomic_create_report,
    inspect_checkpoint, INTERPRETATION)

V3 = 'genome-replay-checkpoint-v3-reserve'
DAILY_V3 = 'cano-calendar-digital-cycle-v3-reserve'
PLAN = {'offered':[18]*20+[0]*10+[12]*90,'capacity':120,'ticks_per_day':8}
GROWTH_PLAN = {'offered':([24]*34+[0]*6)*3,'capacity':120,'ticks_per_day':8,
               'population_cap':18,'reserve_target':108}


def plan_for_pin(pin):
    for plan in (PLAN,GROWTH_PLAN):
        if pin==_hash(plan): return plan
    raise ValueError('Explicit known plan pin required')


def _validated_anchor(anchor):
    if not isinstance(anchor,dict) or anchor.get('schema') != V2:
        raise ValueError('Verified V2 anchor required')
    try:
        expected = _construct(anchor['anchor'],anchor['ticks'])
    except (KeyError,TypeError) as e:
        raise ValueError('Invalid V2 anchor') from e
    if _serialize(expected) != _serialize(anchor) or anchor['ticks'] % 8:
        raise ValueError('V2 anchor replay or calendar alignment mismatch')
    return anchor


def _ledger(world):
    return dict(reserve=0,offered=0,used=0,discarded=0,births_delta=0,deaths_delta=0,
                original_ids=sorted(a.identifier for a in world.organisms),
                initial_births=world.births,initial_deaths=world.deaths,
                min_population=len(world.organisms))


def _step(world,ledger,offered,plan=PLAN):
    # Same archived reserve policy, but uses the actual repository's V2 VM.
    before=ledger['reserve']; n=len(world.organisms); e=sum(a.energy for a in world.organisms)
    b=world.births; d=world.deaths
    pool=before+offered
    if plan==GROWTH_PLAN:
        if pool<n: raise ValueError('Insufficient maintenance budget')
        delivery=n
        if offered>=plan['population_cap'] and n<plan['population_cap'] and pool-n>=plan['reserve_target']:
            delivery=min(2*n,pool-plan['reserve_target'])
        old_capacity,old_division=world.capacity,world.allow_replication
        world.capacity=min(old_capacity,plan['population_cap'])
        world.allow_replication=old_division and delivery>n
        world.resources_per_tick=delivery
        try: _maintenance_step(world)
        finally: world.capacity=old_capacity;world.allow_replication=old_division
        if world.deaths!=d: raise RuntimeError('Growth survival contract violated')
    else:
        delivery=min(12,pool)
        world.resources_per_tick=delivery; _maintenance_step(world)
    reserve=min(plan['capacity'],pool-delivery)
    spill=pool-delivery-reserve
    consumed=min(delivery,2*n); discarded=spill+delivery-consumed; births=world.births-b; deaths=world.deaths-d
    if sum(a.energy for a in world.organisms)+reserve!=e+before+offered-discarded-n-births or len(world.organisms)!=n+births-deaths:
        raise RuntimeError('Conservation failure')
    ledger.update(reserve=reserve,offered=ledger['offered']+offered,used=ledger['used']+consumed,
        discarded=ledger['discarded']+discarded,births_delta=world.births-ledger['initial_births'],
        deaths_delta=world.deaths-ledger['initial_deaths'],min_population=min(ledger['min_population'],len(world.organisms)))
    if not 0<=reserve<=plan['capacity'] or ledger['offered']!=ledger['used']+ledger['discarded']+reserve:
        raise RuntimeError('Reserve accounting failure')


def validate_target(anchor,tick,plan=PLAN):
    _validated_anchor(anchor)
    if type(tick) is not int or not anchor['ticks']<=tick<=min(MAX_TICKS,anchor['ticks']+len(plan['offered'])) or tick%8:
        raise ValueError('Outside finite reserve calendar; explicit new experiment needed')

def _run(anchor,tick,*,division_disabled=False,plan=PLAN):
    validate_target(anchor,tick,plan)
    world=_replayed(anchor['anchor'],anchor['ticks'],division_disabled=division_disabled)
    ledger=_ledger(world)
    for offered in plan['offered'][:tick-anchor['ticks']]:
        _step(world,ledger,offered,plan)
    return world,ledger


def construct(anchor,tick,plan=PLAN):
    world,ledger=_run(anchor,tick,plan=plan)
    return _signed(dict(schema=V3,policy='bounded-reserve-growth-v1' if plan==GROWTH_PLAN else 'bounded-reserve-v1',anchor=anchor,
        plan_sha256=_hash(plan),ticks=tick,state=_snapshot(world),ledger=ledger))


def inspect_document(doc):
    if not isinstance(doc,dict) or set(doc)!={'schema','policy','anchor','plan_sha256','ticks','state','ledger','sha256'}:
        raise ValueError('Invalid reserve checkpoint schema')
    if _serialize(construct(doc['anchor'],doc['ticks'],plan_for_pin(doc['plan_sha256'])))!=_serialize(doc):
        raise ValueError('Reserve checkpoint deterministic replay mismatch')
    return doc


def _historical_report(anchor,day):
    _,tick=_day_and_tick(day)
    v1=anchor['anchor']
    return (_report_for_day(day,tick,v1['parameters']) if tick<=v1['ticks'] else _report_v2(v1,day=day))


def report(anchor,day,plan=PLAN):
    _,tick=_day_and_tick(day)
    if tick<=anchor['ticks']:
        return _historical_report(anchor,day)
    d=construct(anchor,tick,plan)
    control,_=_run(anchor,tick,division_disabled=True,plan=plan)
    return _signed(dict(schema=DAILY_V3,day=day,tick=tick,policy=d['policy'],
        parameters=anchor['anchor']['parameters'],anchor_sha256=anchor['sha256'],
        transition_tick=anchor['ticks'],plan_sha256=d['plan_sha256'],observed=d['state']['metrics'],
        division_disabled_control=control.metrics(),state_sha256=_hash(d['state']),
        ledger_sha256=_hash(d['ledger']),interpretation=INTERPRETATION+' Hypothetical finite reserve supply scenario.'))


def _read_report(path,expected):
    if path.is_symlink() or not path.is_file():
        raise ValueError('Missing or unsafe daily report')
    if _serialize(json.loads(path.read_bytes()))!=_serialize(expected):
        raise ValueError('Daily report replay mismatch')
    return expected


def migrate_reserve(root,*,expected_v2_sha,expected_plan_sha):
    root=Path(root); path=root/'genome-state.json'
    plan=plan_for_pin(expected_plan_sha)
    with _exclusive_lock(root/'calendar-cycle'):
        with _exclusive_lock(path):
            if path.is_symlink(): raise ValueError('Unsafe checkpoint symlink')
            current=inspect_checkpoint(path)
            anchor=current['anchor'] if current['schema']==V3 else current
            _validated_anchor(anchor)
            if expected_v2_sha!=anchor['sha256']: raise ValueError('Explicit V2 pin mismatch')
            from datetime import timedelta
            from .calendar_cycle import EPOCH
            day=(EPOCH+timedelta(days=anchor['ticks']//8-1)).isoformat()
            _read_report(root/'daily'/f'{day}.json',_historical_report(anchor,day))
            if current['schema']==V3:
                if current['plan_sha256']!=expected_plan_sha: raise ValueError('Cannot switch existing reserve plan')
                return current
            return _save_checkpoint(path,construct(anchor,anchor['ticks'],plan))


def run_day_locked(root,*,day):
    root=Path(root); path=root/'genome-state.json'; target=root/'daily'/f'{day}.json'
    _,tick=_day_and_tick(day)
    if path.is_symlink(): raise ValueError('Unsafe checkpoint symlink')
    current=inspect_checkpoint(path); anchor=current['anchor']
    plan=plan_for_pin(current['plan_sha256'])
    expected=report(anchor,day,plan)
    if tick<=anchor['ticks']:
        return _read_report(target,expected)  # never reconstruct old history
    if target.is_symlink(): raise ValueError('Unsafe daily report symlink')
    if target.exists(): _read_report(target,expected)
    if tick>current['ticks']:
        with _exclusive_lock(path):
            current=inspect_checkpoint(path)
            if current['anchor']['sha256']!=anchor['sha256'] or current['plan_sha256']!=_hash(plan): raise ValueError('Anchor or plan changed')
            if tick>current['ticks']: current=_save_checkpoint(path,construct(anchor,tick,plan))
    if not target.exists(): _atomic_create_report(target,expected)
    _read_report(target,expected)
    if current['ticks']==tick: inspect_day_reserve(root,day=day)
    return expected


def inspect_day_reserve(root,*,day):
    root=Path(root); path=root/'genome-state.json'
    if path.is_symlink(): raise ValueError('Unsafe checkpoint symlink')
    current=inspect_checkpoint(path); _,tick=_day_and_tick(day)
    if current['schema']!=V3 or current['ticks']!=tick: raise ValueError('Stale or future reserve checkpoint')
    expected=report(current['anchor'],day,plan_for_pin(current['plan_sha256']))
    _read_report(root/'daily'/f'{day}.json',expected)
    if expected['state_sha256']!=_hash(current['state']) or expected['division_disabled_control']['births']!=0:
        raise ValueError('State or negative control mismatch')
    return dict(status='verified',day=day,tick=tick,population=current['state']['metrics']['population'],
        births=current['state']['metrics']['births'],control_births=0,
        state_sha256=current['sha256'],daily_sha256=expected['sha256'])


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--state-dir',required=True,type=Path)
    p.add_argument('--expected-v2-sha',required=True);p.add_argument('--expected-plan-sha',required=True)
    a=p.parse_args();print(_serialize(migrate_reserve(a.state_dir,expected_v2_sha=a.expected_v2_sha,expected_plan_sha=a.expected_plan_sha)).decode(),end='')
if __name__=='__main__':main()
