"""Runtime settings, read from environment variables (set by template.yaml).

Nothing secret lives here: client IDs/secrets are read from SSM Parameter
Store at runtime (see tokens.py).
"""
from __future__ import annotations

import os
from dataclasses import dataclass

# The five daily prayers we schedule. Sunrise, Imsak, Midnight etc. are skipped.
PRAYERS: tuple[str, ...] = ("Fajr", "Dhuhr", "Asr", "Maghrib", "Isha")

SENSOR_ENDPOINT_ID = "azan-trigger"
SENSOR_FRIENDLY_NAME = "Azan Trigger"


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
