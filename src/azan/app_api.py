"""Private API behind the phone app (CloudFront /api/* -> this Lambda's function URL).

Everything except login needs the session cookie. The passcode is never stored:
scripts/set_app_passcode.sh puts a salted hash and a random signing key in SSM.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from http.cookies import SimpleCookie
from zoneinfo import ZoneInfo

from . import aladhan, app_history
from .app_store import AppStore
from .config import AZAN_WINDOW_SECONDS, PRAYERS, PrayerSettings
from .scheduler import schedule_name

log = logging.getLogger()
log.setLevel(logging.INFO)

COOKIE = "__Host-azan"
SESSION_SECONDS = 180 * 86400
LOCK_WINDOW, MAX_FAILURES = 15 * 60, 10
HISTORY_DAYS = 7


class ApiError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


# passcode and session ------------------------------------------------------
def hash_passcode(passcode: str, salt: str, iterations: int) -> str:
    return hashlib.pbkdf2_hmac("sha256", passcode.encode(), bytes.fromhex(salt), iterations).hex()


def _sign(auth: dict, expires: str) -> str:
    return hmac.new(bytes.fromhex(auth["session_key"]), expires.encode(), hashlib.sha256).hexdigest()


def new_session(auth: dict, now: float) -> str:
    expires = str(int(now) + SESSION_SECONDS)
    return f"{expires}.{_sign(auth, expires)}"


def valid_session(auth: dict, value: str, now: float) -> bool:
    expires, _, signature = (value or "").partition(".")
    return expires.isascii() and expires.isdigit() and int(expires) > now \
        and hmac.compare_digest(signature.encode(), _sign(auth, expires).encode())


def _cookie(value: str, max_age: int) -> str:
    return f"{COOKIE}={value}; Path=/; Max-Age={max_age}; HttpOnly; Secure; SameSite=Strict"


class App:
    def __init__(self, store=None, auth=None, logs=None, scheduler=None, invoke=None, state=None, opener=None, now=None):
        self.store, self._auth, self._logs, self._scheduler = store, auth, logs, scheduler
        self._invoke, self._state, self._opener = invoke, state, opener
        self.clock = now or time.time
        self.settings = PrayerSettings.from_env()

    # AWS clients, created on first use --------------------------------------
    @classmethod
    def from_aws(cls) -> "App":
        import boto3

        from .store import StateStore

        fn = boto3.client("lambda")

        def invoke(payload: dict) -> None:
            fn.invoke(FunctionName=os.environ["TRIGGER_FUNCTION"], InvocationType="Event", Payload=json.dumps(payload).encode())

        return cls(store=AppStore(), logs=boto3.client("logs"), scheduler=boto3.client("scheduler"),
                   invoke=invoke, state=StateStore())

    def auth(self) -> dict:
        if self._auth is None:
            import boto3
            from botocore.exceptions import ClientError

            try:
                value = boto3.client("ssm").get_parameter(Name=os.environ["AUTH_PARAMETER"], WithDecryption=True)
            except ClientError as err:
                if err.response["Error"]["Code"] == "ParameterNotFound":
                    raise ApiError(503, "No passcode yet. On your Mac, run scripts/set_app_passcode.sh.") from err
                raise
            # Not cached for long: a changed passcode must sign other phones out.
            self._auth, self._auth_at = json.loads(value["Parameter"]["Value"]), self.clock()
        return self._auth

    def refresh_auth(self) -> None:
        if self.clock() - getattr(self, "_auth_at", self.clock()) > 60:
            self._auth = None

    # login --------------------------------------------------------------------
    def login(self, body: dict) -> tuple[dict, str]:
        auth, now = self.auth(), self.clock()
        window = int(now) // LOCK_WINDOW
        if self.store.login_failures(window) >= MAX_FAILURES:
            raise ApiError(429, "Too many wrong passcodes. Try again in 15 minutes.")
        passcode = body.get("passcode")
        if not isinstance(passcode, str) or len(passcode) > 200 or not hmac.compare_digest(
                hash_passcode(passcode, auth["salt"], int(auth["iterations"])), auth["hash"]):
            self.store.add_login_failure(window)
            raise ApiError(401, "Wrong passcode.")
        return {"ok": True}, _cookie(new_session(auth, now), SESSION_SECONDS)

    # reading --------------------------------------------------------------------
    def times(self, day: date) -> dict[str, str]:
        cached = self.store.times(day.isoformat())
        if cached:
            return cached
        found = aladhan.get_prayer_times(day, self.settings, **({"opener": self._opener} if self._opener else {}))
        times = {p: t.isoformat() for p, t in found.items()}
        self.store.put_times(day.isoformat(), times, int(self.clock()) + 3 * 86400)
        return times

    def scheduled(self, day: date) -> set[str]:
        page = self._scheduler.list_schedules(GroupName=os.environ["SCHEDULE_GROUP"], NamePrefix=f"azan-{day:%Y%m%d}-")
        return {s["Name"] for s in page["Schedules"] if s["State"] == "ENABLED"}

    def recent(self, today: date) -> tuple[dict, list[dict]]:
        """(days, today's runs). Finished days come from the cache; only the rest is read from the logs."""
        tz = self.settings.timezone
        wanted = [(today - timedelta(days=n)).isoformat() for n in range(HISTORY_DAYS)]
        days = {d: v for d, v in self.store.history().items() if d in wanted[1:]}
        first = min([today.isoformat()] + [d for d in wanted if d not in days])
        start = int(datetime.fromisoformat(first).replace(tzinfo=ZoneInfo(tz)).timestamp())
        end = int(self.clock()) + 60
        with ThreadPoolExecutor(2) as pool:
            runs = app_history.parse_runs(*pool.map(lambda q: app_history.fetch_events(self._logs, os.environ[q[0]], q[1], start, end), [
                ("TRIGGER_LOGS", '?"Trigger event" ?"Sent DETECTED" ?"Skipped"'), ("SKILL_LOGS", '"interfaces:"')]))
        fresh = app_history.by_day(runs, tz)
        missing = [d for d in wanted[1:] if d not in days]
        for d in missing:
            days[d] = fresh.get(d, {})
        if missing:
            self.store.put_history(days)
        days[today.isoformat()] = fresh.get(today.isoformat(), {})
        return days, runs

    @staticmethod
    def _result(run: dict | None, usual: list[str]) -> dict:
        if run is None:
            return {"status": "missed", "speakers": [], "missing": usual, "extra": []}
        got = run["speakers"]
        missing = [s for s in usual if s not in got]
        status = "skipped" if run["skipped"] else "failed" if not run["sent"] else "silent" if not got \
            else "partial" if missing else "reached"
        return {"status": status, "speakers": got, "missing": missing,
                "extra": [s for s in got if usual and s not in usual]}

    def state(self) -> dict:
        now = datetime.fromtimestamp(self.clock(), ZoneInfo(self.settings.timezone))
        today = now.date()
        settings, times = self.store.settings(), self.times(today)
        days, runs = self.recent(today)
        usual = app_history.usual_speakers(days)
        scheduled = self.scheduled(today)

        prayers = []
        for p in PRAYERS:
            at = datetime.fromisoformat(times[p])
            row = {"name": p, "at": times[p], "on": p not in settings["muted"]}
            run = days[today.isoformat()].get(p)
            waiting = run is None and now < at + timedelta(minutes=2) or \
                run is not None and not run["skipped"] and not run["speakers"] and now.timestamp() - run["at"] < 60
            if waiting:
                status = "starting" if now >= at else "upcoming" if schedule_name(today, p) in scheduled else "unscheduled"
                row.update(status=status, speakers=[], missing=[], extra=[])
            else:
                row.update(self._result(run, usual["Fajr" if p == "Fajr" else "other"]))
            prayers.append(row)

        upcoming = [p for p in prayers if datetime.fromisoformat(p["at"]) > now]
        if upcoming:
            following = {"name": upcoming[0]["name"], "at": upcoming[0]["at"], "on": upcoming[0]["on"]}
        else:
            following = {"name": "Fajr", "at": self.times(today + timedelta(days=1))["Fajr"], "on": "Fajr" not in settings["muted"]}

        past = []
        for d in sorted((d for d in days if d != today.isoformat() and days[d]), reverse=True):
            for p in PRAYERS:
                result = self._result(days[d].get(p), usual["Fajr" if p == "Fajr" else "other"])
                past.append({"date": d, "name": p, **result})
        ids = sorted({s for v in days.values() for r in v.values() for s in r["speakers"]} | {s for r in runs for s in r["speakers"]})
        tests = [r for r in runs if r["test"]]
        last = self._state.last_trigger() or {}
        # A manual --real-azan run also counts as playing; scheduled ones the phone works out from the times.
        manual = last.get("at", 0) if not last.get("test_sound") else 0
        stopped_at = int(last.get("stopped_at") or 0)
        test_until = int(last.get("test_until") or 0) if last.get("test_sound") else 0
        return {
            "now": now.isoformat(), "timezone": self.settings.timezone, "city": self.settings.city,
            "prayers": prayers, "next": following, "past": past,
            "speakers": [{"id": s, "name": settings["names"].get(s) or f"Speaker {s[:4]}", "named": s in settings["names"],
                          "fajr": s in usual["Fajr"], "other": s in usual["other"]} for s in ids],
            "play_window": AZAN_WINDOW_SECONDS, "stopped_at": stopped_at,
            "manual_until": manual + 250 if manual and manual + 250 > now.timestamp() else 0,
            "test_until": test_until if test_until > now.timestamp() else 0,
            "last_test": {k: tests[-1][k] for k in ("prayer", "at", "speakers")} if tests else None,
        }

    # changing ---------------------------------------------------------------------
    def set_prayer(self, body: dict) -> dict:
        if body.get("prayer") not in PRAYERS or not isinstance(body.get("on"), bool):
            raise ApiError(400, "Unknown prayer.")
        self.store.set_muted(body["prayer"], not body["on"])
        log.info("App: %s switched %s", body["prayer"], "on" if body["on"] else "off")
        return {"ok": True}

    def name_speaker(self, body: dict) -> dict:
        name = " ".join(str(body.get("name") or "").split())[:40]
        if not re.fullmatch(r"[0-9a-f]{8}", str(body.get("id") or "")) or not name:
            raise ApiError(400, "Enter a name for the speaker.")
        self.store.set_name(body["id"], name)
        return {"ok": True}

    def ping(self, body: dict) -> dict:
        prayer = {"fajr": "fajr", "other": "dhuhr"}.get(body.get("group"))
        if not prayer:
            raise ApiError(400, "Unknown speaker group.")
        self._invoke({"prayer": prayer, "test": True, "test_sound": True, "reset_after_seconds": 10})
        return {"ok": True}

    def stop(self, body: dict) -> dict:
        self._invoke({"action": "stop"})
        return {"ok": True}

    def test_mode(self, body: dict) -> dict:
        self._invoke({"action": "arm_test", "minutes": 10} if body.get("on") is True else {"action": "disarm_test"})
        return {"ok": True}


# HTTP ---------------------------------------------------------------------------
def _reply(status: int, body: dict, cookie: str | None = None) -> dict:
    out = {"statusCode": status, "headers": {"content-type": "application/json", "cache-control": "no-store"},
           "body": json.dumps(body)}
    if cookie:
        out["cookies"] = [cookie]
    return out


def route(event: dict, app: App) -> dict:
    method, path = event["requestContext"]["http"]["method"], event.get("rawPath", "")
    headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
    try:
        if headers.get("x-azan") != "1":  # browsers can't send this cross-site without permission
            raise ApiError(403, "Not allowed.")
        body = {}
        if method == "POST":
            raw = event.get("body") or "{}"
            try:
                body = json.loads(base64.b64decode(raw) if event.get("isBase64Encoded") else raw)
            except ValueError:
                body = None
            if not isinstance(body, dict):
                raise ApiError(400, "Bad request.")
        app.refresh_auth()
        if (method, path) == ("POST", "/api/login"):
            return _reply(200, *app.login(body))

        cookies = SimpleCookie("; ".join(event.get("cookies") or []))
        if COOKIE not in cookies or not valid_session(app.auth(), cookies[COOKIE].value, app.clock()):
            raise ApiError(401, "Enter your passcode.")
        if (method, path) == ("POST", "/api/logout"):
            return _reply(200, {"ok": True}, _cookie("", 0))
        action = {("GET", "/api/state"): lambda b: app.state(), ("POST", "/api/prayer"): app.set_prayer,
                  ("POST", "/api/speaker"): app.name_speaker, ("POST", "/api/ping"): app.ping,
                  ("POST", "/api/stop"): app.stop, ("POST", "/api/test-mode"): app.test_mode}.get((method, path))
        if not action:
            raise ApiError(404, "Not found.")
        return _reply(200, action(body))
    except ApiError as err:
        return _reply(err.status, {"error": str(err)})
    except Exception:  # noqa: BLE001 - never leak details to the phone
        log.exception("App request failed: %s %s", method, path)
        return _reply(500, {"error": "Something went wrong. Try again in a minute."})


_app: App | None = None


def handler(event, context):
    global _app
    _app = _app or App.from_aws()
    return route(event, _app)
