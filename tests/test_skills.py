import time

import boto3
import pytest
from botocore.stub import Stubber

from azan import skill, smarthome, tokens
from azan.store import StateStore

CREDS = tokens.ClientCredentials("cid", "csecret")
REGULAR = ("https://d123.cloudfront.net/azan1.mp3", "https://d123.cloudfront.net/azan2.mp3")


def directive(namespace, name, payload=None, endpoint=None):
    d = {"header": {"namespace": namespace, "name": name, "payloadVersion": "3", "messageId": "m", "correlationToken": "corr"},
         "payload": payload or {}}
    if endpoint:
        d["endpoint"] = endpoint
    return {"directive": d}


# ------------------------------------------------------------------ smart home
def test_discovery_returns_all_sensors():
    resp = smarthome.route(directive("Alexa.Discovery", "Discover", {"scope": {"type": "BearerToken", "token": "t"}}))
    ev = resp["event"]
    assert ev["header"]["name"] == "Discover.Response"
    endpoints = {e["endpointId"]: e for e in ev["payload"]["endpoints"]}
    assert {k: e["friendlyName"] for k, e in endpoints.items()} == {"azan-trigger": "Azan Trigger", "fajr-trigger": "Fajr Trigger",
                                                                    "azan-stop": "Azan Stop"}
    for endpoint in endpoints.values():
        assert endpoint["displayCategories"] == ["CONTACT_SENSOR"]
        cs = next(c for c in endpoint["capabilities"] if c["interface"] == "Alexa.ContactSensor")
        assert cs["properties"]["proactivelyReported"] is True and cs["properties"]["retrievable"] is True


def test_report_state_for_fajr_sensor(fake_store):
    store = fake_store()
    store.sensors["fajr-trigger"] = "DETECTED"
    resp = smarthome.route(directive("Alexa", "ReportState", endpoint={"endpointId": "fajr-trigger"}), store=store)
    assert resp["event"]["endpoint"]["endpointId"] == "fajr-trigger"
    assert resp["context"]["properties"][0]["value"] == "DETECTED"


def test_accept_grant_exchanges_code_and_stores_tokens(fake_store):
    store = fake_store()
    seen = []

    def post(url, form):
        seen.append(form)
        return 200, {"access_token": "A", "refresh_token": "R", "expires_in": 3600}

    resp = smarthome.route(directive("Alexa.Authorization", "AcceptGrant",
                                     {"grant": {"type": "OAuth2.AuthorizationCode", "code": "CODE"},
                                      "grantee": {"type": "BearerToken", "token": "user"}}),
                           store=store, creds_loader=lambda: CREDS, post=post)
    assert resp["event"]["header"]["name"] == "AcceptGrant.Response"
    assert store.tokens["refresh_token"] == "R"
    assert seen[0]["code"] == "CODE" and seen[0]["client_id"] == "cid"


def test_accept_grant_failure_reports_error(fake_store):
    resp = smarthome.route(directive("Alexa.Authorization", "AcceptGrant", {"grant": {"code": "BAD"}}),
                           store=fake_store(), creds_loader=lambda: CREDS,
                           post=lambda url, form: (400, {"error": "invalid_grant"}))
    assert resp["event"]["header"]["name"] == "ErrorResponse"
    assert resp["event"]["payload"]["type"] == "ACCEPT_GRANT_FAILED"


def test_report_state_returns_current_detection_state(fake_store):
    store = fake_store()
    store.sensor = "DETECTED"
    resp = smarthome.route(directive("Alexa", "ReportState", endpoint={"endpointId": "azan-trigger", "scope": {"type": "BearerToken", "token": "t"}}),
                           store=store)
    assert resp["event"]["header"]["name"] == "StateReport"
    assert resp["event"]["header"]["correlationToken"] == "corr"
    props = {p["name"]: p["value"] for p in resp["context"]["properties"]}
    assert props == {"detectionState": "DETECTED", "connectivity": {"value": "OK"}}


