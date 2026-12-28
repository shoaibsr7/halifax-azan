"""Custom skill "halifax azan": plays the azan MP3 through the AudioPlayer interface.

Which recording to play is decided in this order:
  1. the {prayer} slot ("ask halifax azan to play fajr azan")
  2. a "prayer" session attribute
  3. the prayer the trigger Lambda fired in the last 15 minutes (so a single
     routine, "ask halifax azan to play azan", plays fajr.mp3 at Fajr)
  4. otherwise a regular azan

Fajr plays fajr.mp3; the other four prayers rotate through AZAN_FILES
(azan1.mp3, azan2.mp3 by default).
"""
from __future__ import annotations

import json
import logging
import os
import time
from datetime import date, datetime
from zoneinfo import ZoneInfo

from .config import PRAYERS

try:  # load boto3 during Lambda init, not inside the 8-second Alexa response window
    import boto3
    from botocore.config import Config
except ImportError:  # pragma: no cover - boto3 is always present in Lambda
    boto3 = None

log = logging.getLogger()
log.setLevel(logging.INFO)

RECENT_TRIGGER_SECONDS = 15 * 60
_SLOT_SYNONYMS = {"fajer": "Fajr", "fajar": "Fajr", "subh": "Fajr", "zuhr": "Dhuhr", "duhr": "Dhuhr",
                  "thuhr": "Dhuhr", "asar": "Asr", "magrib": "Maghrib", "esha": "Isha", "ishaa": "Isha"}


def normalise_prayer(value: str | None) -> str | None:
    if not value:
        return None
    v = value.strip().lower().replace(" prayer", "").replace(" azan", "")
    for p in PRAYERS:
        if v == p.lower():
            return p
    return _SLOT_SYNONYMS.get(v)


def slot_prayer(request: dict) -> str | None:
    slot = (request.get("intent") or {}).get("slots", {}).get("prayer") or {}
    # Prefer the entity-resolved canonical value when available.
    for res in ((slot.get("resolutions") or {}).get("resolutionsPerAuthority") or []):
        if (res.get("status") or {}).get("code") == "ER_SUCCESS_MATCH" and res.get("values"):
            return normalise_prayer(res["values"][0]["value"]["name"])
    return normalise_prayer(slot.get("value"))


TEST_WINDOW_SECONDS = 120


def just_stopped(last: dict | None, now: float | None = None) -> bool:
    """Stop was pressed while speakers were still asking for the azan. Asking again a minute later works."""
    now = now or time.time()
    return bool(last and (last.get("stopped_at") or 0) >= last.get("at", 0) and 0 <= now - last["stopped_at"] < 60)


def _safe_last_trigger(store):
    try:
        return (store or _default_store()).last_trigger()
    except Exception as err:  # noqa: BLE001 - never fail playback because of state lookup
        log.warning("Could not read last trigger: %s", err)
        return None


def is_speaker_test(last: dict | None, now: float | None = None) -> bool:
    """True right after scripts/test_now.py fired a sensor in test-sound mode."""
    now = now if now is not None else time.time()
    if not (last and last.get("test_sound")):
        return False
    until = int(last.get("test_until") or int(last.get("at", 0)) + TEST_WINDOW_SECONDS)
    return now <= until


def play_test_sound() -> dict:
    # Short ping via SSML: works on every speaker (Echo and Sonos).
    url = audio_url(os.environ.get("TEST_FILE", "test.mp3"))
    return {"version": "1.0", "response": {
        "outputSpeech": {"type": "SSML", "ssml": f'<speak><audio src="{url}"/></speak>'},
        "shouldEndSession": True,
    }}


def choose_prayer(event: dict, store=None, now: float | None = None, last: dict | None = None) -> str | None:
    request = event.get("request", {})
    prayer = slot_prayer(request) or normalise_prayer((event.get("session") or {}).get("attributes", {}).get("prayer"))
    if prayer:
        return prayer
    if last is None:
        last = _safe_last_trigger(store)
    now = now if now is not None else time.time()
    if last and now - int(last.get("at", 0)) <= RECENT_TRIGGER_SECONDS:
        return normalise_prayer(last.get("prayer"))
    return None


def regular_files() -> list[str]:
    files = [f.strip() for f in os.environ.get("AZAN_FILES", os.environ.get("AZAN_FILE", "azan.mp3")).split(",")]
    return [f for f in files if f] or ["azan.mp3"]


def choose_file(prayer: str | None, day: date | None = None) -> str:
    """fajr.mp3 for Fajr; otherwise rotate through AZAN_FILES.

    The index is (day + prayer position) so consecutive prayers alternate and the
    pattern shifts each day: with two recordings, each one gets every prayer
    slot equally often.
    """
    if prayer == "Fajr":
        return os.environ.get("FAJR_FILE", "fajr.mp3")
    files = regular_files()
    day = day or datetime.now(ZoneInfo(os.environ.get("AZAN_TIMEZONE", "America/Halifax"))).date()
    position = PRAYERS.index(prayer) if prayer in PRAYERS else 0
    return files[(day.toordinal() + position) % len(files)]


_store = None


def _default_store():
    """A StateStore with tight timeouts: a slow lookup falls back to a regular azan."""
    global _store
    if _store is None:
        from .store import StateStore

        cfg = Config(connect_timeout=2, read_timeout=2, retries={"max_attempts": 1})
        _store = StateStore(table=boto3.resource("dynamodb", config=cfg).Table(os.environ["STATE_TABLE"]))
    return _store


if boto3 is not None and os.environ.get("AWS_LAMBDA_FUNCTION_NAME") and os.environ.get("STATE_TABLE"):
    _default_store()  # warm the client at init time


