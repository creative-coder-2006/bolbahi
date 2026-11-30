"""Render video/teleprompter.html to an MP4, one deterministic frame at a time.

    python video/render_teleprompter.py            # full video
    python video/render_teleprompter.py --stills   # a few PNGs for checking
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
OUT = HERE / "out"
FPS = 25


def page_html() -> str:
    tl = json.loads((HERE / "timeline.json").read_text(encoding="utf-8"))
    html = (HERE / "teleprompter.html").read_text(encoding="utf-8")
    return html.replace("__TIMELINE__", json.dumps(tl, ensure_ascii=False))


def main() -> None:
    OUT.mkdir(exist_ok=True)
    stills = "--stills" in sys.argv
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(viewport={"width": 1280, "height": 720}, device_scale_factor=1.5)
        page.set_content(page_html(), wait_until="load")
        total = page.evaluate("window.TOTAL")
        if stills:
            for T in (3.0, 7.2, 9.0, 12.0, 38.0, 42.0, 60.5, 120.0, 172.0, total - 1):
                page.evaluate(f"render({T})")
                page.screenshot(path=str(OUT / f"tp_{T:06.1f}.png"))
            print("stills written to", OUT)
            browser.close()
            return
        n = int(total * FPS)
        ff = subprocess.Popen(
            ["ffmpeg", "-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", str(FPS),
             "-c:v", "mjpeg", "-i", "-", "-c:v", "libx264", "-preset", "medium", "-crf", "20",
             "-pix_fmt", "yuv420p", "-movflags", "+faststart",
             str(OUT / "BolBahi-ReadAlong-Teleprompter.mp4")],
            stdin=subprocess.PIPE)
        for i in range(n):
            page.evaluate(f"render({i / FPS})")
            ff.stdin.write(page.screenshot(type="jpeg", quality=90))
            if i % (FPS * 20) == 0:
                print(f"frame {i}/{n}", flush=True)
        ff.stdin.close()
        ff.wait()
        browser.close()
        print("done:", OUT / "BolBahi-ReadAlong-Teleprompter.mp4", f"{total:.1f}s")


if __name__ == "__main__":
    main()
