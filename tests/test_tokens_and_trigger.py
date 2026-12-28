import json

import boto3
import pytest
from botocore.stub import Stubber

from azan import alexa_events, tokens, trigger

CREDS = tokens.ClientCredentials("amzn1.application-oa2-client.test", "super-secret-value")
NOW = 1_800_000_000


@pytest.fixture(autouse=True)
def reset_cred_cache():
    tokens._cached_creds = None
    yield
    tokens._cached_creds = None


def lwa_post(responses):
    calls = []

    def post(url, form):
        calls.append(form)
        return responses.pop(0)

    post.calls = calls
    return post


# ------------------------------------------------------------------ tokens
def test_valid_token_is_reused_without_refresh(fake_store):
    store = fake_store(tokens={"access_token": "A1", "refresh_token": "R1", "expires_at": NOW + 3600})
    post = lwa_post([])
    assert tokens.get_access_token(store, lambda: CREDS, post, now=NOW) == "A1"
    assert post.calls == []


def test_token_close_to_expiry_is_refreshed_and_saved(fake_store):
    store = fake_store(tokens={"access_token": "A1", "refresh_token": "R1", "expires_at": NOW + 120})
    post = lwa_post([(200, {"access_token": "A2", "refresh_token": "R2", "expires_in": 3600})])
    assert tokens.get_access_token(store, lambda: CREDS, post, now=NOW) == "A2"
    assert post.calls[0] == {"grant_type": "refresh_token", "refresh_token": "R1",
                             "client_id": CREDS.client_id, "client_secret": CREDS.client_secret}
    assert store.tokens == {"access_token": "A2", "refresh_token": "R2", "expires_at": NOW + 3600}


def test_refresh_keeps_old_refresh_token_if_not_rotated(fake_store):
    store = fake_store(tokens={"access_token": "A1", "refresh_token": "R1", "expires_at": NOW - 10})
    post = lwa_post([(200, {"access_token": "A2", "expires_in": 3600})])
    tokens.get_access_token(store, lambda: CREDS, post, now=NOW)
    assert store.tokens["refresh_token"] == "R1"


def test_force_refresh(fake_store):
    store = fake_store(tokens={"access_token": "A1", "refresh_token": "R1", "expires_at": NOW + 3600})
    post = lwa_post([(200, {"access_token": "A2", "refresh_token": "R1", "expires_in": 3600})])
    assert tokens.get_access_token(store, lambda: CREDS, post, now=NOW, force_refresh=True) == "A2"


def test_no_tokens_means_not_linked(fake_store):
    with pytest.raises(tokens.NotLinkedError):
        tokens.get_access_token(fake_store(), lambda: CREDS, lwa_post([]), now=NOW)


def test_refresh_failure_raises_without_leaking_secret(fake_store):
    store = fake_store(tokens={"access_token": "A1", "refresh_token": "R1", "expires_at": 0})
    post = lwa_post([(400, {"error": "invalid_grant", "error_description": "The request has an invalid grant parameter"})])
    with pytest.raises(tokens.TokenError) as exc:
        tokens.get_access_token(store, lambda: CREDS, post, now=NOW)
    assert "invalid_grant" in str(exc.value) and CREDS.client_secret not in str(exc.value)


def test_exchange_code_for_accept_grant():
    post = lwa_post([(200, {"access_token": "A", "refresh_token": "R", "expires_in": 3600})])
    assert tokens.exchange_code("GRANT", CREDS, post)["refresh_token"] == "R"
    assert post.calls[0]["grant_type"] == "authorization_code" and post.calls[0]["code"] == "GRANT"


def test_credentials_repr_hides_secret():
    assert "super-secret-value" not in repr(CREDS)


def test_credentials_loaded_from_ssm_securestring():
    ssm = boto3.client("ssm", region_name="us-east-1", aws_access_key_id="x", aws_secret_access_key="x")
    stub = Stubber(ssm)
    stub.add_response(
        "get_parameters",
        {"Parameters": [
            {"Name": "/halifax-azan/skill/client_id", "Value": "cid", "Type": "SecureString"},
            {"Name": "/halifax-azan/skill/client_secret", "Value": "csecret", "Type": "SecureString"},
        ]},
        {"Names": ["/halifax-azan/skill/client_id", "/halifax-azan/skill/client_secret"], "WithDecryption": True},
    )
    with stub:
        creds = tokens.load_skill_credentials(ssm, "/halifax-azan")
    assert (creds.client_id, creds.client_secret) == ("cid", "csecret")


def test_missing_ssm_parameters_give_clear_error():
    ssm = boto3.client("ssm", region_name="us-east-1", aws_access_key_id="x", aws_secret_access_key="x")
    stub = Stubber(ssm)
    stub.add_response("get_parameters", {"Parameters": [], "InvalidParameters": ["/halifax-azan/skill/client_id"]})
    with stub, pytest.raises(tokens.TokenError, match="deploy_skills"):
        tokens.load_skill_credentials(ssm, "/halifax-azan")


# ------------------------------------------------------------------ events
def test_change_report_shape():
    body = alexa_events.change_report("TOKEN", "DETECTED", message_id="m-1")
    ev = body["event"]
    assert ev["header"] == {"namespace": "Alexa", "name": "ChangeReport", "messageId": "m-1", "payloadVersion": "3"}
    assert ev["endpoint"] == {"scope": {"type": "BearerToken", "token": "TOKEN"}, "endpointId": "azan-trigger"}
    prop = ev["payload"]["change"]["properties"][0]
    assert (prop["namespace"], prop["name"], prop["value"]) == ("Alexa.ContactSensor", "detectionState", "DETECTED")
    assert prop["timeOfSample"].endswith("Z")
    assert ev["payload"]["change"]["cause"]["type"] == "PHYSICAL_INTERACTION"
    assert body["context"]["properties"][0]["namespace"] == "Alexa.EndpointHealth"