def test_report_state_unknown_endpoint(fake_store):
    resp = smarthome.route(directive("Alexa", "ReportState", endpoint={"endpointId": "nope"}), store=fake_store())
    assert resp["event"]["payload"]["type"] == "NO_SUCH_ENDPOINT"


def test_unsupported_directive():
    resp = smarthome.route(directive("Alexa.PowerController", "TurnOn"))
    assert resp["event"]["payload"]["type"] == "INVALID_DIRECTIVE"


def test_redaction_hides_grant_code_and_tokens():
    ev = directive("Alexa.Authorization", "AcceptGrant", {"grant": {"code": "SECRETCODE"}, "grantee": {"token": "USERTOKEN"}})
    text = smarthome._redact(ev)
    assert "SECRETCODE" not in text and "USERTOKEN" not in text


# ------------------------------------------------------------------ custom skill
@pytest.fixture
def audio_env(monkeypatch):
    monkeypatch.setenv("AUDIO_BASE_URL", "https://d123.cloudfront.net")
    monkeypatch.setenv("AZAN_FILES", "azan1.mp3,azan2.mp3")
    monkeypatch.delenv("SKILL_ID", raising=False)


def intent_request(name, slot_value=None, attributes=None, app_id="amzn1.ask.skill.test"):
    intent = {"name": name}
    if slot_value is not None:
        intent["slots"] = {"prayer": {"name": "prayer", "value": slot_value}}
    return {
        "session": {"attributes": attributes or {}, "application": {"applicationId": app_id}},
        "context": {"System": {"application": {"applicationId": app_id}}},
        "request": {"type": "IntentRequest", "intent": intent},
    }


def played_url(resp):
    (d,) = resp["response"]["directives"]
    assert d["type"] == "AudioPlayer.Play" and d["playBehavior"] == "REPLACE_ALL"
    return d["audioItem"]["stream"]["url"]


def test_slot_fajr_plays_fajr_file(audio_env, fake_store):
    assert played_url(skill.route(intent_request("PlayAzanIntent", "fajr"), store=fake_store())) == "https://d123.cloudfront.net/fajr.mp3"


def test_slot_synonym_and_entity_resolution(audio_env, fake_store):
    req = intent_request("PlayAzanIntent", "fajer")
    assert played_url(skill.route(req, store=fake_store())).endswith("/fajr.mp3")
    req["request"]["intent"]["slots"]["prayer"]["resolutions"] = {"resolutionsPerAuthority": [
        {"status": {"code": "ER_SUCCESS_MATCH"}, "values": [{"value": {"name": "Maghrib"}}]}]}
    assert played_url(skill.route(req, store=fake_store())) in REGULAR


def test_session_attribute_is_used(audio_env, fake_store):
    resp = skill.route(intent_request("PlayAzanIntent", attributes={"prayer": "Fajr"}), store=fake_store())
    assert played_url(resp).endswith("/fajr.mp3")


def test_recent_fajr_trigger_selects_fajr_audio(audio_env, fake_store):
    store = fake_store(last={"prayer": "Fajr", "at": int(time.time()) - 20})
    assert played_url(skill.route(intent_request("PlayAzanIntent"), store=store)).endswith("/fajr.mp3")


def test_stale_trigger_falls_back_to_regular_azan(audio_env, fake_store):
    store = fake_store(last={"prayer": "Fajr", "at": int(time.time()) - 3600})
    assert played_url(skill.route(intent_request("PlayAzanIntent"), store=store)) in REGULAR


def test_other_prayers_play_regular_azan(audio_env, fake_store):
    store = fake_store(last={"prayer": "Isha", "at": int(time.time())})
    assert played_url(skill.route(intent_request("PlayAzanIntent"), store=store)) in REGULAR


def test_launch_request_plays(audio_env, fake_store):
    req = intent_request("x")
    req["request"] = {"type": "LaunchRequest"}
    assert played_url(skill.route(req, store=fake_store())) in REGULAR


