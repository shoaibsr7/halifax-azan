import json
from datetime import datetime, timedelta

import pytest

from azan import app_api, app_history, trigger
from azan.app_store import AppStore, is_muted

from app_fakes import ARC, DOT, HALL, PASSCODE, SONOS, TZ, FakeTable, make_app

NOW = datetime(2026, 12, 22, 15, 0, tzinfo=TZ)


@pytest.fixture(autouse=True)
def app_env(monkeypatch):
    for k, v in {"TRIGGER_LOGS": "trigger", "SKILL_LOGS": "skill", "SCHEDULE_GROUP": "g"}.items():
        monkeypatch.setenv(k, v)


@pytest.fixture
def app():
    return make_app(NOW)


def call(app, method, path, body=None, cookie=None, headers=None):
    event = {"requestContext": {"http": {"method": method}}, "rawPath": path, "headers": headers or {"x-azan": "1"},
             "body": json.dumps(body) if body is not None else None, "cookies": [cookie] if cookie else []}
    r = app_api.route(event, app)
    return r["statusCode"], json.loads(r["body"]), (r.get("cookies") or [None])[0]


def sign_in(app):
    status, _, cookie = call(app, "POST", "/api/login", {"passcode": PASSCODE})
    assert status == 200
    return cookie.split(";")[0]


# --- access -----------------------------------------------------------------
@pytest.mark.parametrize("method,path", [("GET", "/api/state"), ("POST", "/api/prayer"), ("POST", "/api/ping"),
                                         ("POST", "/api/speaker"), ("POST", "/api/test-mode"), ("POST", "/api/stop"), ("GET", "/api/nope")])
def test_everything_needs_a_session(app, method, path):
    assert call(app, method, path, {})[0] == 401
    assert call(app, method, path, {}, cookie="__Host-azan=9999999999.deadbeef")[0] == 401
    assert app.invoked == []


def test_cookie_is_locked_down_and_expires(app):
    _, _, raw = call(app, "POST", "/api/login", {"passcode": PASSCODE})
    assert all(flag in raw for flag in ("HttpOnly", "Secure", "SameSite=Strict"))
    cookie = raw.split(";")[0]
    assert call(app, "GET", "/api/state", cookie=cookie)[0] == 200
    app.clock = lambda: NOW.timestamp() + app_api.SESSION_SECONDS + 1
    assert call(app, "GET", "/api/state", cookie=cookie)[0] == 401


def test_changing_the_passcode_signs_everyone_out(app):
    cookie = sign_in(app)
    app._auth = {**app._auth, "session_key": "ef" * 32}
    assert call(app, "GET", "/api/state", cookie=cookie)[0] == 401


def test_wrong_passcodes_lock_login_for_a_while(app):
    for _ in range(app_api.MAX_FAILURES):
        assert call(app, "POST", "/api/login", {"passcode": "nope"})[0] == 401
    assert call(app, "POST", "/api/login", {"passcode": PASSCODE})[0] == 429
    app.clock = lambda: NOW.timestamp() + app_api.LOCK_WINDOW
    assert call(app, "POST", "/api/login", {"passcode": PASSCODE})[0] == 200


@pytest.mark.parametrize("body", [{}, {"passcode": None}, {"passcode": 5}, {"passcode": "x" * 5000}])
def test_malformed_login_is_refused(app, body):
    assert call(app, "POST", "/api/login", body)[0] == 401


def test_requests_without_the_app_header_are_refused(app):
    assert call(app, "GET", "/api/state", cookie=sign_in(app), headers={"host": "x"})[0] == 403


def test_errors_do_not_leak_details(app):
    cookie = sign_in(app)
    app.store.settings = lambda: 1 / 0
    status, body, _ = call(app, "GET", "/api/state", cookie=cookie)
    assert status == 500 and "division" not in body["error"]


# --- what the phone shows -----------------------------------------------------
def test_state_shows_today_and_next_prayer(app):
    state = app.state()
    assert [(p["name"], p["status"]) for p in state["prayers"]] == [
        ("Fajr", "reached"), ("Dhuhr", "reached"), ("Asr", "reached"), ("Maghrib", "upcoming"), ("Isha", "upcoming")]
    assert state["next"]["name"] == "Maghrib" and state["next"]["at"].endswith("16:37:00-04:00")
    assert sorted(state["prayers"][1]["speakers"]) == sorted(SONOS)


def test_after_isha_next_is_tomorrows_fajr():
    state = make_app(NOW.replace(hour=22)).state()
    assert state["next"]["name"] == "Fajr" and state["next"]["at"].startswith("2026-12-23")


def test_silent_and_unexpected_speakers_are_reported(app):
    past = {(p["date"], p["name"]): p for p in app.state()["past"]}
    assert past["2026-12-19", "Fajr"]["status"] == "silent" and past["2026-12-19", "Fajr"]["missing"] == [DOT]
    assert past["2026-12-21", "Fajr"]["extra"] == [HALL]


