"""Build Alexa Smart Home (payload v3) messages and send events to the Event Gateway."""
from __future__ import annotations

import json
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone
from typing import Callable

from .config import SENSOR_ENDPOINT_ID, SENSOR_FRIENDLY_NAME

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


def sensor_endpoint() -> dict:
    """The single virtual device returned by Discovery."""
    return {
        "endpointId": SENSOR_ENDPOINT_ID,
        "manufacturerName": "Halifax Azan",
        "friendlyName": SENSOR_FRIENDLY_NAME,
        "description": "Virtual sensor that triggers at the five daily prayer times",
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


def change_report(access_token: str, state: str, now: datetime | None = None, message_id: str | None = None) -> dict:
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
                "endpointId": SENSOR_ENDPOINT_ID,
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
