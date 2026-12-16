import urllib.error
import urllib.parse
from datetime import date, timedelta

import pytest

from azan import aladhan
from azan.config import PRAYERS, PrayerSettings

DAY = date(2026, 12, 15)


def test_build_url_uses_dd_mm_yyyy_and_settings():
    url = aladhan.build_url(DAY, PrayerSettings(method=2, school=1, tune="0,1,0,0,0,0,0,0,0"))
    path, query = url.split("?")
    assert path == "https://api.aladhan.com/v1/timingsByCity/15-12-2026"
    q = urllib.parse.parse_qs(query)
    assert q == {"city": ["Halifax"], "country": ["Canada"], "method": ["2"], "school": ["1"], "tune": ["0,1,0,0,0,0,0,0,0"]}


def test_build_url_omits_empty_tune():
    assert "tune" not in aladhan.build_url(DAY, PrayerSettings())


def test_parse_returns_only_the_five_prayers_in_order(payload_factory):
    times = aladhan.parse_timings(payload_factory(), DAY, "America/Halifax")
    assert list(times) == list(PRAYERS)            # Sunrise, Imsak, Midnight... skipped
    assert "Sunrise" not in times
    assert times["Fajr"].strftime("%H:%M") == "06:16"
    assert times["Isha"].strftime("%H:%M") == "18:03"
    assert all(t.tzinfo is not None for t in times.values())


@pytest.mark.parametrize("raw,expected", [("05:43 (ADT)", (5, 43)), ("5:07", (5, 7)), ("23:59 (AST)", (23, 59)), ("00:00", (0, 0))])
def test_parse_clock_strips_suffixes(raw, expected):
    assert aladhan.parse_clock(raw) == expected


@pytest.mark.parametrize("raw", ["", "abc", "24:00", "12:60", None])
def test_parse_clock_rejects_garbage(raw):
    with pytest.raises(aladhan.AladhanError):
        aladhan.parse_clock(raw)


def test_parse_accepts_timezone_suffixes(payload_factory):
    payload = payload_factory(Fajr="06:16 (AST)", Dhuhr="12:10 (AST)")
    times = aladhan.parse_timings(payload, DAY, "America/Halifax")
    assert times["Fajr"].hour == 6 and times["Dhuhr"].minute == 10


def test_winter_times_are_ast_utc_minus_4(payload_factory):
    times = aladhan.parse_timings(payload_factory(), DAY, "America/Halifax")
    assert times["Fajr"].utcoffset() == timedelta(hours=-4)


def test_dst_start_day_uses_adt(payload_factory):
    # 2027-03-14 is the second Sunday in March: clocks go forward at 02:00.
    day = date(2027, 3, 14)
    times = aladhan.parse_timings(payload_factory("14-03-2027", Fajr="06:09", Dhuhr="13:24", Asr="16:40", Maghrib="19:19", Isha="20:39"), day, "America/Halifax")
    assert times["Fajr"].utcoffset() == timedelta(hours=-3)
    assert times["Fajr"].astimezone().utcoffset() is not None
    from zoneinfo import ZoneInfo
    assert times["Fajr"].astimezone(ZoneInfo("UTC")).strftime("%H:%M") == "09:09"


def test_dst_end_day_uses_ast(payload_factory):
    # 2027-11-07 is the first Sunday in November: clocks go back at 02:00.
    day = date(2027, 11, 7)
    times = aladhan.parse_timings(payload_factory("07-11-2027", Fajr="05:45", Dhuhr="11:58", Asr="14:35", Maghrib="17:00", Isha="18:25"), day, "America/Halifax")
    assert times["Fajr"].utcoffset() == timedelta(hours=-4)


def test_timezone_mismatch_is_rejected(payload_factory):
    with pytest.raises(aladhan.AladhanError, match="timezone"):
        aladhan.parse_timings(payload_factory(tz="America/Toronto"), DAY, "America/Halifax")


def test_date_mismatch_is_rejected(payload_factory):
    with pytest.raises(aladhan.AladhanError, match="expected 15-12-2026"):
        aladhan.parse_timings(payload_factory("16-12-2026"), DAY, "America/Halifax")


def test_error_response_is_rejected():
    with pytest.raises(aladhan.AladhanError):
        aladhan.parse_timings({"code": 400, "status": "BAD_REQUEST", "data": "Please specify a city"}, DAY, "America/Halifax")


def test_missing_prayer_is_rejected(payload_factory):
    payload = payload_factory()
    del payload["data"]["timings"]["Asr"]
    with pytest.raises(aladhan.AladhanError, match="Asr"):
        aladhan.parse_timings(payload, DAY, "America/Halifax")


def test_out_of_order_times_are_rejected(payload_factory):
    with pytest.raises(aladhan.AladhanError, match="order"):
        aladhan.parse_timings(payload_factory(Asr="11:00"), DAY, "America/Halifax")


def test_fetch_retries_transient_errors(payload_factory, opener_for, monkeypatch):
    monkeypatch.setattr(aladhan.time, "sleep", lambda s: None)
    good = opener_for(payload_factory())
    attempts = []

    def flaky(url):
        attempts.append(url)
        if len(attempts) < 3:
            raise urllib.error.URLError("timeout")
        return good(url)

    assert aladhan.fetch(DAY, PrayerSettings(), opener=flaky)["code"] == 200
    assert len(attempts) == 3


def test_fetch_gives_up_after_retries(monkeypatch):
    monkeypatch.setattr(aladhan.time, "sleep", lambda s: None)

    def down(url):
        raise urllib.error.URLError("down")

    with pytest.raises(aladhan.AladhanError, match="unavailable"):
        aladhan.fetch(DAY, PrayerSettings(), opener=down, retries=2)


def test_get_prayer_times_end_to_end(payload_factory, opener_for):
    opener = opener_for(payload_factory())
    times = aladhan.get_prayer_times(DAY, PrayerSettings(), opener=opener)
    assert len(times) == 5 and "15-12-2026" in opener.calls[0]
