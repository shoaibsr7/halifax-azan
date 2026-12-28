"""Runtime settings, read from environment variables (set by template.yaml).

Nothing secret lives here: client IDs/secrets are read from SSM Parameter
Store at runtime (see tokens.py).
"""
from __future__ import annotations

import os
from dataclasses import dataclass

# The five daily prayers we schedule. Sunrise, Imsak, Midnight etc. are skipped.
PRAYERS: tuple[str, ...] = ("Fajr", "Dhuhr", "Asr", "Maghrib", "Isha")

# Virtual contact sensors. Two start the azan, so Fajr can go to different devices than the
# other four prayers (e.g. Echo Dot at Fajr, Sonos the rest of the day).
SENSOR_ENDPOINT_ID = "azan-trigger"          # Dhuhr, Asr, Maghrib, Isha
SENSOR_FRIENDLY_NAME = "Azan Trigger"
FAJR_ENDPOINT_ID = "fajr-trigger"            # Fajr only
FAJR_FRIENDLY_NAME = "Fajr Trigger"
STOP_ENDPOINT_ID = "azan-stop"               # opened by the app's Stop button
SENSORS = {SENSOR_ENDPOINT_ID: SENSOR_FRIENDLY_NAME, FAJR_ENDPOINT_ID: FAJR_FRIENDLY_NAME, STOP_ENDPOINT_ID: "Azan Stop"}

# From the scheduled minute: up to a minute until EventBridge fires, then a recording of up to 4 minutes.
AZAN_WINDOW_SECONDS = 330


def endpoint_for_prayer(prayer: str) -> str:
    return FAJR_ENDPOINT_ID if prayer == "Fajr" else SENSOR_ENDPOINT_ID


@dataclass(frozen=True)
class PrayerSettings:
    city: str = "Halifax"
    country: str = "Canada"
    method: int = 2          # ISNA. Matches Ummah Masjid (Halifax) to within 0-2 min.
    school: int = 0          # 0 = Shafi'i/standard Asr, 1 = Hanafi.
    tune: str = ""           # Optional Aladhan per-prayer minute offsets, e.g. "0,0,0,0,0,0,0,0,0".
    timezone: str = "America/Halifax"

    @classmethod
    def from_env(cls) -> "PrayerSettings":
        return cls(
            city=os.environ.get("AZAN_CITY", cls.city),
            country=os.environ.get("AZAN_COUNTRY", cls.country),
            method=int(os.environ.get("AZAN_METHOD", cls.method)),
            school=int(os.environ.get("AZAN_SCHOOL", cls.school)),
            tune=os.environ.get("AZAN_TUNE", cls.tune),
            timezone=os.environ.get("AZAN_TIMEZONE", cls.timezone),
        )


def env(name: str, default: str | None = None) -> str:
    value = os.environ.get(name, default)
    if value is None:
        raise RuntimeError(f"Missing required environment variable {name}")
    return value
