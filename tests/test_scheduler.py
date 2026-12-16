import json
from datetime import date, datetime
from zoneinfo import ZoneInfo

import boto3
import pytest
from botocore.stub import ANY, Stubber

from azan import scheduler

TZ = "America/Halifax"
HFX = ZoneInfo(TZ)
DAY = date(2026, 12, 15)
TARGET = "arn:aws:lambda:us-east-1:123456789012:function:halifax-azan-Trigger"
ROLE = "arn:aws:iam::123456789012:role/halifax-azan-SchedulerInvokeRole"


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv("TRIGGER_FUNCTION_ARN", TARGET)
    monkeypatch.setenv("SCHEDULER_ROLE_ARN", ROLE)
    monkeypatch.setenv("SCHEDULE_GROUP", "halifax-azan")
    for var in ("AZAN_CITY", "AZAN_COUNTRY", "AZAN_METHOD", "AZAN_SCHOOL", "AZAN_TUNE", "AZAN_TIMEZONE", "DRY_RUN"):
        monkeypatch.delenv(var, raising=False)


@pytest.fixture
def client():
    return boto3.client("scheduler", region_name="us-east-1", aws_access_key_id="x", aws_secret_access_key="x")


def expected_params(prayer, hhmm):
    return {
        "Name": f"azan-20261215-{prayer.lower()}",
        "GroupName": "halifax-azan",
        "Description": ANY,
        "ScheduleExpression": f"at(2026-12-15T{hhmm}:00)",
        "ScheduleExpressionTimezone": TZ,
        "FlexibleTimeWindow": {"Mode": "OFF"},
        "ActionAfterCompletion": "DELETE",
        "State": "ENABLED",
        "Target": {
            "Arn": TARGET,
            "RoleArn": ROLE,
            "Input": ANY,
            "RetryPolicy": {"MaximumRetryAttempts": 2, "MaximumEventAgeInSeconds": 300},
        },
    }


ALL = [("Fajr", "06:16"), ("Dhuhr", "12:10"), ("Asr", "14:17"), ("Maghrib", "16:35"), ("Isha", "18:03")]


def test_schedule_names_are_unique_per_day_and_prayer():
    assert scheduler.schedule_name(DAY, "Fajr") == "azan-20261215-fajr"
    assert scheduler.schedule_name(date(2027, 1, 1), "Isha") == "azan-20270101-isha"


def test_plan_uses_local_wall_clock_at_expressions():
    times = {p: datetime(2026, 12, 15, int(t[:2]), int(t[3:]), tzinfo=HFX) for p, t in ALL}
    plan = scheduler.plan_schedules(DAY, times, datetime(2026, 12, 15, 0, 5, tzinfo=HFX), TZ)
    assert [p.expression for p in plan] == [f"at(2026-12-15T{t}:00)" for _, t in ALL]
    assert all(p.timezone == TZ and p.skip_reason is None for p in plan)
    assert plan[0].utc_time.strftime("%H:%M") == "10:16"   # AST = UTC-4


def test_plan_skips_prayers_already_passed_or_within_a_minute():
    times = {p: datetime(2026, 12, 15, int(t[:2]), int(t[3:]), tzinfo=HFX) for p, t in ALL}
    now = datetime(2026, 12, 15, 14, 16, 30, tzinfo=HFX)  # 30 s before Asr
    plan = scheduler.plan_schedules(DAY, times, now, TZ)
    assert [p.prayer for p in plan if p.skip_reason] == ["Fajr", "Dhuhr", "Asr"]
    assert [p.prayer for p in plan if not p.skip_reason] == ["Maghrib", "Isha"]


def test_run_creates_five_schedules_at_0005(env, client, payload_factory, opener_for):
    stub = Stubber(client)
    for prayer, hhmm in ALL:
        stub.add_response("create_schedule", {"ScheduleArn": f"arn:aws:scheduler:::schedule/halifax-azan/{prayer}"},
                          expected_params(prayer, hhmm))
    with stub:
        result = scheduler.run({}, now=datetime(2026, 12, 15, 0, 5, tzinfo=HFX), client=client,
                               opener=opener_for(payload_factory()))
    stub.assert_no_pending_responses()
    assert result["created"] == [f"azan-20261215-{p.lower()}" for p, _ in ALL]
    assert result["skipped"] == [] and result["updated"] == []


