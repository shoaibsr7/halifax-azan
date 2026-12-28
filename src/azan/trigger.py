"""Prayer-time target: flip the virtual contact sensor to DETECTED, then reset it.

Invoked by the one-time EventBridge schedules (input: {"prayer": "Fajr", ...})
and by scripts/test_now.py.
"""
from __future__ import annotations

import json
import logging
import os
import time
from datetime import datetime

from . import alexa_events, tokens
from .app_store import is_muted
from .config import PRAYERS, STOP_ENDPOINT_ID, endpoint_for_prayer
from .store import StateStore

log = logging.getLogger()
log.setLevel(logging.INFO)


def _send_with_retry(store, state: str, url: str, token_getter, post, endpoint_id: str) -> None:
    token = token_getter(store)
    body = alexa_events.change_report(token, state, endpoint_id=endpoint_id)
    try:
        alexa_events.send_event(body, token, url=url, post=post)
    except alexa_events.EventGatewayError as err:
        if err.status == 401:
            # Token revoked or expired early: refresh once and retry.
            token = token_getter(store, force_refresh=True)
            alexa_events.send_event(alexa_events.change_report(token, state, endpoint_id=endpoint_id), token, url=url, post=post)
        elif err.status == 403 and "SKILL_DISABLED" in err.body:
            store.delete_tokens()
            raise tokens.NotLinkedError("The smart home skill was disabled in the Alexa app; re-enable and link it.") from err
        else:
            raise


def sync_devices(store=None, token_getter=None, post=alexa_events._default_post) -> dict:
    """Push an AddOrUpdateReport so Alexa learns about every sensor (e.g. a newly added one)."""
    store = store or StateStore()
    token = (token_getter or tokens.get_access_token)(store)
    url = os.environ.get("EVENT_GATEWAY_URL", alexa_events.DEFAULT_EVENT_GATEWAY)
    alexa_events.send_event(alexa_events.add_or_update_report(token), token, url=url, post=post)
    return {"synced": [e["friendlyName"] for e in alexa_events.all_sensor_endpoints()]}


def stopped_early(event: dict, store) -> bool:
    """Stop was pressed after the prayer's minute began but before this run started."""
    if not event.get("scheduled_for"):
        return False
    try:
        stopped_at = (store.last_trigger() or {}).get("stopped_at") or 0
        return stopped_at >= datetime.fromisoformat(event["scheduled_for"]).timestamp()
    except Exception as err:  # noqa: BLE001 - when in doubt, play the azan
        log.warning("Could not check for an early stop, playing: %s", err)
        return False


def stop(store=None, token_getter=None, post=alexa_events._default_post, sleep=time.sleep) -> dict:
    """Open the "Azan Stop" sensor, whose routines interrupt each speaker."""
    store = store or StateStore()
    token_getter = token_getter or tokens.get_access_token
    url = os.environ.get("EVENT_GATEWAY_URL", alexa_events.DEFAULT_EVENT_GATEWAY)
    store.mark_stopped()
    _send_with_retry(store, alexa_events.DETECTED, url, token_getter, post, STOP_ENDPOINT_ID)
    log.info("Stop sent to the speakers")
    sleep(5)  # close again soon, so a second press works
    _send_with_retry(store, alexa_events.NOT_DETECTED, url, token_getter, post, STOP_ENDPOINT_ID)
    return {"stopped": True}


def run(event: dict, store=None, token_getter=None, post=alexa_events._default_post, sleep=time.sleep, muted=is_muted) -> dict:
    prayer = str(event.get("prayer") or "Dhuhr").capitalize()
    if prayer not in PRAYERS:
        prayer = "Dhuhr"
    # Only real, scheduled prayers can be switched off; tests always go through.
    if event.get("scheduled_for") and muted(prayer):
        log.info("Skipped %s: switched off in the app", prayer)
        return {"prayer": prayer, "skipped": True}
    store = store or StateStore()
    if stopped_early(event, store):
        log.info("Skipped %s: stopped in the app", prayer)
        return {"prayer": prayer, "skipped": True}
    token_getter = token_getter or tokens.get_access_token
    url = os.environ.get("EVENT_GATEWAY_URL", alexa_events.DEFAULT_EVENT_GATEWAY)
    delay = int(event.get("reset_after_seconds", os.environ.get("RESET_DELAY_SECONDS", 30)))

    # Record first, so the custom skill knows which audio to play when the routine fires.
    # test_sound=True makes the custom skill play the short test ping instead of the adhan.
    store.record_trigger(prayer, test_sound=bool(event.get("test_sound")))

    endpoint_id = endpoint_for_prayer(prayer)
    _send_with_retry(store, alexa_events.DETECTED, url, token_getter, post, endpoint_id)
    store.set_sensor_state(alexa_events.DETECTED, endpoint_id=endpoint_id)
    log.info("Sent DETECTED on %s for %s", endpoint_id, prayer)

    sleep(delay)

    _send_with_retry(store, alexa_events.NOT_DETECTED, url, token_getter, post, endpoint_id)
    store.set_sensor_state(alexa_events.NOT_DETECTED, endpoint_id=endpoint_id)
    log.info("Sent NOT_DETECTED after %ss", delay)
    return {"prayer": prayer, "sensor": endpoint_id, "reset_after_seconds": delay, "test": bool(event.get("test")), "test_sound": bool(event.get("test_sound"))}


def handler(event, context):
    log.info("Trigger event: %s", json.dumps(event))
    event = event if isinstance(event, dict) else {}
    if event.get("action") == "sync_devices":
        return sync_devices()
    if event.get("action") == "stop":
        return stop()
    if event.get("action") == "arm_test":
        minutes = max(1, min(int(event.get("minutes", 10)), 60))
        until = StateStore().arm_test(minutes)
        return {"test_mode_minutes": minutes, "until_epoch": until}
    if event.get("action") == "disarm_test":
        StateStore().record_trigger("Dhuhr", now=0)  # stale marker: test mode off
        return {"test_mode": "off"}
    return run(event)
