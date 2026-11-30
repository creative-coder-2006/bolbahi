// Speech in and out.
//
// Default engine needs no keys: the browser's Web Speech API (hi-IN) for
// recognition and speechSynthesis for the reply. While listening we also record
// the clip with MediaRecorder; its SHA-256 goes into the ledger entry, so every
// rupee has a voice receipt. With SARVAM_API_KEY set on the server, the same
// clip can be transcribed by Sarvam instead, and replies spoken by Sarvam TTS.

const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
const wait = (ms) => new Promise((r) => setTimeout(r, ms));

function pickHindiVoice(voices) {
  const hi = voices.filter((v) => (v.lang || '').toLowerCase().startsWith('hi'));
  return (
    hi.find((v) => /natural|swara|online/i.test(v.name)) ||
    hi.find((v) => /google/i.test(v.name)) ||
    hi[0] ||
    null
  );
}

export class Voice {
  constructor({ onInterim = () => {}, onLevel = () => {}, onStatus = () => {} } = {}) {
    this.onInterim = onInterim;
    this.onLevel = onLevel;
    this.onStatus = onStatus;
    this.stream = null;
    this.ctx = null;
    this.analyser = null;
    this.session = null;
    this.stt = 'browser';
    this.tts = 'browser';
    this.noisy = false;
    this.hiVoice = null;
    if ('speechSynthesis' in window) {
      const pick = () => { this.hiVoice = pickHindiVoice(speechSynthesis.getVoices()); };
      pick();
      speechSynthesis.addEventListener?.('voiceschanged', pick);
    }
  }

  get browserRecognition() { return !!SR; }
  get canListen() { return this.stt === 'sarvam' || !!SR; }

