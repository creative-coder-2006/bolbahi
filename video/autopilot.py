"""Drive a real meeting on a BolBahi server by feeding recorded voice clips through
the app's own recording mode (?autopilot=1): clip -> Sarvam speech-to-text -> dialog.

    python video/autopilot.py <base_url> <clips_dir> [--record out_dir]

clips_dir holds 01.wav, 02.wav ... one per Hindi line in the demo, in order.
Prints what Sarvam heard and what BolBahi replied, with timestamps, to events.json.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent


def wait_idle(page, timeout=40.0):
    """Wait until the app has finished replying (and any objection window has run out)."""
    t0 = time.time()
    time.sleep(0.4)
    while time.time() - t0 < timeout:
        st = page.evaluate("window.bolbahiAutopilot.state()")
        if not st["busy"] and not st["speaking"] and not st["timer"]:
            time.sleep(0.3)
            st = page.evaluate("window.bolbahiAutopilot.state()")
            if not st["busy"] and not st["speaking"] and not st["timer"]:
                return st
        time.sleep(0.15)
    raise TimeoutError("app did not go idle")


def main() -> None:
    base, clips = sys.argv[1].rstrip("/"), Path(sys.argv[2])
    rec_dir = Path(sys.argv[sys.argv.index("--record") + 1]) if "--record" in sys.argv else None
    files = sorted(clips.glob("*.wav"))
    events = []
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=rec_dir is None,
                                    args=["--autoplay-policy=no-user-gesture-required"])
        ctx_args = {"viewport": {"width": 1600, "height": 900}}
        if rec_dir:
            ctx_args["record_video_dir"] = str(rec_dir)
            ctx_args["record_video_size"] = {"width": 1600, "height": 900}
        ctx = browser.new_context(**ctx_args)
        page = ctx.new_page()
        t_start = time.time()
        page.on("response", lambda r: events.append(
            {"t": round(time.time() - t_start, 3), "kind": "tts", "status": r.status})
            if r.url.endswith("/api/tts") else None)
        page.route("**/autopilot-clips/*", lambda route: route.fulfill(
            path=str(clips / route.request.url.rsplit("/", 1)[-1]), content_type="audio/wav"))
        page.goto(f"{base}/?autopilot=1")
        page.wait_for_function("window.bolbahiAutopilot && document.querySelector('#memberGrid').children.length > 0")
        page.evaluate("fetch('/api/demo/reset', {method: 'POST'})")
        page.reload()
        page.wait_for_function("window.bolbahiAutopilot && document.querySelector('#memberGrid').children.length > 0")
        time.sleep(1.0)
        for f in files:
            t0 = round(time.time() - t_start, 3)
            heard = page.evaluate(f"window.bolbahiAutopilot.say('/autopilot-clips/{f.name}')")
            st = wait_idle(page)
            log = page.evaluate("fetch('/api/state').then(r => r.json()).then(s => s.log.slice(-3))")
            reply = next((x for x in reversed(log) if x["who"] == "bot"), {})
            events.append({"t": t0, "t_idle": round(time.time() - t_start, 3), "kind": "line",
                           "clip": f.name, "heard": heard, "reply": reply.get("hi", ""), "mode": st["mode"]})
            print(f"{f.name}  heard: {heard}\n        reply: {reply.get('hi', '')}  [mode {st['mode']}]", flush=True)
        ctx.close()
        browser.close()
    out = (rec_dir or clips) / "events.json"
    out.write_text(json.dumps(events, ensure_ascii=False, indent=1), encoding="utf-8")
    print("events ->", out)


if __name__ == "__main__":
    main()
