"""Custom skill "halifax azan": plays the azan MP3 through the AudioPlayer interface.

Which recording to play is decided in this order:
  1. the {prayer} slot ("ask halifax azan to play fajr azan")
  2. a "prayer" session attribute
  3. the prayer the trigger Lambda fired in the last 15 minutes (so a single
     routine, "ask halifax azan to play azan", plays fajr.mp3 at Fajr)
  4. otherwise the regular azan
"""
from __future__ import annotations

import json
import logging
import os
import time

from .config import PRAYERS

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


def choose_prayer(event: dict, store=None, now: float | None = None) -> str | None:
    request = event.get("request", {})
    prayer = slot_prayer(request) or normalise_prayer((event.get("session") or {}).get("attributes", {}).get("prayer"))
    if prayer:
        return prayer
    try:
        if store is None:
            from .store import StateStore

            store = StateStore()
        last = store.last_trigger()
    except Exception as err:  # noqa: BLE001 - never fail playback because of state lookup
        log.warning("Could not read last trigger: %s", err)
        last = None
    now = now if now is not None else time.time()
    if last and now - int(last.get("at", 0)) <= RECENT_TRIGGER_SECONDS:
        return normalise_prayer(last.get("prayer"))
    return None


def audio_url(prayer: str | None) -> str:
    base = os.environ["AUDIO_BASE_URL"].rstrip("/")
    filename = os.environ.get("FAJR_FILE", "fajr.mp3") if prayer == "Fajr" else os.environ.get("AZAN_FILE", "azan.mp3")
    return f"{base}/{filename}"


def _response(directives: list | None = None, speech: str | None = None, end_session: bool | None = True) -> dict:
    response: dict = {}
    if speech:
        response["outputSpeech"] = {"type": "PlainText", "text": speech}
    if directives:
        response["directives"] = directives
    if end_session is not None:
        response["shouldEndSession"] = end_session
    return {"version": "1.0", "response": response}


def play(prayer: str | None, offset_ms: int = 0) -> dict:
    token = f"azan:{(prayer or 'azan').lower()}:{int(time.time())}"
    return _response([{
        "type": "AudioPlayer.Play",
        "playBehavior": "REPLACE_ALL",
        "audioItem": {
            "stream": {"url": audio_url(prayer), "token": token, "offsetInMilliseconds": offset_ms},
            "metadata": {"title": f"{prayer} azan" if prayer else "Azan", "subtitle": "Halifax Azan"},
        },
    }])


def stop() -> dict:
    return _response([{"type": "AudioPlayer.Stop"}])


def _prayer_from_token(token: str | None) -> str | None:
    parts = (token or "").split(":")
    return normalise_prayer(parts[1]) if len(parts) >= 2 else None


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
        return play(choose_prayer(event, store))

    if rtype == "IntentRequest":
        if intent == "AMAZON.ResumeIntent":
            return play(_prayer_from_token(player.get("token")), int(player.get("offsetInMilliseconds") or 0))
        if intent == "AMAZON.StartOverIntent":
            return play(_prayer_from_token(player.get("token")))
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
    log.info("Request: %s %s", request.get("type"), (request.get("intent") or {}).get("name", ""))
    return route(event)
