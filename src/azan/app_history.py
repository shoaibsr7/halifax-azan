"""Work out, from the existing Lambda logs, which speakers asked for each azan.

"Reached" means the speaker's routine ran and it was sent the recording. Alexa does
not report whether the sound was actually audible (Do Not Disturb, volume...).
"""
from __future__ import annotations

import json
import re
from collections import Counter
from datetime import datetime
from zoneinfo import ZoneInfo

ANSWER_SECONDS = 60  # speakers ask within a few seconds of the sensor opening
_DEVICE = re.compile(r"Device (\w+) interfaces")


def _split(message: str) -> tuple[str, str]:
    """Lambda's log line is level\\ttime\\trequest-id\\ttext -> (request id, text)."""
    parts = message.rstrip("\n").split("\t", 3)
    return (parts[2], parts[3]) if len(parts) == 4 else ("", message)


def parse_runs(trigger_events: list[dict], skill_events: list[dict]) -> list[dict]:
    """One entry per trigger run: prayer, test?, when it opened the sensor, who asked."""
    runs: dict[str, dict] = {}
    for e in sorted(trigger_events, key=lambda e: e["timestamp"]):
        request_id, text = _split(e["message"])
        if text.startswith("Trigger event: "):
            event = json.loads(text[len("Trigger event: "):])
            if "action" in event or not event.get("prayer"):
                continue
            runs.setdefault(request_id, {"prayer": event["prayer"].capitalize(), "test": bool(event.get("test")),
                                         "at": e["timestamp"] // 1000, "sent": None, "skipped": False, "speakers": []})
        elif request_id in runs and text.startswith("Sent DETECTED"):
            runs[request_id]["sent"] = e["timestamp"] / 1000
        elif request_id in runs and text.startswith("Skipped "):
            runs[request_id]["skipped"] = True

    ordered = sorted(runs.values(), key=lambda r: r["at"])
    for e in sorted(skill_events, key=lambda e: e["timestamp"]):
        found, asked = _DEVICE.search(e["message"]), e["timestamp"] / 1000
        opened = [r for r in ordered if r["sent"] and -3 <= asked - r["sent"] <= ANSWER_SECONDS]
        if found and opened and found.group(1) not in opened[-1]["speakers"]:
            opened[-1]["speakers"].append(found.group(1))
    return ordered


def by_day(runs: list[dict], tz_name: str) -> dict[str, dict]:
    """{"2026-12-22": {"Fajr": {...}}}, real prayers only (tests left out)."""
    days: dict[str, dict] = {}
    for r in runs:
        if not r["test"]:
            day = datetime.fromtimestamp(r["at"], ZoneInfo(tz_name)).date().isoformat()
            days.setdefault(day, {})[r["prayer"]] = {k: r[k] for k in ("at", "sent", "skipped", "speakers")}
    return days


def usual_speakers(days: dict[str, dict]) -> dict[str, list[str]]:
    """Speakers that asked in more than half of the recent Fajrs / other prayers."""
    usual = {}
    for group, wanted in (("Fajr", lambda p: p == "Fajr"), ("other", lambda p: p != "Fajr")):
        played = [v for prayers in days.values() for p, v in prayers.items() if wanted(p) and v["sent"]]
        counts = Counter(s for v in played for s in v["speakers"])
        usual[group] = sorted(s for s, n in counts.items() if n * 2 > len(played))
    return usual


def fetch_events(logs, group: str, pattern: str, start: int, end: int) -> list[dict]:
    events, token = [], None
    while True:
        kwargs = {"logGroupName": group, "filterPattern": pattern, "startTime": start * 1000, "endTime": end * 1000}
        page = logs.filter_log_events(**kwargs, **({"nextToken": token} if token else {}))
        events += page.get("events", [])
        token = page.get("nextToken")
        if not token:
            return events
