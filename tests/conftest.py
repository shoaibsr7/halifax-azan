import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))


def aladhan_payload(date_ddmmyyyy="15-12-2026", tz="America/Halifax", **overrides):
    """A trimmed copy of a real timingsByCity response for Halifax."""
    timings = {
        "Fajr": "06:16", "Sunrise": "07:44", "Dhuhr": "12:10", "Asr": "14:17", "Sunset": "16:35",
        "Maghrib": "16:35", "Isha": "18:03", "Imsak": "06:06", "Midnight": "00:10",
        "Firstthird": "21:46", "Lastthird": "02:33",
    }
    timings.update(overrides)
    return {
        "code": 200,
        "status": "OK",
        "data": {
            "timings": timings,
            "date": {"readable": "15 Dec 2026", "gregorian": {"date": date_ddmmyyyy}},
            "meta": {"timezone": tz, "method": {"id": 2, "name": "Islamic Society of North America (ISNA)"}, "school": "STANDARD"},
        },
    }


@pytest.fixture
def payload_factory():
    return aladhan_payload


@pytest.fixture
def opener_for():
    """Build a fake urlopen-style opener that returns the given payload and records URLs."""
    def make(payload):
        calls = []

        def opener(url):
            calls.append(url)
            return json.dumps(payload).encode()

        opener.calls = calls
        return opener
    return make


class FakeStore:
    """In-memory stand-in for azan.store.StateStore."""

    def __init__(self, tokens=None, last=None):
        self.tokens = tokens
        self.sensor = "NOT_DETECTED"
        self.sensors = {}
        self.sensor_history = []
        self.last = last
        self.deleted = False

    def get_tokens(self):
        return self.tokens

    def put_tokens(self, access_token, refresh_token, expires_in, now=None):
        import time
        now = now if now is not None else time.time()
        self.tokens = {"access_token": access_token, "refresh_token": refresh_token, "expires_at": int(now + expires_in)}
        return self.tokens

    def delete_tokens(self):
        self.tokens = None
        self.deleted = True

    def get_sensor_state(self, endpoint_id="azan-trigger"):
        return self.sensors.get(endpoint_id, self.sensor if endpoint_id == "azan-trigger" else "NOT_DETECTED")

    def set_sensor_state(self, state, now=None, endpoint_id="azan-trigger"):
        self.sensors[endpoint_id] = state
        self.sensor_history.append((endpoint_id, state))

    def record_trigger(self, prayer, now=None, test_sound=False):
        import time
        self.last = {"prayer": prayer, "at": int(now or time.time()), "test_sound": test_sound}

    def arm_test(self, minutes, now=None):
        import time
        now = int(now or time.time())
        self.last = {"prayer": "Dhuhr", "at": now, "test_sound": True, "test_until": now + minutes * 60}
        return self.last["test_until"]

    def mark_stopped(self, now=None):
        import time
        self.last = {**(self.last or {}), "stopped_at": int(now or time.time())}

    def last_trigger(self):
        return self.last


@pytest.fixture
def fake_store():
    return FakeStore