@pytest.mark.parametrize("name", ["AMAZON.PauseIntent", "AMAZON.StopIntent", "AMAZON.CancelIntent"])
def test_pause_stop_cancel_stop_audio(audio_env, fake_store, name):
    resp = skill.route(intent_request(name), store=fake_store())
    assert resp["response"]["directives"] == [{"type": "AudioPlayer.Stop"}]


def test_resume_continues_from_offset(audio_env, fake_store):
    req = intent_request("AMAZON.ResumeIntent")
    req["context"]["AudioPlayer"] = {"token": "azan:fajr:fajr.mp3:123", "offsetInMilliseconds": 4200}
    resp = skill.route(req, store=fake_store())
    stream = resp["response"]["directives"][0]["audioItem"]["stream"]
    assert stream["url"].endswith("/fajr.mp3") and stream["offsetInMilliseconds"] == 4200


@pytest.mark.parametrize("rtype", ["AudioPlayer.PlaybackStarted", "AudioPlayer.PlaybackFinished",
                                   "AudioPlayer.PlaybackFailed", "SessionEndedRequest", "System.ExceptionEncountered"])
def test_audio_events_get_empty_response(audio_env, fake_store, rtype):
    req = intent_request("x")
    req["request"] = {"type": rtype}
    assert skill.route(req, store=fake_store()) == {"version": "1.0", "response": {}}


def test_wrong_skill_id_is_rejected(audio_env, monkeypatch, fake_store):
    monkeypatch.setenv("SKILL_ID", "amzn1.ask.skill.mine")
    with pytest.raises(PermissionError):
        skill.route(intent_request("PlayAzanIntent", app_id="amzn1.ask.skill.someone-else"), store=fake_store())
    assert played_url(skill.route(intent_request("PlayAzanIntent", app_id="amzn1.ask.skill.mine"), store=fake_store()))


def test_state_lookup_failure_still_plays(audio_env):
    class Broken:
        def last_trigger(self):
            raise RuntimeError("dynamodb down")

    assert played_url(skill.route(intent_request("PlayAzanIntent"), store=Broken())) in REGULAR


# ------------------------------------------------------------------ DynamoDB store (stubbed)
def test_store_put_and_get_tokens_with_stubbed_dynamodb():
    table = boto3.resource("dynamodb", region_name="us-east-1", aws_access_key_id="x",
                           aws_secret_access_key="x").Table("state")
    stub = Stubber(table.meta.client)
    stub.add_response("put_item", {}, {"TableName": "state", "Item": {
        "pk": "tokens", "access_token": "A", "refresh_token": "R", "expires_at": 1003600, "updated_at": 1000000}})
    stub.add_response("get_item", {"Item": {"pk": {"S": "tokens"}, "access_token": {"S": "A"}, "refresh_token": {"S": "R"},
                                            "expires_at": {"N": "1003600"}}},
                      {"TableName": "state", "Key": {"pk": "tokens"}, "ConsistentRead": True})
    with stub:
        store = StateStore(table=table)
        store.put_tokens("A", "R", 3600, now=1_000_000)
        got = store.get_tokens()
    assert got["expires_at"] == 1003600 and isinstance(got["expires_at"], int)


# ------------------------------------------------------------------ rotation
from datetime import date, timedelta


def test_rotation_alternates_between_consecutive_prayers(audio_env):
    day = date(2026, 12, 16)
    files = [skill.choose_file(p, day) for p in ("Dhuhr", "Asr", "Maghrib", "Isha")]
    assert set(files) == {"azan1.mp3", "azan2.mp3"}
    assert files[0] != files[1] and files[1] != files[2] and files[2] != files[3]


def test_rotation_shifts_each_day_so_both_get_every_slot(audio_env):
    d = date(2026, 12, 16)
    assert skill.choose_file("Dhuhr", d) != skill.choose_file("Dhuhr", d + timedelta(days=1))


