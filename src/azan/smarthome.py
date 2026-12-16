"""Alexa Smart Home skill endpoint: Discovery, AcceptGrant and ReportState for one
virtual contact sensors: "Azan Trigger" and "Fajr Trigger"."""
from __future__ import annotations

import json
import logging
import uuid

from . import alexa_events, tokens
from .config import SENSORS
from .store import StateStore

log = logging.getLogger()
log.setLevel(logging.INFO)


def _header(namespace: str, name: str, correlation_token: str | None = None) -> dict:
    header = {"namespace": namespace, "name": name, "payloadVersion": "3", "messageId": str(uuid.uuid4())}
    if correlation_token:
        header["correlationToken"] = correlation_token
    return header


def error_response(error_type: str, message: str, directive: dict | None = None) -> dict:
    header = (directive or {}).get("header", {})
    event = {
        "header": _header("Alexa", "ErrorResponse", header.get("correlationToken")),
        "payload": {"type": error_type, "message": message},
    }
    endpoint_id = ((directive or {}).get("endpoint") or {}).get("endpointId")
    if endpoint_id:
        event["endpoint"] = {"endpointId": endpoint_id}
    return {"event": event}


def handle_discovery(directive: dict) -> dict:
    return {
        "event": {
            "header": _header("Alexa.Discovery", "Discover.Response"),
            "payload": {"endpoints": alexa_events.all_sensor_endpoints()},
        }
    }


def handle_accept_grant(directive: dict, store, creds_loader, post) -> dict:
    code = directive.get("payload", {}).get("grant", {}).get("code")
    if not code:
        return {"event": {"header": _header("Alexa.Authorization", "ErrorResponse"),
                          "payload": {"type": "ACCEPT_GRANT_FAILED", "message": "No grant code in directive"}}}
    try:
        fresh = tokens.exchange_code(code, creds_loader(), post=post)
        store.put_tokens(fresh["access_token"], fresh["refresh_token"], fresh.get("expires_in", 3600))
    except Exception as err:  # noqa: BLE001 - report any failure back to Alexa
        log.error("AcceptGrant failed: %s", err)
        return {"event": {"header": _header("Alexa.Authorization", "ErrorResponse"),
                          "payload": {"type": "ACCEPT_GRANT_FAILED", "message": "Failed to exchange grant code"}}}
    log.info("AcceptGrant succeeded; tokens stored")
    return {"event": {"header": _header("Alexa.Authorization", "AcceptGrant.Response"), "payload": {}}}


def handle_report_state(directive: dict, store) -> dict:
    endpoint = directive.get("endpoint", {})
    endpoint_id = endpoint.get("endpointId")
    if endpoint_id not in SENSORS:
        return error_response("NO_SUCH_ENDPOINT", "Unknown endpoint", directive)
    state = store.get_sensor_state(endpoint_id)
    return {
        "event": {
            "header": _header("Alexa", "StateReport", directive.get("header", {}).get("correlationToken")),
            "endpoint": {"scope": endpoint.get("scope"), "endpointId": endpoint_id},
            "payload": {},
        },
        "context": {"properties": [alexa_events.detection_property(state), alexa_events.connectivity_property()]},
    }


def route(event: dict, store=None, creds_loader=tokens.load_skill_credentials, post=tokens._default_post) -> dict:
    directive = event.get("directive") or {}
    header = directive.get("header", {})
    namespace, name = header.get("namespace"), header.get("name")

    if namespace == "Alexa.Discovery" and name == "Discover":
        return handle_discovery(directive)
    if namespace == "Alexa.Authorization" and name == "AcceptGrant":
        return handle_accept_grant(directive, store or StateStore(), creds_loader, post)
    if namespace == "Alexa" and name == "ReportState":
        return handle_report_state(directive, store or StateStore())
    return error_response("INVALID_DIRECTIVE", f"Unsupported directive {namespace}.{name}", directive)


def _redact(event: dict) -> str:
    text = json.dumps(event)
    for path in (("directive", "payload", "grant", "code"), ("directive", "payload", "grantee", "token"),
                 ("directive", "endpoint", "scope", "token"), ("directive", "payload", "scope", "token")):
        node = event
        for key in path[:-1]:
            node = node.get(key, {}) if isinstance(node, dict) else {}
        if isinstance(node, dict) and node.get(path[-1]):
            text = text.replace(node[path[-1]], "***")
    return text


def handler(event, context):
    log.info("Directive: %s", _redact(event))
    response = route(event)
    log.info("Response: %s", response["event"]["header"]["name"])
    return response
