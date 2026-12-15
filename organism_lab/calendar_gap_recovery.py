"""Rebuild only missing bounded synthetic daily reports after a skipped schedule.

The original V1/V2 calendar APIs remain authoritative.  This module never
silently migrates a V1 checkpoint to V2, never replaces an existing report,
and does not schedule/launch any background jobs.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

from .calendar_cycle import EPOCH, _day_and_tick, run_day
from .versioned_calendar import V2, inspect_checkpoint

DEFAULT_LOOKBACK_DAYS = 14
MAX_LOOKBACK_DAYS = 31


def recover_days(root: str | Path, *, day: str, lookback_days: int = DEFAULT_LOOKBACK_DAYS) -> dict:
    """Verify a bounded lookback and reconstruct only absent post-anchor reports.

    Earlier-than-anchor V1 reports are deliberately left alone after an
    explicit V2 migration.  A later scheduled invocation can repair a skipped
    UTC date; an invocation that never occurs cannot be self-healed by this API.
    """
    if type(lookback_days) is not int or not 0 <= lookback_days <= MAX_LOOKBACK_DAYS:
        raise ValueError("Lookback must be an integer within the bounded window")
    target_date, target_tick = _day_and_tick(day)
    if target_date > datetime.now(timezone.utc).date():
        raise ValueError("Refusing a future UTC day")

    root = Path(root)
    checkpoint_path = root / "genome-state.json"
    if checkpoint_path.is_symlink():
        raise ValueError("Unsafe checkpoint symlink")
    anchor_tick = -1
    reserve_history = False
    if checkpoint_path.exists():
        previous = inspect_checkpoint(checkpoint_path)  # full replay/receipt validation
        if previous["ticks"] > target_tick:
            raise ValueError("Checkpoint is newer than requested recovery day")
        if previous["schema"] in (V2, "genome-replay-checkpoint-v3-reserve"):
            anchor_tick = previous["anchor"]["ticks"]
            reserve_history = previous["schema"] != V2
            if reserve_history:
                from .reserve_v3 import validate_target, plan_for_pin
                plan = plan_for_pin(previous["plan_sha256"])
                validate_target(previous["anchor"], target_tick, plan)

    start = max(EPOCH, target_date - timedelta(days=lookback_days))
    # V3: verify all existing post-anchor reports before publishing any missing
    # day. This avoids advancing a checkpoint before discovering a known bad
    # later report. Individual writes still revalidate under the calendar lock.
    if reserve_history:
        from .reserve_v3 import report as reserve_report, _read_report
        for offset in range((target_date - start).days + 1):
            candidate_day = (start + timedelta(days=offset)).isoformat()
            _, candidate_tick = _day_and_tick(candidate_day)
            if candidate_tick <= anchor_tick:
                continue
            candidate = root / "daily" / (candidate_day + ".json")
            if candidate.is_symlink():
                raise ValueError("Unsafe daily report symlink")
            if candidate.exists():
                _read_report(candidate, reserve_report(previous["anchor"], candidate_day, plan))
    created = []
    skipped_v1 = []
    for days_from_start in range((target_date - start).days + 1):
        current_date = start + timedelta(days=days_from_start)
        key = current_date.isoformat()
        _, tick = _day_and_tick(key)
        if tick <= anchor_tick:
            skipped_v1.append(key)
            continue
        report_path = root / "daily" / (key + ".json")
        if report_path.is_symlink():
            raise ValueError("Unsafe daily report symlink")
        was_present = report_path.exists()
        report = run_day(root, day=key)
        if report.get("day") != key or report["division_disabled_control"]["births"] != 0:
            raise ValueError("Deterministic report or division-disabled control failed")
        if not report_path.is_file() or json.loads(report_path.read_bytes()) != report:
            raise ValueError("Daily report readback does not match expected replay")
        if not was_present:
            created.append(key)

    latest = inspect_checkpoint(checkpoint_path)
    if latest["ticks"] != target_tick:
        raise ValueError("Latest checkpoint does not match UTC target day")
    today = root / "daily" / (day + ".json")
    if today.is_symlink() or not today.is_file():
        raise ValueError("Requested UTC daily report missing")
    return {
        "schema": "cano-calendar-gap-recovery-v1",
        "status": "verified",
        "target_day": day,
        "target_tick": target_tick,
        "checkpoint_schema": latest["schema"],
        "created_days": created,
        "recovered_prior_days": [key for key in created if key != day],
        ("pre_reserve_history_skipped" if reserve_history else "v1_history_skipped"): skipped_v1,
        "lookback_days": lookback_days,
        "checkpoint_sha256": latest["sha256"],
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-dir", type=Path, required=True)
    parser.add_argument("--day", required=True)
    parser.add_argument("--lookback-days", type=int, default=DEFAULT_LOOKBACK_DAYS)
    args = parser.parse_args(argv)
    result = recover_days(args.state_dir, day=args.day, lookback_days=args.lookback_days)
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
