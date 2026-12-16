"""Login with Amazon (LWA) token handling for the Alexa Event Gateway.

The smart home skill's *Alexa Skill Messaging* client ID/secret (shown on the
skill's Permissions page) live in SSM Parameter Store as SecureStrings:

    /halifax-azan/skill/client_id
    /halifax-azan/skill/client_secret

They are only ever read at runtime and never logged.
"""
from __future__ import annotations

import json
import logging
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Callable

log = logging.getLogger(__name__)

LWA_TOKEN_URL = "https://api.amazon.com/auth/o2/token"
REFRESH_MARGIN_SECONDS = 300  # refresh if the token expires within 5 minutes


class TokenError(RuntimeError):
    pass


class NotLinkedError(TokenError):
    """No tokens stored: the smart home skill has not been enabled/linked yet."""


@dataclass(frozen=True)
class ClientCredentials:
    client_id: str
    client_secret: str

    def __repr__(self) -> str:  # never leak the secret into logs
        return f"ClientCredentials(client_id={self.client_id[:12]}..., client_secret=***)"


_cached_creds: ClientCredentials | None = None


def load_skill_credentials(ssm=None, prefix: str | None = None) -> ClientCredentials:
    global _cached_creds
    if _cached_creds is not None:
        return _cached_creds
    prefix = (prefix or os.environ.get("SSM_PREFIX", "/halifax-azan")).rstrip("/")
    if ssm is None:
        import boto3

        ssm = boto3.client("ssm")
    names = [f"{prefix}/skill/client_id", f"{prefix}/skill/client_secret"]
    resp = ssm.get_parameters(Names=names, WithDecryption=True)
    values = {p["Name"]: p["Value"] for p in resp.get("Parameters", [])}
    missing = [n for n in names if n not in values]
    if missing:
        raise TokenError(f"Missing SSM parameters {missing}. Run scripts/deploy_skills.py (see SETUP.md).")
    _cached_creds = ClientCredentials(values[names[0]], values[names[1]])
    return _cached_creds


def _default_post(url: str, form: dict) -> tuple[int, dict]:
    body = urllib.parse.urlencode(form).encode()
    req = urllib.request.Request(
        url, data=body, method="POST",
        headers={"Content-Type": "application/x-www-form-urlencoded;charset=UTF-8"},
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:  # noqa: S310 - fixed https URL
            return resp.status, json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as err:
        try:
            payload = json.loads(err.read() or b"{}")
        except json.JSONDecodeError:
            payload = {}
        return err.code, payload


def _token_request(form: dict, post: Callable) -> dict:
    status, payload = post(LWA_TOKEN_URL, form)
    if status != 200 or "access_token" not in payload:
        # payload holds error / error_description only; no secrets
        raise TokenError(f"LWA token request failed ({status}): {payload.get('error')}: {payload.get('error_description')}")
    return payload


def exchange_code(code: str, creds: ClientCredentials, post: Callable = _default_post) -> dict:
    """AcceptGrant: exchange the grant code for access + refresh tokens."""
    return _token_request(
        {"grant_type": "authorization_code", "code": code, "client_id": creds.client_id, "client_secret": creds.client_secret},
        post,
    )


def refresh_tokens(refresh_token: str, creds: ClientCredentials, post: Callable = _default_post) -> dict:
    return _token_request(
        {"grant_type": "refresh_token", "refresh_token": refresh_token, "client_id": creds.client_id, "client_secret": creds.client_secret},
        post,
    )


def get_access_token(
    store,
    creds_loader: Callable[[], ClientCredentials] = load_skill_credentials,
    post: Callable = _default_post,
    now: float | None = None,
    force_refresh: bool = False,
) -> str:
    """Return a valid access token, refreshing (and persisting) it first if needed."""
    now = now if now is not None else time.time()
    tokens = store.get_tokens()
    if not tokens or not tokens.get("refresh_token"):
        raise NotLinkedError("No Alexa tokens stored. Enable the 'Halifax Azan Trigger' skill in the Alexa app and link it.")

    if not force_refresh and tokens.get("expires_at", 0) - REFRESH_MARGIN_SECONDS > now:
        return tokens["access_token"]

    log.info("Refreshing Alexa access token (expires_at=%s, forced=%s)", tokens.get("expires_at"), force_refresh)
    fresh = refresh_tokens(tokens["refresh_token"], creds_loader(), post)
    # LWA may rotate the refresh token; keep the old one if it does not.
    store.put_tokens(fresh["access_token"], fresh.get("refresh_token") or tokens["refresh_token"], fresh.get("expires_in", 3600), now=now)
    return fresh["access_token"]
