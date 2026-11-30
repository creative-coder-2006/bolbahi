"""HTTP API in sandbox mode, the mode the public demo link runs in."""

import importlib

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def appmod(monkeypatch, tmp_path):
    monkeypatch.setenv("BOLBAHI_SANDBOX", "1")
    monkeypatch.setenv("BOLBAHI_DATA", str(tmp_path))
    monkeypatch.setenv("SARVAM_API_KEY", "")      # never call the paid API from tests
    import bolbahi.app as mod
    return importlib.reload(mod)


def test_main_screen_and_health(appmod):
    c = TestClient(appmod.app)
    assert c.get("/api/health").json()["ok"]
    assert "BolBahi" in c.get("/").text
    assert c.get("/api/state").json()["sandbox"] is True


def test_each_visitor_gets_their_own_group(appmod):
    judge_a, judge_b = TestClient(appmod.app), TestClient(appmod.app)
    judge_a.get("/api/state")
    judge_b.get("/api/state")
    judge_a.post("/api/utterance", json={"text": "मीटिंग शुरू करो", "source": "typed"})
    assert judge_a.get("/api/state").json()["meeting"]["open"] is True
    assert judge_b.get("/api/state").json()["meeting"]["open"] is False


def test_tamper_demo_is_caught_and_reset_restores(appmod):
    c = TestClient(appmod.app)
    c.get("/api/state")
    r = c.post("/api/demo/tamper").json()
    assert r["state"]["ledger"]["ok"] is False
    assert r["state"]["ledger"]["broken_seq"] == r["seq"] and r["new"] == r["old"] + 1000
    c.post("/api/demo/reset")
    assert c.get("/api/state").json()["ledger"]["ok"] is True


def test_voice_clip_is_private_to_its_visitor(appmod):
    owner, other = TestClient(appmod.app), TestClient(appmod.app)
    owner.get("/api/state")
    other.get("/api/state")
    sha = owner.post("/api/audio", content=b"RIFF....fake-audio-bytes",
                     headers={"content-type": "audio/webm"}).json()["sha"]
    assert owner.get(f"/api/audio/{sha}").status_code == 200
    assert other.get(f"/api/audio/{sha}").status_code == 404


def test_speech_provider_says_key_not_set(appmod):
    c = TestClient(appmod.app)
    r = c.post("/api/tts", json={"text": "नमस्ते"})
    assert r.status_code == 503 and r.json()["error"] == "key not set"


def test_sarvam_daily_cap(monkeypatch):
    from bolbahi import speech
    monkeypatch.setenv("SARVAM_DAILY_LIMIT_RUPEES", "1")
    monkeypatch.setitem(speech._spend, "day", "")
    speech._charge(0.6)
    with pytest.raises(speech.BudgetReached):
        speech._charge(0.6)


# The "Start here" guided meeting in web/js/app.js (TOUR): the same 18 lines, in order.
GUIDED = ["बोलबही, मीटिंग शुरू करो।", "सब हाज़िर, सावित्री और लक्ष्मी नहीं आईं।", "रेखा, सौ रुपये बचत।", "हाँ।",
          "सुनीता, सौ रुपये बचत।", "रमेश जी वाली।", "हाँ।", "बाकी सबने सौ-सौ जमा किए, गीता ने पचास।", "हाँ।",
          "गलती, रेखा का सौ नहीं, दो सौ।", "हाँ।", "रेखा की किस्त पाँच सौ।", "हाँ।",
          "मीना को दो हज़ार, दस महीने, बच्चे की फ़ीस।", "हिसाब सुनाओ।", "सात सौ।", "साढ़े सात सौ।", "मीटिंग बंद करो।"]


def test_guided_meeting_runs_end_to_end_without_keys(appmod, monkeypatch):
    import time as _time
    import bolbahi.dialog as dialog_mod
    c = TestClient(appmod.app)
    c.post("/api/demo/reset")
    for line in GUIDED:
        r = c.post("/api/utterance", json={"text": line, "confidence": 1, "source": "guided"}).json()
        if r["turn"].get("timer"):                       # loan objection window: 10 s pass in silence
            later = _time.time() + 11
            with monkeypatch.context() as m:
                m.setattr(dialog_mod.time, "time", lambda: later)
                r = c.post("/api/event", json={"type": r["turn"]["timer"]["event"]}).json()
    s = r["state"]
    assert s["meeting"]["open"] is False and s["ledger"]["ok"] is True
    assert "मोहर" in r["turn"]["say"]["hi"]                # sealed
    assert any(m["name_en"] == "Meena" and m["loan"] == 2000 for m in s["members"])
    assert {e["source"] for e in s["log"] if e.get("who") == "user"} == {"guided"}
