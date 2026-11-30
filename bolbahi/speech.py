"""Optional server-side speech through Sarvam AI (Indian-language STT and TTS).

BolBahi works with no keys at all: the browser's own speech recognition
(Web Speech API, hi-IN) and speech synthesis do the talking. If
SARVAM_API_KEY is set, the app can switch to Sarvam's models, which handle
Indian accents, Bhojpuri-flavoured Hindi and code-mixing better. Without the
key these endpoints answer "key not set" and the UI keeps using the browser.
"""

from __future__ import annotations

import base64
import os
import time
from collections import OrderedDict
from pathlib import Path

import httpx


def load_env_file(path: Path) -> None:
    """Read KEY=value lines from a local .env (for runs without Docker)."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())


load_env_file(Path(__file__).resolve().parent.parent / ".env")
SARVAM_BASE = os.environ.get("SARVAM_BASE_URL", "https://api.sarvam.ai")


class KeyNotSet(Exception):
    pass


class BudgetReached(Exception):
    """Today's Sarvam spend cap is used up; callers fall back to browser speech."""


# Sarvam list prices (Nov 2026): Rs 30 per hour of audio, Rs 30 per 10,000 characters.
STT_RUPEES_PER_SECOND = 30 / 3600
TTS_RUPEES_PER_CHAR = 30 / 10000
_spend = {"day": "", "rupees": 0.0}
_tts_cache: "OrderedDict[str, bytes]" = OrderedDict()
TTS_CACHE_SIZE = 400


def daily_limit() -> float:
    return float(os.environ.get("SARVAM_DAILY_LIMIT_RUPEES", "25"))


def _charge(rupees: float) -> None:
    day = time.strftime("%Y-%m-%d")
    if _spend["day"] != day:
        _spend.update(day=day, rupees=0.0)
    if _spend["rupees"] + rupees > daily_limit():
        raise BudgetReached(f"daily Sarvam limit of Rs {daily_limit():g} reached")
    _spend["rupees"] += rupees


def _audio_seconds(audio: bytes, mime: str) -> float:
    if "wav" in mime and len(audio) > 44:
        rate = int.from_bytes(audio[24:28], "little") or 16000
        width = (int.from_bytes(audio[34:36], "little") or 16) // 8
        chans = int.from_bytes(audio[22:24], "little") or 1
        return max(0.5, (len(audio) - 44) / (rate * width * chans))
    return max(0.5, len(audio) / 4000)          # compressed speech, about 32 kbit/s


def _key() -> str:
    key = os.environ.get("SARVAM_API_KEY", "").strip()
    return "" if key.startswith("your-") else key   # .env.example placeholder = not set


def status() -> dict:
    on = bool(_key())
    return {
        "sarvam": on,
        "default_engine": "sarvam" if on else "browser",
        "stt_model": os.environ.get("SARVAM_STT_MODEL", "saaras:v3"),
        "tts_model": os.environ.get("SARVAM_TTS_MODEL", "bulbul:v3"),
        "tts_speaker": os.environ.get("SARVAM_TTS_SPEAKER", "priya"),
        "daily_limit_rupees": daily_limit(),
        "spent_today_rupees": round(_spend["rupees"], 2) if _spend["day"] == time.strftime("%Y-%m-%d") else 0.0,
    }


async def transcribe(audio: bytes, mime: str) -> dict:
    key = _key()
    if not key:
        raise KeyNotSet("SARVAM_API_KEY not set")
    _charge(_audio_seconds(audio, mime) * STT_RUPEES_PER_SECOND)
    ext = "wav" if "wav" in mime else "ogg" if "ogg" in mime else "webm"
    async with httpx.AsyncClient(timeout=30) as client:
        r = await client.post(
            f"{SARVAM_BASE}/speech-to-text",
            headers={"api-subscription-key": key},
            data={"model": status()["stt_model"], "language_code": "hi-IN"},
            files={"file": (f"clip.{ext}", audio, mime.split(";")[0])},
        )
    r.raise_for_status()
    body = r.json()
    return {"text": body.get("transcript", ""), "language": body.get("language_code"),
            "engine": "sarvam"}


async def synthesize(text: str) -> bytes:
    key = _key()
    if not key:
        raise KeyNotSet("SARVAM_API_KEY not set")
    s = status()
    text = text[:1500]
    ck = f"{s['tts_model']}|{s['tts_speaker']}|{text}"
    if ck in _tts_cache:                       # demo replies repeat: never pay twice
        _tts_cache.move_to_end(ck)
        return _tts_cache[ck]
    _charge(len(text) * TTS_RUPEES_PER_CHAR)
    async with httpx.AsyncClient(timeout=30) as client:
        r = await client.post(
            f"{SARVAM_BASE}/text-to-speech",
            headers={"api-subscription-key": key, "content-type": "application/json"},
            json={"text": text[:1500], "target_language_code": "hi-IN",
                  "speaker": s["tts_speaker"], "model": s["tts_model"]},
        )
    r.raise_for_status()
    audios = r.json().get("audios") or []
    audio = base64.b64decode("".join(audios))
    _tts_cache[ck] = audio
    while len(_tts_cache) > TTS_CACHE_SIZE:
        _tts_cache.popitem(last=False)
    return audio