# ------------------------------------------------------------------ trigger
class Gateway:
    def __init__(self, statuses=None):
        self.statuses = list(statuses or [])
        self.sent = []

    def __call__(self, url, body, token):
        self.sent.append((url, body, token))
        status = self.statuses.pop(0) if self.statuses else 202
        return status, '{"type":"SKILL_DISABLED_EXCEPTION"}' if status == 403 else ""


def test_trigger_sends_detected_then_resets(fake_store, monkeypatch):
    monkeypatch.setenv("EVENT_GATEWAY_URL", "https://api.amazonalexa.com/v3/events")
    store, gw, sleeps = fake_store(), Gateway(), []
    result = trigger.run({"prayer": "fajr"}, store=store, token_getter=lambda s, force_refresh=False: "TOK",
                         post=gw, sleep=sleeps.append)
    states = [b["event"]["payload"]["change"]["properties"][0]["value"] for _, b, _ in gw.sent]
    assert states == ["DETECTED", "NOT_DETECTED"]
    assert sleeps == [30]
    assert store.sensor_history == [("fajr-trigger", "DETECTED"), ("fajr-trigger", "NOT_DETECTED")]
    assert {b["event"]["endpoint"]["endpointId"] for _, b, _ in gw.sent} == {"fajr-trigger"}
    assert store.last["prayer"] == "Fajr" and result["prayer"] == "Fajr" and result["sensor"] == "fajr-trigger"
    assert gw.sent[0][0] == "https://api.amazonalexa.com/v3/events" and gw.sent[0][2] == "TOK"


def test_trigger_custom_reset_delay(fake_store):
    sleeps = []
    trigger.run({"prayer": "Isha", "reset_after_seconds": 5}, store=fake_store(),
                token_getter=lambda s, force_refresh=False: "T", post=Gateway(), sleep=sleeps.append)
    assert sleeps == [5]


def test_trigger_unknown_prayer_defaults_to_regular_azan(fake_store):
    store = fake_store()
    trigger.run({"prayer": "sunrise"}, store=store, token_getter=lambda s, force_refresh=False: "T", post=Gateway(), sleep=lambda s: None)
    assert store.last["prayer"] == "Dhuhr"


def test_trigger_refreshes_once_on_401(fake_store):
    calls = []

    def getter(store, force_refresh=False):
        calls.append(force_refresh)
        return "NEW" if force_refresh else "OLD"

    gw = Gateway([401, 202, 202])
    trigger.run({"prayer": "Asr"}, store=fake_store(), token_getter=getter, post=gw, sleep=lambda s: None)
    assert calls == [False, True, False]
    assert [t for _, _, t in gw.sent] == ["OLD", "NEW", "OLD"]


def test_trigger_skill_disabled_clears_tokens(fake_store):
    store = fake_store(tokens={"access_token": "A", "refresh_token": "R", "expires_at": 0})
    with pytest.raises(tokens.NotLinkedError):
        trigger.run({"prayer": "Asr"}, store=store, token_getter=lambda s, force_refresh=False: "T",
                    post=Gateway([403]), sleep=lambda s: None)
    assert store.deleted


def test_trigger_other_gateway_errors_propagate(fake_store):
    with pytest.raises(alexa_events.EventGatewayError) as exc:
        trigger.run({"prayer": "Asr"}, store=fake_store(), token_getter=lambda s, force_refresh=False: "T",
                    post=Gateway([500]), sleep=lambda s: None)
    assert exc.value.status == 500


@pytest.mark.parametrize("prayer", ["Dhuhr", "Asr", "Maghrib", "Isha"])
def test_other_prayers_use_azan_trigger_sensor(fake_store, prayer):
    gw = Gateway()
    trigger.run({"prayer": prayer}, store=fake_store(), token_getter=lambda s, force_refresh=False: "T", post=gw, sleep=lambda s: None)
    assert {b["event"]["endpoint"]["endpointId"] for _, b, _ in gw.sent} == {"azan-trigger"}


def test_change_report_for_fajr_endpoint():
    assert alexa_events.change_report("T", "DETECTED", endpoint_id="fajr-trigger")["event"]["endpoint"]["endpointId"] == "fajr-trigger"


def test_trigger_records_test_sound_flag(fake_store):
    store = fake_store()
    trigger.run({"prayer": "fajr", "test_sound": True}, store=store,
                token_getter=lambda s, force_refresh=False: "T", post=Gateway(), sleep=lambda s: None)
    assert store.last["test_sound"] is True and store.last["prayer"] == "Fajr"


def test_sync_devices_sends_add_or_update_report_with_every_sensor(fake_store):
    gw = Gateway()
    result = trigger.sync_devices(store=fake_store(), token_getter=lambda s: "TOK", post=gw)
    (_, body, token), = gw.sent
    assert body["event"]["header"]["name"] == "AddOrUpdateReport" and token == "TOK"
    assert [e["endpointId"] for e in body["event"]["payload"]["endpoints"]] == ["azan-trigger", "fajr-trigger", "azan-stop"]
    assert body["event"]["payload"]["scope"] == {"type": "BearerToken", "token": "TOK"}
    assert result["synced"] == ["Azan Trigger", "Fajr Trigger", "Azan Stop"]