def test_target_input_carries_prayer_name(env, client, payload_factory, opener_for):
    captured = []
    client.meta.events.register("provide-client-params.scheduler.CreateSchedule",
                                lambda params, **kw: captured.append(json.loads(params["Target"]["Input"])))
    stub = Stubber(client)
    for prayer, hhmm in ALL:
        stub.add_response("create_schedule", {"ScheduleArn": "arn"}, expected_params(prayer, hhmm))
    with stub:
        scheduler.run({}, now=datetime(2026, 12, 15, 0, 5, tzinfo=HFX), client=client, opener=opener_for(payload_factory()))
    assert [c["prayer"] for c in captured] == [p for p, _ in ALL]
    assert captured[0]["scheduled_for"] == "2026-12-15T06:16:00-04:00"


def test_run_mid_day_only_creates_remaining(env, client, payload_factory, opener_for):
    stub = Stubber(client)
    stub.add_response("create_schedule", {"ScheduleArn": "arn"}, expected_params("Maghrib", "16:35"))
    stub.add_response("create_schedule", {"ScheduleArn": "arn"}, expected_params("Isha", "18:03"))
    with stub:
        result = scheduler.run({}, now=datetime(2026, 12, 15, 15, 0, tzinfo=HFX), client=client,
                               opener=opener_for(payload_factory()))
    assert result["skipped"] == ["azan-20261215-fajr", "azan-20261215-dhuhr", "azan-20261215-asr"]
    assert len(result["created"]) == 2


def test_rerun_updates_existing_schedule(env, client, payload_factory, opener_for):
    stub = Stubber(client)
    stub.add_client_error("create_schedule", service_error_code="ConflictException", http_status_code=409,
                          expected_params=expected_params("Isha", "18:03"))
    stub.add_response("update_schedule", {"ScheduleArn": "arn"}, expected_params("Isha", "18:03"))
    with stub:
        result = scheduler.run({}, now=datetime(2026, 12, 15, 17, 0, tzinfo=HFX), client=client,
                               opener=opener_for(payload_factory()))
    stub.assert_no_pending_responses()
    assert result["updated"] == ["azan-20261215-isha"] and result["created"] == []


def test_dry_run_never_calls_aws(env, client, payload_factory, opener_for):
    stub = Stubber(client)  # no responses queued: any AWS call would raise
    with stub:
        result = scheduler.run({"dry_run": True}, now=datetime(2026, 12, 15, 0, 5, tzinfo=HFX), client=client,
                               opener=opener_for(payload_factory()))
    assert result["dry_run"] is True
    assert [s["expression"] for s in result["schedules"]] == [f"at(2026-12-15T{t}:00)" for _, t in ALL]
    assert "created" not in result


def test_dry_run_env_var(env, monkeypatch, client, payload_factory, opener_for):
    monkeypatch.setenv("DRY_RUN", "true")
    with Stubber(client):
        result = scheduler.run({}, now=datetime(2026, 12, 15, 0, 5, tzinfo=HFX), client=client, opener=opener_for(payload_factory()))
    assert result["dry_run"] is True


def test_today_is_computed_in_halifax_not_utc():
    # 02:30 UTC on Dec 16 is still Dec 15 in Halifax (22:30 AST).
    day, now = scheduler.today_in(TZ, datetime(2026, 12, 16, 2, 30, tzinfo=ZoneInfo("UTC")))
    assert day == date(2026, 12, 15) and now.hour == 22


def test_settings_from_env_are_passed_to_aladhan(env, monkeypatch, payload_factory, opener_for):
    monkeypatch.setenv("AZAN_METHOD", "15")
    monkeypatch.setenv("AZAN_SCHOOL", "1")
    opener = opener_for(payload_factory())
    scheduler.run({"dry_run": True}, now=datetime(2026, 12, 15, 0, 5, tzinfo=HFX), opener=opener)
    assert "method=15" in opener.calls[0] and "school=1" in opener.calls[0]


def test_format_table_mentions_every_prayer(env, payload_factory, opener_for):
    result = scheduler.run({"dry_run": True}, now=datetime(2026, 12, 15, 0, 5, tzinfo=HFX), opener=opener_for(payload_factory()))
    table = scheduler.format_table(result)
    for prayer, hhmm in ALL:
        assert prayer in table and f"{hhmm} UTC-04" in table
