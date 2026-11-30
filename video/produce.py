"""Make the demo video.

    python video/produce.py voice                 # synthesise narration + Hindi lines (cached)
    python video/produce.py record <base_url>     # real app run, screen-recorded
    python video/produce.py edit [live_url]       # compose, render and mix the final MP4
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import wave
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
WORK = HERE / "work"
VOICE_DIR = WORK / "voice"
REC_DIR = WORK / "rec"
OUT = HERE / "out"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

import script as S  # noqa: E402


# ---------------------------------------------------------------- voice
def tts(text: str, lang: str, speaker: str) -> Path:
    import httpx
    from bolbahi import speech  # noqa: F401  (loads .env)
    VOICE_DIR.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha1(f"{lang}|{speaker}|{text}".encode()).hexdigest()[:16]
    path = VOICE_DIR / f"{key}.wav"
    if path.exists():
        return path
    r = httpx.post("https://api.sarvam.ai/text-to-speech", timeout=60,
                   headers={"api-subscription-key": os.environ["SARVAM_API_KEY"],
                            "content-type": "application/json"},
                   json={"text": text, "target_language_code": lang, "model": "bulbul:v3",
                         "speaker": speaker})
    r.raise_for_status()
    path.write_bytes(base64.b64decode("".join(r.json()["audios"])))
    return path


def wav_seconds(path: Path) -> float:
    with wave.open(str(path)) as w:
        return w.getnframes() / w.getframerate()


def stage_voice() -> dict:
    manifest = {"narration": {}, "commands": []}
    for k, text in S.NARRATION.items():
        p = tts(text, "en-IN", S.VOICE)
        manifest["narration"][k] = {"file": p.name, "dur": round(wav_seconds(p), 3), "text": text}
    for roman, deva, meaning in S.COMMANDS:
        p = tts(deva, "hi-IN", S.VOICE)
        manifest["commands"].append({"file": p.name, "dur": round(wav_seconds(p), 3),
                                     "roman": roman, "deva": deva, "en": meaning})
    (WORK / "voice.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    n = sum(v["dur"] for v in manifest["narration"].values())
    c = sum(v["dur"] for v in manifest["commands"])
    print(f"narration {n:.1f}s, commands {c:.1f}s")
    return manifest


# --------------------------------------------------------------- record
SYNC_JS = """() => new Promise(r => {
  const d = document.createElement('div');
  d.style.cssText = 'position:fixed;inset:0;background:#ff00ff;z-index:99999';
  document.body.appendChild(d);
  const t = Date.now();
  setTimeout(() => { d.remove(); r(t); }, 600);
})"""


def stage_record(base: str) -> None:
    from playwright.sync_api import sync_playwright
    manifest = json.loads((WORK / "voice.json").read_text(encoding="utf-8"))
    if REC_DIR.exists():
        shutil.rmtree(REC_DIR)
    (REC_DIR / "tts").mkdir(parents=True)
    tts_log: list[dict] = []
    marks: list[dict] = []

    def on_response(resp):
        if resp.url.endswith("/api/tts") and resp.status == 200:
            try:
                text = resp.request.post_data_json.get("text", "")
                body = resp.body()
            except Exception:
                return
            f = REC_DIR / "tts" / f"{len(tts_log):02d}.wav"
            f.write_bytes(body)
            tts_log.append({"t": time.time() * 1000, "text": text, "file": f.name})

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True,
                                    args=["--autoplay-policy=no-user-gesture-required"])
        ctx = browser.new_context(viewport={"width": 1600, "height": 900},
                                  record_video_dir=str(REC_DIR), record_video_size={"width": 1600, "height": 900})
        page = ctx.new_page()
        page.on("response", on_response)
        page.route("**/autopilot-clips/*", lambda route: route.fulfill(
            path=str(VOICE_DIR / route.request.url.rsplit("/", 1)[-1]), content_type="audio/wav"))
        page.goto(f"{base}/?autopilot=1")
        page.wait_for_function("window.bolbahiAutopilot && document.querySelector('#memberGrid').children.length > 0")
        page.evaluate("fetch('/api/demo/reset', {method: 'POST'})")
        page.reload()
        page.wait_for_function("window.bolbahiAutopilot && document.querySelector('#memberGrid').children.length > 0")
        time.sleep(1.5)
        sync_t = page.evaluate(SYNC_JS)
        time.sleep(2.5)
        marks.append({"t": time.time() * 1000, "type": "app_idle"})

        def idle(timeout=60):
            t0 = time.time()
            time.sleep(0.4)
            while time.time() - t0 < timeout:
                st = page.evaluate("window.bolbahiAutopilot.state()")
                if not (st["busy"] or st["speaking"] or st["timer"]):
                    time.sleep(0.35)
                    st = page.evaluate("window.bolbahiAutopilot.state()")
                    if not (st["busy"] or st["speaking"] or st["timer"]):
                        return
                time.sleep(0.1)
            raise TimeoutError("app did not go idle")

        for i, c in enumerate(manifest["commands"]):
            heard = page.evaluate(f"window.bolbahiAutopilot.say('/autopilot-clips/{c['file']}')")
            idle()
            print(f"{i:02d} {c['roman']:52s} heard: {heard}", flush=True)
            marks.append({"t": time.time() * 1000, "type": "idle", "i": i, "heard": heard})
            time.sleep(0.6)
        app_ev = page.evaluate("window.__ev")

        # trust scene: ledger, voice receipt, simulated tampering
        marks.append({"t": time.time() * 1000, "type": "trust_start"})
        page.click("#ledgerChip"); time.sleep(2.6)
        page.mouse.wheel(0, 260); time.sleep(1.0)
        btn = page.query_selector("[data-audio]")
        if btn:
            btn.click(); time.sleep(1.4)
        page.keyboard.press("Escape"); time.sleep(0.7)
        page.click("#settingsBtn"); time.sleep(1.2)
        page.click("#tamperBtn"); time.sleep(1.8)
        page.click("#ledgerChip"); time.sleep(3.2)
        page.keyboard.press("Escape"); time.sleep(0.6)
        marks.append({"t": time.time() * 1000, "type": "trust_end"})

        # phone scene
        page.goto(f"{base}/phone.html")
        page.wait_for_function("document.querySelectorAll('#member option').length > 0")
        page.select_option("#member", "3")
        time.sleep(1.0)
        marks.append({"t": time.time() * 1000, "type": "phone_start"})
        page.click("#missed")
        page.wait_for_function("window.__ev && window.__ev.some(e => e.type === 'reply_end')", timeout=60000)
        phone_ev = page.evaluate("window.__ev")
        time.sleep(1.4)
        marks.append({"t": time.time() * 1000, "type": "phone_end"})
        video_path = page.video.path()
        ctx.close()
        browser.close()

    events = {"sync_wall_ms": sync_t, "app": app_ev, "phone": phone_ev, "marks": marks,
              "tts": tts_log, "video": Path(video_path).name}
    (REC_DIR / "events.json").write_text(json.dumps(events, ensure_ascii=False, indent=1), encoding="utf-8")
    print("recorded:", video_path)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "voice"
    if cmd == "voice":
        stage_voice()
    elif cmd == "record":
        stage_record(sys.argv[2].rstrip("/"))
    elif cmd == "edit":
        import edit
        edit.main("|".join(a for a in sys.argv[2:4] if not a.startswith("--")))
