"""Fetch and parse daily prayer times from the free Aladhan API.

https://aladhan.com/prayer-times-api#GetTimingsByCity
"""
from __future__ import annotations

import json
import logging
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime
from typing import Callable
from zoneinfo import ZoneInfo

from .config import PRAYERS, PrayerSettings

log = logging.getLogger(__name__)

API_BASE = "https://api.aladhan.com/v1/timingsByCity"
_TIME_RE = re.compile(r"^\s*(\d{1,2}):(\d{2})")  # "05:43", "05:43 (ADT)", "5:43"


class AladhanError(RuntimeError):
    pass


def build_url(day: date, settings: PrayerSettings) -> str:
    params = {
        "city": settings.city,
        "country": settings.country,
        "method": settings.method,
        "school": settings.school,
    }
    if settings.tune:
        params["tune"] = settings.tune
    return f"{API_BASE}/{day:%d-%m-%Y}?{urllib.parse.urlencode(params)}"


def _default_opener(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "halifax-azan/1.0", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as resp:  # noqa: S310 - fixed https URL
        return resp.read()


def fetch(
    day: date,
    settings: PrayerSettings,
    opener: Callable[[str], bytes] = _default_opener,
    retries: int = 3,
    backoff: float = 2.0,
) -> dict:
    """Return the raw Aladhan JSON for `day`, retrying transient failures."""
    url = build_url(day, settings)
    last_err: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            return json.loads(opener(url))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as err:
            last_err = err
            log.warning("Aladhan request failed (attempt %d/%d): %s", attempt, retries, err)
            if attempt < retries:
                time.sleep(backoff * attempt)
    raise AladhanError(f"Aladhan API unavailable after {retries} attempts: {last_err}")


def parse_clock(value: str) -> tuple[int, int]:
    """Parse "HH:MM" with an optional suffix such as " (ADT)"."""
    m = _TIME_RE.match(value or "")
    if not m:
        raise AladhanError(f"Unrecognised time value: {value!r}")
    hour, minute = int(m.group(1)), int(m.group(2))
    if not (0 <= hour < 24 and 0 <= minute < 60):
        raise AladhanError(f"Out-of-range time value: {value!r}")
    return hour, minute


def parse_timings(payload: dict, day: date, tz_name: str) -> dict[str, datetime]:
    """Turn an Aladhan response into {prayer: timezone-aware datetime} for the 5 prayers.

    Times are wall-clock times in `tz_name`; attaching the IANA zone (rather than a
    fixed offset) means AST/ADT is resolved correctly for that specific date.
    """
    if payload.get("code") != 200 or not isinstance(payload.get("data"), dict):
        raise AladhanError(f"Aladhan returned an error: {payload.get('status') or payload.get('data')!r}")
    data = payload["data"]

    api_tz = (data.get("meta") or {}).get("timezone")
    if api_tz and api_tz != tz_name:
        raise AladhanError(
            f"Aladhan resolved the city to timezone {api_tz!r}, expected {tz_name!r}. "
            "Check AZAN_CITY/AZAN_COUNTRY/AZAN_TIMEZONE."
        )

    api_date = ((data.get("date") or {}).get("gregorian") or {}).get("date")
    if api_date and api_date != f"{day:%d-%m-%Y}":
        raise AladhanError(f"Aladhan returned times for {api_date}, expected {day:%d-%m-%Y}")

    timings = data.get("timings") or {}
    zone = ZoneInfo(tz_name)
    result: dict[str, datetime] = {}
    for prayer in PRAYERS:
        if prayer not in timings:
            raise AladhanError(f"Aladhan response is missing {prayer}")
        hour, minute = parse_clock(timings[prayer])
        result[prayer] = datetime(day.year, day.month, day.day, hour, minute, tzinfo=zone)

    ordered = list(result.values())
    if ordered != sorted(ordered):
        raise AladhanError(f"Prayer times are not in order: {timings}")
    return result


def get_prayer_times(day: date, settings: PrayerSettings, opener: Callable[[str], bytes] = _default_opener) -> dict[str, datetime]:
    return parse_timings(fetch(day, settings, opener=opener), day, settings.timezone)