def test_fajr_never_rotates(audio_env):
    for n in range(10):
        assert skill.choose_file("Fajr", date(2026, 12, 1) + timedelta(days=n)) == "fajr.mp3"


def test_single_regular_file_still_works(audio_env, monkeypatch):
    monkeypatch.setenv("AZAN_FILES", "azan.mp3")
    assert skill.choose_file("Asr", date(2026, 12, 16)) == "azan.mp3"


def test_resume_keeps_the_same_rotated_file(audio_env, fake_store):
    req = intent_request("AMAZON.ResumeIntent")
    req["context"]["AudioPlayer"] = {"token": "azan:asr:azan2.mp3:123", "offsetInMilliseconds": 900}
    stream = skill.route(req, store=fake_store())["response"]["directives"][0]["audioItem"]["stream"]
    assert stream["url"].endswith("/azan2.mp3") and stream["offsetInMilliseconds"] == 900


def test_ssml_mode_plays_through_speech_channel(audio_env, monkeypatch, fake_store):
    monkeypatch.setenv("AUDIO_MODE", "ssml")
    monkeypatch.delenv("FAJR_AUDIO_MODE", raising=False)
    resp = skill.route(intent_request("PlayAzanIntent", "fajr"), store=fake_store())["response"]
    assert resp["outputSpeech"] == {"type": "SSML", "ssml": '<speak><audio src="https://d123.cloudfront.net/fajr.mp3"/></speak>'}
    assert "directives" not in resp and resp["shouldEndSession"] is True


def test_fajr_streams_while_others_use_ssml(audio_env, monkeypatch, fake_store):
    monkeypatch.setenv("AUDIO_MODE", "ssml")
    monkeypatch.setenv("FAJR_AUDIO_MODE", "audioplayer")
    fajr = skill.route(intent_request("PlayAzanIntent", "fajr"), store=fake_store())
    assert played_url(fajr).endswith("/fajr.mp3")                       # AudioPlayer stream
    asr = skill.route(intent_request("PlayAzanIntent", "asr"), store=fake_store())["response"]
    assert asr["outputSpeech"]["type"] == "SSML" and "directives" not in asr


# ------------------------------------------------------------------ speaker test ping
def test_speaker_test_plays_ping_even_with_fajr_slot(audio_env, fake_store):
    store = fake_store(last={"prayer": "Fajr", "at": int(time.time()), "test_sound": True})
    resp = skill.route(intent_request("PlayAzanIntent", "fajr"), store=store)["response"]
    assert resp["outputSpeech"]["ssml"] == '<speak><audio src="https://d123.cloudfront.net/test.mp3"/></speak>'


def test_old_test_marker_is_ignored(audio_env, fake_store):
    store = fake_store(last={"prayer": "Asr", "at": int(time.time()) - 600, "test_sound": True})
    assert played_url(skill.route(intent_request("PlayAzanIntent"), store=store)) in REGULAR


def test_real_trigger_is_not_a_test(audio_env, fake_store):
    store = fake_store(last={"prayer": "Fajr", "at": int(time.time()), "test_sound": False})
    assert played_url(skill.route(intent_request("PlayAzanIntent", "fajr"), store=store)).endswith("/fajr.mp3")


def test_armed_test_window_pings_for_its_whole_duration(audio_env, fake_store):
    store = fake_store()
    store.arm_test(10)
    store.last["at"] -= 300            # 5 minutes into a 10-minute window
    store.last["test_until"] -= 300
    resp = skill.route(intent_request("PlayAzanIntent", "fajr"), store=store)["response"]
    assert "test.mp3" in resp["outputSpeech"]["ssml"]


def test_armed_window_expires(audio_env, fake_store):
    store = fake_store()
    store.arm_test(1)
    store.last["test_until"] = int(time.time()) - 1
    assert played_url(skill.route(intent_request("PlayAzanIntent", "fajr"), store=store)).endswith("/fajr.mp3")
