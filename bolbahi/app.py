"""HTTP API and static web app.

    uvicorn bolbahi.app:app --port 8080
"""

from __future__ import annotations

import hashlib
import os
import re
import secrets
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import __version__, db, speech
from .dialog import Dialog, Utterance

WEB_DIR = Path(__file__).resolve().parent.parent / "web"
MAX_AUDIO_BYTES = 3 * 1024 * 1024
SHA_RE = re.compile(r"^[0-9a-f]{64}$")

SID_RE = re.compile(r"^[0-9a-f]{32}$")
SANDBOX = os.environ.get("BOLBAHI_SANDBOX", "0").strip() == "1"
MAX_TENANTS = int(os.environ.get("BOLBAHI_MAX_SANDBOXES", "300"))

app = FastAPI(title="BolBahi", version=__version__,
              description="Voice-first ledger for women's self-help groups")


@dataclass
class Tenant:
    conn: object
    dialog: Dialog
    seen: float = field(default_factory=time.time)


class Tenants:
    """Shared mode: one ledger file for everyone (a real group's deployment).
    Sandbox mode (public demo link): every browser gets its own in-memory demo
    group, so visitors never see or disturb each other's meeting."""

    def __init__(self, sandbox: bool):
        self.sandbox = sandbox
        self.items: OrderedDict[str, Tenant] = OrderedDict()
        if not sandbox:
            conn = db.connect()
            self.shared = Tenant(conn, Dialog(conn))

    def _fresh(self) -> Tenant:
        conn = db.connect(":memory:")
        return Tenant(conn, Dialog(conn))

    def get(self, sid: str) -> Tenant:
        if not self.sandbox:
            return self.shared
        t = self.items.get(sid)
        if t is None:
            t = self.items[sid] = self._fresh()
            while len(self.items) > MAX_TENANTS:
                _, old = self.items.popitem(last=False)
                old.conn.close()
        else:
            self.items.move_to_end(sid)
        t.seen = time.time()
        return t

    def reset(self, sid: str) -> Tenant:
        if not self.sandbox:
            db.reset(self.shared.conn)
            self.shared.dialog = Dialog(self.shared.conn)
            return self.shared
        old = self.items.pop(sid, None)
        if old:
            old.conn.close()
        return self.get(sid)


TENANTS = Tenants(SANDBOX)


@app.middleware("http")
async def session_cookie(request: Request, call_next):
    sid = request.cookies.get("bb_sid", "")
    new = not SID_RE.match(sid)
    if new:
        sid = secrets.token_hex(16)
    request.state.sid = sid
    response = await call_next(request)
    if new and SANDBOX:
        response.set_cookie("bb_sid", sid, max_age=60 * 60 * 24, httponly=True, samesite="lax")
    return response


def tenant(request: Request) -> Tenant:
    return TENANTS.get(request.state.sid)


def snapshot(t: Tenant) -> dict:
    s = t.dialog.snapshot()
    s["speech"] = speech.status()
    s["sandbox"] = SANDBOX
    return s


class Alternative(BaseModel):
    text: str = ""
    confidence: float | None = None


class UtteranceIn(BaseModel):
    text: str = Field("", max_length=500)
    confidence: float | None = Field(None, ge=0, le=1)
    alternatives: list[Alternative] = Field(default_factory=list, max_length=6)
    audio_sha: str | None = None
    source: str = "voice"


class EventIn(BaseModel):
    type: str


class PhoneIn(BaseModel):
    member_id: int


class TextIn(BaseModel):
    text: str = Field(..., max_length=1500)


@app.get("/api/health")
async def health() -> dict:
    return {"ok": True, "version": __version__}


@app.get("/api/state")
async def state(request: Request) -> dict:
    return snapshot(tenant(request))


@app.post("/api/utterance")
async def utterance(body: UtteranceIn, request: Request) -> dict:
    t = tenant(request)
    sha = body.audio_sha if body.audio_sha and SHA_RE.match(body.audio_sha) else None
    turn = t.dialog.handle(Utterance(
        text=body.text, confidence=body.confidence,
        alternatives=[a.model_dump() for a in body.alternatives],
        audio_sha=sha, source=body.source if body.source in ("voice", "typed", "button", "guided") else "voice"))
    return {"turn": turn.to_dict(), "state": snapshot(t)}


@app.post("/api/event")
async def event(body: EventIn, request: Request) -> dict:
    t = tenant(request)
    d = t.dialog
    if body.type == "silence":
        turn = d.silence_event()
    elif body.type == "objection_timeout":
        turn = d.objection_timeout()
    elif body.type == "noise":
        turn = d.noise_event()
    else:
        raise HTTPException(400, "unknown event")
    return {"turn": turn.to_dict(), "state": snapshot(t)}


