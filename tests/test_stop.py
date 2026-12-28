"""The app's Stop button: sensor, late speakers, and stops pressed before the azan has started."""
import time
from datetime import datetime, timedelta, timezone

from azan import skill, trigger

START = datetime.now(timezone.utc).replace(microsecond=0)


def send(fn, store, *args):
    sent = []
    result = fn(*args, store=store, token_getter=lambda s, force_refresh=False: "T",
                post=lambda url, body, token: sent.append(body["event"]) or (202, ""), sleep=lambda s: None)
    return result, [(e["endpoint"]["endpointId"], e["payload"]["change"]["properties"][0]["value"]) for e in sent]


def ask(store, name="PlayAzanIntent"):
    return skill.route({"request": {"type": "IntentRequest", "intent": {"name": name}}}, store=store)["response"]


def test_stop_opens_and_closes_only_the_stop_sensor(fake_store):
    store = fake_store(last={"prayer": "Asr", "at": int(time.time()) - 30})
    _, sent = send(trigger.stop, store)
    assert sent == [("azan-stop", "DETECTED"), ("azan-stop", "NOT_DETECTED")]
    assert store.last["prayer"] == "Asr" and store.last["stopped_at"]


def test_stop_handler_action(monkeypatch):
    monkeypatch.setattr(trigger, "stop", lambda: {"stopped": True})
    assert trigger.handler({"action": "stop"}, None) == {"stopped": True}


def test_speaker_asking_just_after_stop_gets_silence(fake_store, monkeypatch):
    monkeypatch.setenv("AUDIO_BASE_URL", "https://x")
    now = int(time.time())
    assert "outputSpeech" not in ask(fake_store(last={"prayer": "Asr", "at": now - 5, "stopped_at": now - 2}))
    # asking on purpose later, or a new prayer after an old stop, plays
    monkeypatch.setenv("AUDIO_MODE", "ssml")
    assert "outputSpeech" in ask(fake_store(last={"prayer": "Asr", "at": now - 100, "stopped_at": now - 70}))
    assert "outputSpeech" in ask(fake_store(last={"prayer": "Asr", "at": now - 5, "stopped_at": now - 30}))


def test_stop_request_is_silent(fake_store):
    assert "outputSpeech" not in ask(fake_store(), "AMAZON.StopIntent")


def run_scheduled(store):
    return send(lambda **k: trigger.run({"prayer": "Asr", "scheduled_for": START.isoformat()}, muted=lambda p: False, **k), store)


def test_stop_pressed_before_the_azan_starts_skips_it(fake_store):
    result, sent = run_scheduled(fake_store(last={"stopped_at": int(START.timestamp()) + 10}))
    assert result["skipped"] and sent == []


def test_stop_from_an_earlier_prayer_does_not_skip_the_next(fake_store):
    store = fake_store(last={"stopped_at": int((START - timedelta(hours=2)).timestamp())})
    assert len(run_scheduled(store)[1]) == 2 and "stopped_at" not in store.last


def test_azan_plays_if_the_stop_check_fails(fake_store):
    store = fake_store()
    store.last_trigger = lambda: 1 / 0
    assert len(run_scheduled(store)[1]) == 2
