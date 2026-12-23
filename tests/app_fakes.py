"""Stand-ins for AWS, shared by the app's tests and scripts/preview_app.py (no real speakers involved)."""
import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from azan.app_api import App, hash_passcode
from azan.app_store import AppStore

TZ = ZoneInfo("America/Halifax")
PASSCODE = "preview-only"  # for tests and the local preview; the real one is only in SSM, hashed
AUTH = {"salt": "ab" * 16, "iterations": 1000, "hash": hash_passcode(PASSCODE, "ab" * 16, 1000), "session_key": "cd" * 32}
DOT, ARC, HALL, HALL2, BED = "d0000000", "a0000000", "b1000000", "b2000000", "b3000000"
SONOS = [ARC, HALL, HALL2, BED]
TIMES = {"Fajr": "06:20", "Dhuhr": "12:13", "Asr": "14:20", "Maghrib": "16:37", "Isha": "18:06"}


class FakeTable:
    def __init__(self):
        self.items = {}

    def get_item(self, Key, ConsistentRead=False):
        item = self.items.get(Key["pk"])
        return {"Item": dict(item)} if item else {}

    def put_item(self, Item):
        self.items[Item["pk"]] = dict(Item)

    def update_item(self, Key, UpdateExpression, ExpressionAttributeNames, ExpressionAttributeValues):
        self.items.setdefault(Key["pk"], dict(Key))[ExpressionAttributeNames["#f"]] = ExpressionAttributeValues[":v"]


class FakeLogs:
    def __init__(self):
        self.trigger, self.skill, self.calls = [], [], []

    def add_run(self, at, prayer, speakers, test=False, skipped=False):
        rid, ms = f"run-{len(self.trigger)}", int(at.timestamp() * 1000)
        event = {"prayer": prayer, **({"test": True} if test else {"scheduled_for": at.isoformat()})}
        line = lambda text: f"[INFO]\t2026-01-01T00:00:00Z\t{rid}\t{text}\n"  # noqa: E731
        self.trigger.append({"timestamp": ms, "message": line("Trigger event: " + json.dumps(event))})
        self.trigger.append({"timestamp": ms + 3000, "message": line(
            f"Skipped {prayer}: switched off in the app" if skipped else f"Sent DETECTED on x for {prayer}")})
        for i, s in enumerate(speakers):
            self.skill.append({"timestamp": ms + 4000 + i, "message": line(f'Device {s} interfaces: ["AudioPlayer"]')})

    def filter_log_events(self, logGroupName, filterPattern, startTime, endTime, nextToken=None):
        self.calls.append(startTime)
        return {"events": [e for e in getattr(self, logGroupName) if startTime <= e["timestamp"] <= endTime]}


class FakeScheduler:
    def list_schedules(self, GroupName, NamePrefix):
        return {"Schedules": [{"Name": NamePrefix + p.lower(), "State": "ENABLED"} for p in TIMES]}


class FakeState:
    last = None

    def last_trigger(self):
        return self.last


def at(day, prayer):
    return datetime.combine(day, datetime.strptime(TIMES[prayer], "%H:%M").time(), TZ)


def opener(url):
    day = url.split("timingsByCity/")[1][:10]
    return json.dumps({"code": 200, "data": {"timings": {**TIMES, "Sunrise": "07:48"}, "date": {"gregorian": {"date": day}},
                                             "meta": {"timezone": "America/Halifax"}}}).encode()


def make_app(now, clock=None):
    """Six past days plus today up to `now`; three days ago nobody answered Fajr, yesterday an extra speaker did."""
    logs, invoked = FakeLogs(), []
    for back in range(6, -1, -1):
        day = now.date() - timedelta(days=back)
        for p in TIMES:
            if at(day, p) < now - timedelta(minutes=3):
                who = SONOS if p != "Fajr" else [] if back == 3 else [DOT, HALL] if back == 1 else [DOT]
                logs.add_run(at(day, p), p, who)
    app = App(store=AppStore(FakeTable()), auth=AUTH, logs=logs, scheduler=FakeScheduler(), invoke=invoked.append,
              state=FakeState(), opener=opener, now=clock or (lambda: now.timestamp()))
    app.invoked, app.logs = invoked, logs
    return app
