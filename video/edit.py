"""Cut the real app recording into the demo video and render it.

    python video/produce.py edit "https://<user>-bolbahi.hf.space" "github.com/<user>/bolbahi"
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
WORK = HERE / "work"
REC = WORK / "rec"
OUT = HERE / "out"
FPS = 25
SR = 48000
sys.path.insert(0, str(HERE))
import script as S  # noqa: E402


# ------------------------------------------------------------ helpers
def run(cmd: list[str]) -> None:
    subprocess.run(cmd, check=True)


REPLY_SPEED = 1.15


def keep_seconds(hi: str, dur: float) -> float:
    """How much of a reply to let play before the edit moves on (full text stays in the caption)."""
    if hi.startswith(("दर्ज", "सुधार दर्ज")):
        return 1.5
    if hi.startswith("दुर्गा"):
        return 2.7
    if hi.startswith("हिसाब मिल गया"):
        return 2.3
    if hi.startswith("बैठक बंद"):
        return max(2.5, dur - 1.2)
    if hi.startswith("सुनीता जी"):
        return min(dur, 5.4)
    return dur


def load_wav(path: Path, speed: float = 1.0, keep: float | None = None, info: dict | None = None) -> np.ndarray:
    """Any wav -> mono float32 at 48 kHz, optionally sped up (pitch kept)."""
    tmp = WORK / "tmp_resample.wav"
    af = [f"atempo={speed:.4f}"] if abs(speed - 1) > 1e-3 else []
    run(["ffmpeg", "-v", "error", "-y", "-i", str(path), *(["-filter:a", ",".join(af)] if af else []),
         "-ac", "1", "-ar", str(SR), "-sample_fmt", "s16", str(tmp)])
    with wave.open(str(tmp)) as w:
        x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
    # trim leading/trailing silence so cuts feel tight
    loud = np.where(np.abs(x) > 0.01)[0]
    if len(loud):
        start = max(0, loud[0] - int(0.03 * SR))
        if info is not None:
            info["trim"] = start / SR
        x = x[start: min(len(x), loud[-1] + int(0.08 * SR))]
    if keep is not None and len(x) > int(keep * SR):
        x = x[: int(keep * SR)].copy()
        fade = int(0.18 * SR)
        x[-fade:] *= np.linspace(1, 0, fade, dtype=np.float32)
    rms = np.sqrt(np.mean(x ** 2)) or 1e-6
    x = x * (0.09 / rms)                      # even loudness across voices
    peak = np.max(np.abs(x)) or 1
    if peak > 0.95:
        x = x * (0.95 / peak)
    return x


def syllables(word: str) -> float:
    w = re.sub(r"[^a-zA-Z]", "", word).lower()
    g = len(re.findall(r"[aeiouy]+", w)) or 1
    if w.endswith("e") and g > 1 and not w.endswith(("le", "ee")):
        g -= 1
    return float(g)


def word_times(text: str, dur: float) -> list[dict]:
    words = text.split()
    wts = []
    for w in words:
        wt = syllables(w) + (0.7 if w.endswith((",", ":", ";")) else 1.1 if w.endswith((".", "?", "!")) else 0)
        wts.append(wt)
    wts[-1] = syllables(words[-1])
    tot = sum(wts)
    out, t = [], 0.0
    for w, wt in zip(words, wts):
        d = dur * wt / tot
        out.append({"w": w, "t0": round(t, 3), "t1": round(t + d, 3)})
        t += d
    return out


def find_sync(frames_dir: Path) -> float:
    """Video time (s) of the magenta sync flash."""
    from PIL import Image
    for i, f in enumerate(sorted(frames_dir.glob("*.jpg"))[: FPS * 30]):
        r, g, b = Image.open(f).convert("RGB").resize((8, 8)).getpixel((4, 4))
        if r > 200 and b > 200 and g < 80:
            return i / FPS
    raise RuntimeError("sync flash not found")


# --------------------------------------------------------------- plan
def build_plan(live_url: str) -> dict:
    voice = json.loads((WORK / "voice.json").read_text(encoding="utf-8"))
    ev = json.loads((REC / "events.json").read_text(encoding="utf-8"))
    frames = REC / "frames"
    sync_vt = find_sync(frames)
    sync_w = ev["sync_wall_ms"]
    vt = lambda w: sync_vt + (w - sync_w) / 1000.0  # noqa: E731
    n_frames = len(list(frames.glob("*.jpg")))

    # group the app's events per spoken command
    cmds: list[dict] = []
    for e in ev["app"]:
        if e["type"] == "mic_on":
            cmds.append({"mic_on": e["t"], "replies": [], "timer": None})
        elif e["type"] == "mic_off" and cmds:
            cmds[-1]["mic_off"] = e["t"]
        elif e["type"] == "reply_start" and cmds:
            cmds[-1]["replies"].append({"start": e["t"], "hi": e["hi"], "en": e["en"]})
        elif e["type"] == "timer_start" and cmds:
            cmds[-1]["timer"] = e["t"]
    tts_by_text: dict[str, list[str]] = {}
    for t in ev["tts"]:
        tts_by_text.setdefault(t["text"], []).append(t["file"])
    marks = {m["type"]: m["t"] for m in ev["marks"] if m["type"] != "idle"}
    phone_reply = next(e for e in ev["phone"] if e["type"] == "reply_start")

    segs: list[dict] = []
    audio: list[dict] = []
    t = 0.0

    def narr(key):
        return voice["narration"][key]

    def add(kind, dur, **kw):
        nonlocal t
        segs.append({"kind": kind, "start": round(t, 3), "end": round(t + dur, 3), **kw})
        t += dur

    def say_narration(key, lead=0.0):
        n = narr(key)
        audio.append({"file": str(WORK / "voice" / n["file"]), "at": t + lead, "track": "presenter"})
        return n

    # 1-3. full-screen opening
    for key, scene in (("hook", "hook"), ("problem", "problem"), ("intro", "intro")):
        n = say_narration(key, 0.35)
        d = narr(key)["dur"] + 0.45
        add("full", d, scene=scene, cap={"who": "presenter", "text": n["text"],
                                          "words": word_times(n["text"], n["dur"]), "lead": 0.35})

    # 4. the live app, before the first command
    first_on = vt(cmds[0]["mic_on"])
    n = say_narration("live", 0.2)
    add("app", narr("live")["dur"] + 0.3, src=[first_on - 0.6, first_on - 0.6], zoom=True,
        cap={"who": "presenter", "text": n["text"], "words": word_times(n["text"], n["dur"]), "lead": 0.2},
        callout=("Live demo", "Real app, real Sarvam speech recognition. Nothing below is mocked."))

    # 5. the meeting, command by command
    callout = ("Live demo", "")
    SKIP = {6, 10, 11, 12}   # confirmations and the instalment: cut for time (the app still ran them)
    for i, (c, v) in enumerate(zip(cmds, voice["commands"])):
        if i in SKIP:
            for r in c["replies"]:
                if tts_by_text.get(r["hi"]):
                    tts_by_text[r["hi"]].pop(0)
            continue
        callout = S.CALLOUTS.get(i, callout)
        on = vt(c["mic_on"])
        d = v["dur"] + 0.1
        audio.append({"file": str(WORK / "voice" / v["file"]), "at": t + 0.03, "track": "presenter"})
        add("app", d, src=[on, on + d], callout=callout,
            cap={"who": "presenter", "roman": v["roman"], "en": v["en"]})
        off = vt(c.get("mic_off", c["mic_on"] + v["dur"] * 1000))
        add("app", 0.25, src=[off, off + 0.25], callout=callout,
            cap={"who": "presenter", "roman": v["roman"], "en": v["en"]})
        for j, r in enumerate(c["replies"]):
            files = tts_by_text.get(r["hi"]) or []
            if not files:
                continue
            f = REC / "tts" / files.pop(0)
            with wave.open(str(f)) as w:
                wav_dur = w.getnframes() / w.getframerate()
            speed = REPLY_SPEED
            keep = keep_seconds(r["hi"], wav_dur / speed)
            rs = vt(r["start"])
            out_dur = keep + 0.2
            audio.append({"file": str(f), "at": t, "track": "app", "speed": speed, "keep": keep})
            add("app", out_dur, src=[rs, rs + keep * speed], callout=callout,
                cap={"who": "app", "hi": r["hi"], "en": r["en"]})
            if j == 0 and c["timer"]:
                ts = vt(c["timer"])
                nxt = vt(c["replies"][1]["start"]) if len(c["replies"]) > 1 else ts + 10
                add("app", 2.0, src=[ts, nxt], callout=callout, fast=True,
                    cap={"who": "note", "text": "10-second objection window · sped up 4×"})
        if i == 3:   # after Rekha's entry locks: the key idea, in the presenter's words
            end = segs[-1]["src"][1]
            n = say_narration("haan", 0.15)
            add("app", narr("haan")["dur"] + 0.4, src=[end, end], callout=("The core loop", "Hear, read back, haan, lock."),
                cap={"who": "presenter", "text": n["text"], "words": word_times(n["text"], n["dur"]), "lead": 0.15})

    # 6. trust: ledger, receipts, tampering (screen speeds up to fit the narration)
    n = say_narration("trust", 0.2)
    d = narr("trust")["dur"] + 0.6
    add("app", d, src=[vt(marks["trust_start"]), vt(marks["trust_end"])],
        callout=("Can't be quietly changed", "Hash-chained, append-only ledger with voice receipts. We edited one amount behind its back: caught."),
        cap={"who": "presenter", "text": n["text"], "words": word_times(n["text"], n["dur"]), "lead": 0.2})

    # 7. her own balance on any phone
    n = say_narration("phone", 0.2)
    ps, pr = vt(marks["phone_start"]), vt(phone_reply["t"])
    add("app", narr("phone")["dur"] + 0.4, src=[ps - 0.4, pr], url_path="/phone.html",
        callout=("Any phone", "A missed call. BolBahi calls back with her balance, and only hers."),
        cap={"who": "presenter", "text": n["text"], "words": word_times(n["text"], n["dur"]), "lead": 0.2})
    f = REC / "tts" / tts_by_text[phone_reply["hi"]][0]
    with wave.open(str(f)) as w:
        wav_dur = w.getnframes() / w.getframerate()
    speed = REPLY_SPEED
    keep = keep_seconds(phone_reply["hi"], wav_dur / speed)
    audio.append({"file": str(f), "at": t, "track": "app", "speed": speed, "keep": keep})
    add("app", keep + 0.4, src=[pr, pr + keep * speed], url_path="/phone.html",
        callout=("Any phone", "A missed call. BolBahi calls back with her balance, and only hers."),
        cap={"who": "app", "hi": phone_reply["hi"], "en": phone_reply["en"]})

    # 8-9. try it yourself, then close
    for key, scene, tail in (("try", "try", 0.5), ("close", "close", 1.9)):
        n = say_narration(key, 0.3)
        add("full", narr(key)["dur"] + 0.3 + tail, scene=scene,
            cap={"who": "presenter", "text": n["text"], "words": word_times(n["text"], n["dur"]), "lead": 0.3})

    return {"duration": round(t, 3), "segments": segs, "audio": audio, "n_frames": n_frames,
            "live_url": live_url}


# --------------------------------------------------------------- audio
def mix(plan: dict) -> tuple[Path, list[float]]:
    total = int((plan["duration"] + 0.5) * SR)
    track = np.zeros(total, dtype=np.float32)
    presenter = np.zeros(total, dtype=np.float32)
    plan["talk"] = []
    for a in plan["audio"]:
        info: dict = {}
        x = load_wav(Path(a["file"]), a.get("speed", 1.0), a.get("keep"), info)
        frames = WORK / "talk" / Path(a["file"]).stem
        if a["track"] == "presenter" and frames.exists():
            n = len(list(frames.glob("*.jpg")))
            plan["talk"].append({"start": round(a["at"] - info.get("trim", 0.0), 3), "n": n,
                                 "dir": f"talk/{frames.name}"})
        if a["track"] == "app":
            x = x * 0.92
        i = int(a["at"] * SR)
        j = min(total, i + len(x))
        track[i:j] += x[: j - i]
        if a["track"] == "presenter":
            presenter[i:j] += x[: j - i]
    track = np.clip(track, -0.98, 0.98)
    stereo = np.repeat((track * 32767).astype(np.int16)[:, None], 2, axis=1)
    raw = WORK / "mix_raw.wav"
    with wave.open(str(raw), "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes(stereo.tobytes())
    out = WORK / "mix.wav"   # YouTube's loudness target: -14 LUFS, peaks under -1.5 dB
    run(["ffmpeg", "-v", "error", "-y", "-i", str(raw), "-af", "loudnorm=I=-14:TP=-1.5:LRA=11",
         "-ar", str(SR), str(out)])
    hop = SR // FPS
    env = [float(np.sqrt(np.mean(presenter[k:k + hop] ** 2))) for k in range(0, total, hop)]
    peak = max(env) or 1
    return out, [round(e / peak, 3) for e in env]


# -------------------------------------------------------------- render
def render(plan: dict, env: list[float], github: str) -> Path:
    import qrcode
    from playwright.sync_api import sync_playwright
    qrcode.make(plan["live_url"] or "https://huggingface.co", border=1).save(WORK / "qr.png")
    shutil.copy(HERE / "assets" / "presenter.jpg", WORK / "presenter.jpg")
    html = (HERE / "compositor.html").read_text(encoding="utf-8")
    data = {"plan": plan, "env": env, "github": github, "stats": S.STATS, "name": S.PRESENTER}
    page_file = WORK / "compositor_run.html"
    page_file.write_text(html.replace("__DATA__", json.dumps(data, ensure_ascii=False)), encoding="utf-8")
    OUT.mkdir(exist_ok=True)
    silent = WORK / "video_silent.mp4"
    n = int(plan["duration"] * FPS)
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(viewport={"width": 1920, "height": 1080})
        page.goto(page_file.as_uri())
        page.wait_for_function("window.ready === true")
        ff = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "image2pipe", "-framerate", str(FPS),
                               "-c:v", "mjpeg", "-i", "-", "-c:v", "libx264", "-preset", "medium", "-crf", "18",
                               "-pix_fmt", "yuv420p", str(silent)], stdin=subprocess.PIPE)
        for k in range(n):
            page.evaluate(f"render({k / FPS})")
            ff.stdin.write(page.screenshot(type="jpeg", quality=92))
            if k % (FPS * 15) == 0:
                print(f"  frame {k}/{n}", flush=True)
        ff.stdin.close(); ff.wait()
        browser.close()
    return silent


def stills(plan: dict, env: list[float], github: str) -> None:
    import qrcode
    from playwright.sync_api import sync_playwright
    qrcode.make(plan["live_url"] or "http://localhost:8090", border=1).save(WORK / "qr.png")
    shutil.copy(HERE / "assets" / "presenter.jpg", WORK / "presenter.jpg")
    html = (HERE / "compositor.html").read_text(encoding="utf-8")
    data = {"plan": plan, "env": env, "github": github, "stats": S.STATS, "name": S.PRESENTER}
    page_file = WORK / "compositor_run.html"
    page_file.write_text(html.replace("__DATA__", json.dumps(data, ensure_ascii=False)), encoding="utf-8")
    picks = {}
    for seg in plan["segments"]:
        key = seg.get("scene") or (seg["cap"]["who"] + ":" + (seg.get("callout") or ["", ""])[0])
        picks.setdefault(key, (seg["start"] + seg["end"]) / 2)
    (WORK / "stills").mkdir(exist_ok=True)
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome", headless=True)
        pg = b.new_page(viewport={"width": 1920, "height": 1080})
        pg.goto(page_file.as_uri())
        pg.wait_for_function("window.ready === true")
        for key, t in list(picks.items())[:14]:
            pg.evaluate(f"render({t})")
            name = re.sub(r"[^a-z0-9]+", "_", key.lower())[:40]
            pg.screenshot(path=str(WORK / "stills" / f"{t:06.1f}_{name}.png"))
        b.close()
    print("stills:", sorted(x.name for x in (WORK / "stills").iterdir()))


def main(args: str = "") -> None:
    parts = (args or "").split("|")
    live_url = parts[0] if parts and parts[0] else ""
    github = parts[1] if len(parts) > 1 else ""
    webm = next(REC.glob("*.webm"))
    frames = REC / "frames"
    if not frames.exists() or not any(frames.iterdir()):
        frames.mkdir(exist_ok=True)
        print("extracting recording frames…")
        run(["ffmpeg", "-v", "error", "-y", "-i", str(webm), "-vf", f"fps={FPS}", "-q:v", "3",
             str(frames / "%06d.jpg")])
    plan = build_plan(live_url)
    (WORK / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"plan: {plan['duration']:.1f}s, {len(plan['segments'])} segments")
    if "--plan-only" in sys.argv:
        return
    wav, env = mix(plan)
    if "--stills" in sys.argv:
        stills(plan, env, github)
        return
    silent = render(plan, env, github)
    final = OUT / "BolBahi-Demo.mp4"
    run(["ffmpeg", "-v", "error", "-y", "-i", str(silent), "-i", str(wav), "-c:v", "copy", "-c:a", "aac",
         "-b:a", "192k", "-shortest", "-movflags", "+faststart", str(final)])
    print("done:", final)


if __name__ == "__main__":
    main("|".join(sys.argv[1:3]))