def audio_url(filename: str) -> str:
    return f"{os.environ['AUDIO_BASE_URL'].rstrip('/')}/{filename}"


def _response(directives: list | None = None, speech: str | None = None, end_session: bool | None = True) -> dict:
    response: dict = {}
    if speech:
        response["outputSpeech"] = {"type": "PlainText", "text": speech}
    if directives:
        response["directives"] = directives
    if end_session is not None:
        response["shouldEndSession"] = end_session
    return {"version": "1.0", "response": response}


SSML_MAX_SECONDS = 240  # Alexa limit for <audio> in one response


def play(prayer: str | None, offset_ms: int = 0, filename: str | None = None) -> dict:
    filename = filename or choose_file(prayer)
    mode = os.environ.get("FAJR_AUDIO_MODE" if prayer == "Fajr" else "AUDIO_MODE", "") \
        or os.environ.get("AUDIO_MODE", "audioplayer")
    if mode.lower() == "ssml":
        # Plays through Alexa's own speech channel: works on devices whose
        # AudioPlayer support is unreliable (e.g. Sonos with Alexa built in).
        # Files must be <= 240 s, MP3, 48 kbps, 24 kHz.
        return {"version": "1.0", "response": {
            "outputSpeech": {"type": "SSML", "ssml": f'<speak><audio src="{audio_url(filename)}"/></speak>'},
            "shouldEndSession": True,
        }}
    token = f"azan:{(prayer or 'azan').lower()}:{filename}:{int(time.time())}"
    return _response([{
        "type": "AudioPlayer.Play",
        "playBehavior": "REPLACE_ALL",
        "audioItem": {
            "stream": {"url": audio_url(filename), "token": token, "offsetInMilliseconds": offset_ms},
            "metadata": {"title": f"{prayer} azan" if prayer else "Azan", "subtitle": "Halifax Azan"},
        },
    }])


def stop() -> dict:
    return _response([{"type": "AudioPlayer.Stop"}])


def _from_token(token: str | None) -> tuple[str | None, str | None]:
    """Token format: azan:<prayer>:<file>:<timestamp> -> (prayer, file)."""
    parts = (token or "").split(":")
    prayer = normalise_prayer(parts[1]) if len(parts) >= 2 else None
    filename = parts[2] if len(parts) >= 4 and parts[2].endswith(".mp3") else None
    return prayer, filename


def route(event: dict, store=None) -> dict:
    expected = os.environ.get("SKILL_ID")
    app_id = (((event.get("context") or {}).get("System") or {}).get("application") or {}).get("applicationId") \
        or ((event.get("session") or {}).get("application") or {}).get("applicationId")
    if expected and app_id != expected:
        raise PermissionError("Request is not from the configured Halifax Azan skill")

    request = event.get("request", {})
    rtype = request.get("type", "")
    intent = (request.get("intent") or {}).get("name", "")
    player = (event.get("context") or {}).get("AudioPlayer") or {}

    if rtype == "LaunchRequest" or (rtype == "IntentRequest" and intent == "PlayAzanIntent") \
            or rtype == "PlaybackController.PlayCommandIssued":
        last = _safe_last_trigger(store)
        if just_stopped(last):
            return stop()
        if is_speaker_test(last):
            return play_test_sound()
        return play(choose_prayer(event, store, last=last))

    if rtype == "IntentRequest":
        if intent == "AMAZON.ResumeIntent":
            prayer, filename = _from_token(player.get("token"))
            return play(prayer, int(player.get("offsetInMilliseconds") or 0), filename)
        if intent == "AMAZON.StartOverIntent":
            prayer, filename = _from_token(player.get("token"))
            return play(prayer, 0, filename)
        if intent in ("AMAZON.PauseIntent", "AMAZON.StopIntent", "AMAZON.CancelIntent"):
            return stop()
        if intent == "AMAZON.HelpIntent":
            return _response(speech="Say: ask halifax azan to play azan, or play fajr azan.", end_session=False)
        # Next/Previous/Loop/Shuffle/Fallback: nothing to do for a single recording.
        return _response(speech="Sorry, I can only play the azan.", end_session=True)

    if rtype == "PlaybackController.PauseCommandIssued":
        return stop()
    if rtype == "AudioPlayer.PlaybackFailed":
        log.error("Playback failed: %s", json.dumps(request.get("error")))
    if rtype == "System.ExceptionEncountered":
        log.error("Alexa reported an exception: %s", json.dumps(request.get("error")))
    # AudioPlayer.* progress events, SessionEndedRequest, other PlaybackController
    # events: respond with no speech (speech is not allowed for these).
    return {"version": "1.0", "response": {}}


def handler(event, context):
    request = event.get("request", {})
    system = (event.get("context") or {}).get("System") or {}
    log.info("Request: %s %s", request.get("type"), (request.get("intent") or {}).get("name", ""))
    import hashlib
    device_tag = hashlib.sha256(((system.get("device") or {}).get("deviceId") or "").encode()).hexdigest()[:8]
    if (request.get("intent") or {}).get("name") in ("AMAZON.StopIntent", "AMAZON.CancelIntent"):
        log.info("Stop request from %s", device_tag)  # worded differently: app_history counts "Device ..." lines as plays
        return route(event)
    log.info("Device %s interfaces: %s | locale=%s | error=%s", device_tag,
             json.dumps(sorted(((system.get("device") or {}).get("supportedInterfaces") or {}).keys())),
             request.get("locale"), json.dumps(request.get("error") or request.get("cause")))
    response = route(event)
    log.info("Response: %s", json.dumps(response)[:600])
    return response
