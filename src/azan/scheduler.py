"""Daily scheduler: fetch today's times and create five one-time EventBridge schedules.

Runs at 00:05 America/Halifax (see template.yaml). Also usable from the command line:

    python -m azan.scheduler --dry-run            # print today's schedules, create nothing
    python -m azan.scheduler --dry-run --date 2027-03-14
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from . import aladhan
from .config import PrayerSettings, env

log = logging.getLogger()
log.setLevel(logging.INFO)

# A schedule must be in the future; leave a margin so we never create one that is
# already due by the time EventBridge receives the request.
MIN_LEAD = timedelta(seconds=60)


@dataclass(frozen=True)
class PlannedSchedule:
    prayer: str
    name: str
    local_time: datetime          # timezone-aware, in the configured zone
    expression: str               # at(yyyy-mm-ddThh:mm:ss), wall-clock time
    timezone: str
    skip_reason: str | None = None

    @property
    def utc_time(self) -> datetime:
        return self.local_time.astimezone(ZoneInfo("UTC"))

    def as_dict(self) -> dict:
        return {
            "prayer": self.prayer,
            "name": self.name,
            "local": self.local_time.isoformat(),
            "utc": self.utc_time.isoformat(),
            "expression": self.expression,
            "timezone": self.timezone,
            "skipped": self.skip_reason,
        }


def schedule_name(day: date, prayer: str) -> str:
    return f"azan-{day:%Y%m%d}-{prayer.lower()}"


def plan_schedules(day: date, times: dict[str, datetime], now: datetime, tz_name: str) -> list[PlannedSchedule]:
    planned = []
    for prayer, at in times.items():
        skip = "already passed" if at <= now + MIN_LEAD else None
        planned.append(
            PlannedSchedule(
                prayer=prayer,
                name=schedule_name(day, prayer),
                local_time=at,
                # EventBridge Scheduler interprets at() in ScheduleExpressionTimezone,
                # so we pass local wall-clock time and let it handle AST/ADT.
                expression=f"at({at:%Y-%m-%dT%H:%M:%S})",
                timezone=tz_name,
                skip_reason=skip,
            )
        )
    return planned


def _schedule_kwargs(p: PlannedSchedule, target_arn: str, role_arn: str, group: str) -> dict:
    return {
        "Name": p.name,
        "GroupName": group,
        "Description": f"Halifax Azan: {p.prayer} at {p.local_time:%H:%M} {p.timezone} on {p.local_time:%Y-%m-%d}",
        "ScheduleExpression": p.expression,
        "ScheduleExpressionTimezone": p.timezone,
        "FlexibleTimeWindow": {"Mode": "OFF"},
        "ActionAfterCompletion": "DELETE",
        "State": "ENABLED",
        "Target": {
            "Arn": target_arn,
            "RoleArn": role_arn,
            "Input": json.dumps({"prayer": p.prayer, "scheduled_for": p.local_time.isoformat()}),
            "RetryPolicy": {"MaximumRetryAttempts": 2, "MaximumEventAgeInSeconds": 300},
        },
    }


def create_schedules(client, planned: list[PlannedSchedule], target_arn: str, role_arn: str, group: str) -> dict:
    """Create (or, if a same-named schedule exists, update) each planned schedule."""
    created, updated, skipped = [], [], []
    for p in planned:
        if p.skip_reason:
            skipped.append(p.name)
            continue
        kwargs = _schedule_kwargs(p, target_arn, role_arn, group)
        try:
            client.create_schedule(**kwargs)
            created.append(p.name)
        except client.exceptions.ConflictException:
            # Re-run on the same day (manual invoke, retry): make it idempotent.
            client.update_schedule(**kwargs)
            updated.append(p.name)
    return {"created": created, "updated": updated, "skipped": skipped}


def today_in(tz_name: str, now: datetime | None = None) -> tuple[date, datetime]:
    now = now or datetime.now(ZoneInfo(tz_name))
    now = now.astimezone(ZoneInfo(tz_name))
    return now.date(), now


def run(event: dict | None = None, now: datetime | None = None, client=None, opener=None) -> dict:
    event = event or {}
    settings = PrayerSettings.from_env()
    day, now = today_in(settings.timezone, now)
    if event.get("date"):
        day = date.fromisoformat(event["date"])

    kwargs = {"opener": opener} if opener else {}
    times = aladhan.get_prayer_times(day, settings, **kwargs)
    planned = plan_schedules(day, times, now, settings.timezone)
    result = {"date": day.isoformat(), "settings": settings.__dict__, "schedules": [p.as_dict() for p in planned]}

    dry_run = bool(event.get("dry_run")) or os.environ.get("DRY_RUN", "").lower() in ("1", "true", "yes")
    if dry_run:
        result["dry_run"] = True
        log.info("Dry run, nothing created: %s", json.dumps(result))
        return result

    if client is None:
        import boto3

        client = boto3.client("scheduler")
    result.update(
        create_schedules(
            client,
            planned,
            target_arn=env("TRIGGER_FUNCTION_ARN"),
            role_arn=env("SCHEDULER_ROLE_ARN"),
            group=env("SCHEDULE_GROUP", "halifax-azan"),
        )
    )
    log.info("Scheduler result: %s", json.dumps(result))
    return result


def handler(event, context):  # Lambda entry point
    return run(event if isinstance(event, dict) else {})


def format_table(result: dict) -> str:
    lines = [f"Prayer times for {result['date']} ({result['settings']['city']}, method {result['settings']['method']}, "
             f"school {result['settings']['school']})", ""]
    lines.append(f"{'Prayer':<8} {'Local':<16} {'UTC':<17} {'Schedule name':<23} Expression")
    for s in result["schedules"]:
        local = datetime.fromisoformat(s["local"])
        utc = datetime.fromisoformat(s["utc"])
        status = f"  [skip: {s['skipped']}]" if s["skipped"] else ""
        local_txt = f"{local:%H:%M} UTC{local:%z}"[:-2]
        lines.append(f"{s['prayer']:<8} {local_txt:<16} {utc:%Y-%m-%d %H:%M} {s['name']:<23} {s['expression']}{status}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Plan (or create) today's azan schedules.")
    parser.add_argument("--dry-run", action="store_true", help="print the five schedules without creating them")
    parser.add_argument("--date", help="YYYY-MM-DD (default: today in the configured timezone)")
    parser.add_argument("--json", action="store_true", help="print JSON instead of a table")
    args = parser.parse_args(argv)
    if not args.dry_run:
        parser.error("Locally, only --dry-run is supported. Use scripts/run_scheduler.sh to run the deployed function.")
    event = {"dry_run": True}
    if args.date:
        event["date"] = args.date
    logging.getLogger().setLevel(logging.WARNING)
    result = run(event)
    print(json.dumps(result, indent=2) if args.json else format_table(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