@app.post("/api/audio")
async def upload_audio(request: Request) -> dict:
    """Store a voice clip; its sha256 goes into the ledger entry it created."""
    mime = request.headers.get("content-type", "").split(";")[0].strip()
    if not mime.startswith("audio/"):
        raise HTTPException(415, "audio/* only")
    data = await request.body()
    if not data or len(data) > MAX_AUDIO_BYTES:
        raise HTTPException(413, "clip empty or too large")
    sha = hashlib.sha256(data).hexdigest()
    path = db.data_dir() / "audio" / f"{sha}.bin"
    if not path.exists():
        path.write_bytes(data)
    conn = tenant(request).conn
    conn.execute("INSERT OR IGNORE INTO audio (sha, mime, bytes, created_at) VALUES (?,?,?,?)",
                 (sha, mime, len(data), datetime.now(timezone.utc).isoformat()))
    conn.commit()
    return {"sha": sha}


@app.get("/api/audio/{sha}")
async def get_audio(sha: str, request: Request):
    if not SHA_RE.match(sha):
        raise HTTPException(400, "bad id")
    row = tenant(request).conn.execute("SELECT mime FROM audio WHERE sha=?", (sha,)).fetchone()
    path = db.data_dir() / "audio" / f"{sha}.bin"
    if not row or not path.exists():
        raise HTTPException(404, "no clip")
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != sha:
        raise HTTPException(409, "clip does not match its hash")
    return Response(data, media_type=row["mime"])


@app.get("/api/ledger")
async def get_ledger(request: Request) -> dict:
    d = tenant(request).dialog
    entries = d.entries()
    v = d.ledger.verify(d.gid)
    names = {m["id"]: d.nm(m["id"]) for m in d.members()}
    out = []
    for e in entries:
        row = e.to_dict()
        row["member_hi"], row["member_en"] = names.get(e.member_id, ("", ""))
        row["valid"] = v.ok or e.seq < (v.broken_seq or 0)
        out.append(row)
    return {"ok": v.ok, "checked": v.checked, "broken_seq": v.broken_seq, "entries": out}


@app.post("/api/phone/call")
async def phone_call(body: PhoneIn, request: Request) -> dict:
    d = tenant(request).dialog
    if body.member_id not in {m["id"] for m in d.members()}:
        raise HTTPException(404, "unknown member")
    say = d.phone_callback(body.member_id)
    return {"say": {"hi": say.hi, "en": say.en}}


@app.post("/api/stt")
async def stt(request: Request):
    mime = request.headers.get("content-type", "audio/webm")
    data = await request.body()
    if len(data) > MAX_AUDIO_BYTES:
        raise HTTPException(413, "clip too large")
    try:
        return await speech.transcribe(data, mime)
    except speech.KeyNotSet:
        return JSONResponse({"error": "key not set", "key": "SARVAM_API_KEY"}, status_code=503)
    except speech.BudgetReached as exc:
        return JSONResponse({"error": str(exc)}, status_code=503)
    except Exception as exc:  # network / provider error: the UI falls back to browser speech
        return JSONResponse({"error": f"speech provider failed: {type(exc).__name__}"}, status_code=502)


@app.post("/api/tts")
async def tts(body: TextIn):
    try:
        audio = await speech.synthesize(body.text)
        return Response(audio, media_type="audio/wav")
    except speech.KeyNotSet:
        return JSONResponse({"error": "key not set", "key": "SARVAM_API_KEY"}, status_code=503)
    except speech.BudgetReached as exc:
        return JSONResponse({"error": str(exc)}, status_code=503)
    except Exception as exc:
        return JSONResponse({"error": f"speech provider failed: {type(exc).__name__}"}, status_code=502)


@app.post("/api/demo/reset")
async def demo_reset(request: Request) -> dict:
    return snapshot(TENANTS.reset(request.state.sid))


@app.post("/api/demo/tamper")
async def demo_tamper(request: Request) -> dict:
    """Public demo only: change one past amount behind the app's back, the way
    someone with raw database access could, so visitors can watch Verify catch it."""
    if not SANDBOX:
        raise HTTPException(403, "Only in sandbox mode. Locally: python -m bolbahi tamper")
    t = tenant(request)
    seq, old, new = db.tamper(t.conn, t.dialog.gid)
    return {"seq": seq, "old": old, "new": new, "state": snapshot(t)}


app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