  async mic() {
    if (this.stream) return this.stream;
    this.stream = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
    });
    try {
      this.ctx = new (window.AudioContext || window.webkitAudioContext)();
      const src = this.ctx.createMediaStreamSource(this.stream);
      this.analyser = this.ctx.createAnalyser();
      this.analyser.fftSize = 1024;
      src.connect(this.analyser);
    } catch { /* level meter is optional */ }
    return this.stream;
  }

  /** mode 'hold' keeps listening until stop(); 'auto' ends on its own after speech. */
  async start(mode = 'hold') {
    await this.mic();
    if (this.ctx && this.ctx.state === 'suspended') await this.ctx.resume();
    const s = {
      mode, finals: [], interim: '', alternatives: [], confidence: null, chunks: [],
      sum: 0, n: 0, ended: false, error: null, endPromise: Promise.resolve(),
    };
    this.session = s;

    try {
      const mime = window.MediaRecorder && MediaRecorder.isTypeSupported('audio/webm;codecs=opus')
        ? 'audio/webm;codecs=opus' : '';
      s.rec = new MediaRecorder(this.stream, mime ? { mimeType: mime } : {});
      s.rec.ondataavailable = (e) => { if (e.data && e.data.size) s.chunks.push(e.data); };
      s.rec.start();
    } catch { s.rec = null; }

    if (this.analyser) {
      const buf = new Uint8Array(this.analyser.fftSize);
      const tick = () => {
        if (s.ended) return;
        this.analyser.getByteTimeDomainData(buf);
        let sq = 0;
        for (const v of buf) { const x = (v - 128) / 128; sq += x * x; }
        const rms = Math.sqrt(sq / buf.length);
        s.sum += rms; s.n += 1;
        s.level = rms;
        this.onLevel(rms);
        s.raf = requestAnimationFrame(tick);
      };
      tick();
    }

    if (this.stt === 'browser' && SR) {
      const r = new SR();
      r.lang = 'hi-IN';
      r.interimResults = true;
      r.maxAlternatives = 4;
      r.continuous = mode === 'hold';
      r.onresult = (e) => {
        let interim = '';
        for (let i = e.resultIndex; i < e.results.length; i++) {
          const res = e.results[i];
          if (res.isFinal) {
            s.finals.push(res[0].transcript.trim());
            s.alternatives = Array.from(res).map((a) => ({
              text: a.transcript.trim(), confidence: a.confidence || null,
            }));
            s.confidence = res[0].confidence || null;
          } else {
            interim += res[0].transcript;
          }
        }
        s.interim = interim;
        this.onInterim([...s.finals, interim].join(' ').trim());
      };
      r.onerror = (e) => { s.error = e.error; };
      s.endPromise = new Promise((resolve) => { r.onend = resolve; });
      s.recog = r;
      try { r.start(); } catch { s.error = 'start-failed'; }
    }
    return s;
  }

  _stopRecorder(s) {
    return new Promise((resolve) => {
      if (!s.rec || s.rec.state === 'inactive') return resolve(null);
      s.rec.onstop = () => resolve(s.chunks.length ? new Blob(s.chunks, { type: s.rec.mimeType || 'audio/webm' }) : null);
      try { s.rec.stop(); } catch { resolve(null); }
    });
  }

  /** Stop and collect {text, confidence, alternatives, blob, noise, error}. */
  async stop() {
    const s = this.session;
    if (!s) return null;
    if (s.recog) {
      try { s.recog.stop(); } catch { /* already stopped */ }
      await Promise.race([s.endPromise, wait(2500)]);
    }
    const blob = await this._stopRecorder(s);
    s.ended = true;
    cancelAnimationFrame(s.raf);
    this.onLevel(0);
    if (this.session === s) this.session = null;

    let text = (s.finals.join(' ').trim() || s.interim.trim());
    let { confidence } = s;
    let alternatives = s.finals.length === 1 ? s.alternatives : [];

    if (this.stt === 'sarvam' && blob) {
      this.onStatus('recognizing');
      try {
        const r = await fetch('/api/stt', { method: 'POST', headers: { 'content-type': blob.type || 'audio/webm' }, body: blob });
        if (r.ok) { text = (await r.json()).text || ''; confidence = null; alternatives = []; }
        else s.error = r.status === 503 ? 'key-not-set' : 'stt-failed';
      } catch { s.error = 'stt-failed'; }
    }
    if (this.noisy) confidence = Math.min(confidence ?? 1, 0.6);
    const avg = s.n ? s.sum / s.n : 0;
    return { text, confidence, alternatives, blob, noise: !text && avg > 0.06, error: s.error };
  }

  /** Listen without a button press (after the app asks a question). */
  async listenAuto(maxMs = 7000) {
    const s = await this.start('auto');
    if (s.recog) await Promise.race([s.endPromise, wait(maxMs)]);
    else await this._waitForUtterance(s, maxMs);
    if (this.session !== s) return null; // aborted
    return this.stop();
  }

  /** Sarvam mode has no browser recogniser to say when speech ends, so use the level meter:
   *  end ~0.9 s after the speaker goes quiet, or give up if nobody speaks. */
  _waitForUtterance(s, maxMs) {
    return new Promise((resolve) => {
      const t0 = performance.now();
      let spoke = false;
      let quietSince = null;
      const tick = () => {
        if (this.session !== s) return resolve();
        const now = performance.now();
        const lvl = s.level || 0;
        if (lvl > 0.035) { spoke = true; quietSince = null; }
        else if (spoke) {
          if (quietSince === null) quietSince = now;
          if (now - quietSince > 900) return resolve();
        }
        if (now - t0 > maxMs || (!spoke && now - t0 > 6000)) return resolve();
        setTimeout(tick, 60);
      };
      tick();
    });
  }

  /** Drop the current capture without returning anything. */
  abort() {
    const s = this.session;
    if (!s) return;
    this.session = null;
    s.ended = true;
    cancelAnimationFrame(s.raf);
    this.onLevel(0);
    try { s.recog && s.recog.abort(); } catch { /* ignore */ }
    try { s.rec && s.rec.state !== 'inactive' && s.rec.stop(); } catch { /* ignore */ }
  }

  stopSpeaking() {
    if ('speechSynthesis' in window) speechSynthesis.cancel();
    if (this.audio) {                 // pausing fires no 'ended': settle the speak() promise ourselves
      const a = this.audio;
      this.audio = null;
      a.pause();
      if (a.onended) a.onended();
    }
  }

  async speak(text) {
    if (!text) return;
    this.stopSpeaking();
    if (this.tts === 'sarvam') {
      try {
        const r = await fetch('/api/tts', {
          method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ text }),
        });
        if (r.ok) {
          const url = URL.createObjectURL(await r.blob());
          const a = new Audio(url);
          this.audio = a;
          await new Promise((res) => { a.onended = res; a.onerror = res; a.play().catch(res); });
          URL.revokeObjectURL(url);
          return;
        }
      } catch { /* fall back to the browser voice */ }
    }
    if (!('speechSynthesis' in window)) return;
    const clean = text.replace(/₹/g, '').replace(/\s+/g, ' ');
    await new Promise((resolve) => {
      const u = new SpeechSynthesisUtterance(clean);
      u.lang = 'hi-IN';
      if (this.hiVoice) u.voice = this.hiVoice;
      u.rate = 0.98;
      let done = false;
      const finish = () => { if (!done) { done = true; resolve(); } };
      u.onend = finish;
      u.onerror = finish;
      speechSynthesis.speak(u);
      setTimeout(finish, 3000 + clean.length * 120);
    });
  }
}
