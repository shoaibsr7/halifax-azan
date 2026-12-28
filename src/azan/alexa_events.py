"""Build Alexa Smart Home (payload v3) messages and send events to the Event Gateway."""
from __future__ import annotations

import json
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone
from typing import Callable

from .config import FAJR_ENDPOINT_ID, SENSOR_ENDPOINT_ID, SENSORS, STOP_ENDPOINT_ID

DEFAULT_EVENT_GATEWAY = "https://api.amazonalexa.com/v3/events"  # North America
DETECTED, NOT_DETECTED = "DETECTED", "NOT_DETECTED"


class EventGatewayError(RuntimeError):
    def __init__(self, status: int, body: str):
        super().__init__(f"Alexa Event Gateway returned {status}: {body[:300]}")
        self.status = status
        self.body = body


def iso_now(now: datetime | None = None) -> str:
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    return now.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def detection_property(state: str, now: datetime | None = None) -> dict:
    return {
        "namespace": "Alexa.ContactSensor",
        "name": "detectionState",
        "value": state,
        "timeOfSample": iso_now(now),
        "uncertaintyInMilliseconds": 0,
    }


def connectivity_property(now: datetime | None = None) -> dict:
    return {
        "namespace": "Alexa.EndpointHealth",
        "name": "connectivity",
        "value": {"value": "OK"},
        "timeOfSample": iso_now(now),
        "uncertaintyInMilliseconds": 0,
    }


def sensor_endpoint(endpoint_id: str = SENSOR_ENDPOINT_ID) -> dict:
    """One virtual contact sensor returned by Discovery."""
    which = {FAJR_ENDPOINT_ID: "at Fajr", STOP_ENDPOINT_ID: "when you stop the azan in the app"}.get(
        endpoint_id, "at Dhuhr, Asr, Maghrib and Isha")
    return {
        "endpointId": endpoint_id,
        "manufacturerName": "Halifax Azan",
        "friendlyName": SENSORS[endpoint_id],
        "description": f"Virtual sensor that opens {which}",
        "displayCategories": ["CONTACT_SENSOR"],
        "additionalAttributes": {"manufacturer": "Halifax Azan", "model": "Virtual Azan Trigger", "softwareVersion": "1.0"},
        "capabilities": [
            {
                "type": "AlexaInterface",
                "interface": "Alexa.ContactSensor",
                "version": "3",
                "properties": {"supported": [{"name": "detectionState"}], "proactivelyReported": True, "retrievable": True},
            },
            {
                "type": "AlexaInterface",
                "interface": "Alexa.EndpointHealth",
                "version": "3",
                "properties": {"supported": [{"name": "connectivity"}], "proactivelyReported": True, "retrievable": True},
            },
            {"type": "AlexaInterface", "interface": "Alexa", "version": "3"},
        ],
    }


def all_sensor_endpoints() -> list[dict]:
    return [sensor_endpoint(eid) for eid in SENSORS]


def change_report(access_token: str, state: str, now: datetime | None = None, message_id: str | None = None,
                  endpoint_id: str = SENSOR_ENDPOINT_ID) -> dict:
    return {
        "event": {
            "header": {
                "namespace": "Alexa",
                "name": "ChangeReport",
                "messageId": message_id or str(uuid.uuid4()),
                "payloadVersion": "3",
            },
            "endpoint": {
                "scope": {"type": "BearerToken", "token": access_token},
                "endpointId": endpoint_id,
            },
            "payload": {
                "change": {
                    "cause": {"type": "PHYSICAL_INTERACTION"},
                    "properties": [detection_property(state, now)],
                }
            },
        },
        "context": {"properties": [connectivity_property(now)]},
    }


def add_or_update_report(access_token: str, message_id: str | None = None) -> dict:
    """Proactively tell Alexa about all sensors (adds new ones without rediscovery)."""
    return {
        "event": {
            "header": {"namespace": "Alexa.Discovery", "name": "AddOrUpdateReport",
                       "payloadVersion": "3", "messageId": message_id or str(uuid.uuid4())},
            "payload": {"endpoints": all_sensor_endpoints(),
                        "scope": {"type": "BearerToken", "token": access_token}},
        }
    }


def _default_post(url: str, body: dict, token: str) -> tuple[int, str]:
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode(),
        method="POST",
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:  # noqa: S310 - fixed https URL
            return resp.status, resp.read().decode(errors="replace")
    except urllib.error.HTTPError as err:
        return err.code, err.read().decode(errors="replace")


def send_event(body: dict, token: str, url: str = DEFAULT_EVENT_GATEWAY, post: Callable = _default_post) -> int:
    status, text = post(url, body, token)
    if status != 202:
        raise EventGatewayError(status, text)
    return status