def test_missing_speaker_is_partial(app):
    app.logs.skill = [e for e in app.logs.skill if not (ARC in e["message"] and e["timestamp"] > (NOW.timestamp() - 3 * 3600) * 1000)]
    dhuhr = app.state()["prayers"][1]
    assert dhuhr["status"] == "partial" and dhuhr["missing"] == [ARC]


def test_prayer_that_never_ran_is_missed():
    app = make_app(NOW)
    app.logs.trigger = [e for e in app.logs.trigger if e["timestamp"] < (NOW.timestamp() - 3600) * 1000]
    assert app.state()["prayers"][2]["status"] == "missed"


def test_unscheduled_prayer_is_flagged(app):
    app._scheduler = type("S", (), {"list_schedules": lambda self, **k: {"Schedules": []}})()
    assert app.state()["prayers"][3]["status"] == "unscheduled"


def test_tests_are_not_counted_as_prayers(app):
    app.logs.add_run(NOW - timedelta(minutes=2), "dhuhr", SONOS[:2], test=True)
    state = app.state()
    assert state["last_test"]["speakers"] == SONOS[:2]
    assert state["prayers"][1]["at"].endswith("12:13:00-04:00") and len(state["prayers"][1]["speakers"]) == 4


def test_finished_days_are_read_from_logs_only_once(app):
    first, again = app.state(), None
    app.logs.calls.clear()
    again = app.state()
    midnight = NOW.replace(hour=0, minute=0).timestamp() * 1000
    assert again == first and app.logs.calls == [midnight, midnight]


def test_voice_requests_long_after_a_prayer_are_ignored():
    line = "[INFO]\tt\tr\t"
    runs = app_history.parse_runs(
        [{"timestamp": 0, "message": line + 'Trigger event: {"prayer": "Asr", "scheduled_for": "x"}'},
         {"timestamp": 1000, "message": line + "Sent DETECTED on azan-trigger for Asr"}],
        [{"timestamp": 2000, "message": "Device aaaaaaaa interfaces: []"}, {"timestamp": 90_000, "message": "Device bbbbbbbb interfaces: []"}])
    assert runs[0]["speakers"] == ["aaaaaaaa"]


# --- controls -------------------------------------------------------------------
def test_switching_a_prayer_off_and_on(app):
    cookie = sign_in(app)
    assert call(app, "POST", "/api/prayer", {"prayer": "Isha", "on": False}, cookie)[0] == 200
    assert is_muted("Isha", app.store) and not is_muted("Asr", app.store)
    assert app.state()["prayers"][4]["on"] is False
    call(app, "POST", "/api/prayer", {"prayer": "Isha", "on": True}, cookie)
    assert not is_muted("Isha", app.store)


@pytest.mark.parametrize("path,body", [("/api/prayer", {"prayer": "Sunrise", "on": True}), ("/api/prayer", {"prayer": "Asr", "on": "no"}),
                                       ("/api/speaker", {"id": "../x", "name": "a"}), ("/api/speaker", {"id": ARC, "name": "  "}),
                                       ("/api/ping", {"group": "all"})])
def test_bad_input_is_refused(app, path, body):
    assert call(app, "POST", path, body, sign_in(app))[0] == 400


def test_ping_and_test_mode_go_through_the_trigger(app):
    cookie = sign_in(app)
    call(app, "POST", "/api/ping", {"group": "fajr"}, cookie)
    call(app, "POST", "/api/test-mode", {"on": True}, cookie)
    call(app, "POST", "/api/test-mode", {"on": False}, cookie)
    assert app.invoked[0]["prayer"] == "fajr" and app.invoked[0]["test_sound"] is True
    assert [e.get("action") for e in app.invoked[1:]] == ["arm_test", "disarm_test"]


def test_naming_a_speaker(app):
    call(app, "POST", "/api/speaker", {"id": ARC, "name": " Living   room Arc "}, sign_in(app))
    assert {s["id"]: s["name"] for s in app.state()["speakers"]}[ARC] == "Living room Arc"


# --- the trigger honours the switches, and fails towards playing ------------------
def run_trigger(event, fake_store, muted):
    sent = []
    result = trigger.run(event, store=fake_store(), token_getter=lambda s, force_refresh=False: "T",
                         post=lambda url, body, token: sent.append(body) or (202, ""), sleep=lambda s: None, muted=muted)
    return result, sent


def test_switched_off_prayer_is_skipped(fake_store):
    result, sent = run_trigger({"prayer": "Isha", "scheduled_for": "x"}, fake_store, lambda p: p == "Isha")
    assert result["skipped"] and sent == []


def test_tests_play_even_when_switched_off(fake_store):
    assert len(run_trigger({"prayer": "isha", "test": True}, fake_store, lambda p: True)[1]) == 2


def test_prayer_plays_if_settings_cannot_be_read():
    broken = AppStore(FakeTable())
    broken.table.get_item = lambda **k: 1 / 0
    assert is_muted("Isha", broken) is False
