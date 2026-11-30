import { Voice } from './voice.js';

const $ = (s) => document.querySelector(s);
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
const inr = (n) => '₹' + Number(n || 0).toLocaleString('en-IN');
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

async function api(path, body) {
  const opts = body === undefined ? {} : {
    method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body),
  };
  const r = await fetch(path, opts);
  if (!r.ok) throw new Error(`${path} → ${r.status}`);
  return r.json();
}

// ------------------------------------------------------------------ state
// 'auto' = Sarvam when the server has a key, otherwise the browser's own speech.
const prefs = Object.assign(
  { stt: 'auto', tts: 'auto', autoListen: true, noisy: false },
  JSON.parse(localStorage.getItem('bolbahi.prefs.v2') || '{}'),
);
const savePrefs = () => localStorage.setItem('bolbahi.prefs.v2', JSON.stringify(prefs));
const AUTOPILOT = new URLSearchParams(location.search).has('autopilot');
const EV = (window.__ev = window.__ev || []);
const mark = (type, data = {}) => { if (AUTOPILOT) EV.push({ t: Date.now(), type, ...data }); };
if (AUTOPILOT) prefs.autoListen = false;   // recording mode: clips are fed in by the recorder

let S = null;                 // last server snapshot
let busy = false;             // a turn is being processed
let holding = false;          // mic button held down
let listenSeq = 0;            // cancels auto-listen loops
let timerState = null;        // objection window
let speakingNow = false;      // the app is reading something out
let touring = false;          // the guided meeting is playing (mic stays closed)
const prevStatus = {};

const mic = $('#mic');
const voice = new Voice({
  onInterim: (t) => caption(t || 'सुन रही हूँ…', true),
  onLevel: (l) => mic.style.setProperty('--level', `${6 + Math.min(28, l * 180)}px`),
  onStatus: (st) => { if (st === 'recognizing') caption('पहचान रहे हैं… · Recognising'); },
});

function applyPrefs() {
  const sarvam = !!(S && S.speech && S.speech.sarvam);
  const pick = (v) => (v === 'auto' ? (sarvam ? 'sarvam' : 'browser') : v);
  voice.stt = pick(prefs.stt) === 'sarvam' && sarvam ? 'sarvam' : 'browser';
  voice.tts = pick(prefs.tts) === 'sarvam' && sarvam ? 'sarvam' : 'browser';
  voice.noisy = prefs.noisy;
}

// ----------------------------------------------------------------- render
const AVATAR = ['#2E3192', '#E8590C', '#1F8A4C', '#9C36B5', '#0B7285', '#C2255C',
  '#5F3DC4', '#D9480F', '#2B8A3E', '#1864AB', '#A61E4D', '#5C940D'];
const TYPE = {
  opening_cash: ['शुरुआती कैश', 'Opening cash'], opening_savings: ['पुरानी बचत', 'Opening savings'],
  opening_loan: ['पुराना लोन', 'Opening loan'], meeting_open: ['बैठक शुरू', 'Meeting opened'],
  attendance: ['हाज़िरी', 'Attendance'], savings: ['बचत', 'Savings'], repayment: ['किस्त', 'Instalment'],
  loan_out: ['लोन दिया', 'Loan given'], reversal: ['उलटी एंट्री', 'Reversal'], loan_held: ['लोन रोका', 'Loan held'],
  cash_count: ['कैश गिनती', 'Cash count'], meeting_sealed: ['मोहर', 'Meeting sealed'],
};

function render() {
  if (!S) return;
  const g = S.group;
  $('#groupName').textContent = `${g.name_hi} · ${g.village_hi}`;
  document.title = `BolBahi · ${g.name_en}`;

  const mc = $('#meetingChip');
  mc.className = 'chip' + (S.meeting.open ? ' live' : '');
  mc.textContent = S.meeting.open ? 'बैठक चालू · Meeting open' : 'कोई बैठक नहीं · No meeting';

  const lc = $('#ledgerChip');
  lc.className = 'chip chip-btn ' + (S.ledger.ok ? 'ok' : 'bad');
  lc.textContent = S.ledger.ok ? `✓ बही सत्यापित · ${S.ledger.entries} entries`
    : `⚠ छेड़छाड़ मिली · entry #${S.ledger.broken_seq}`;

  const sar = S.speech.sarvam;
  $('#engineBadge').textContent =
    `🎙 ${voice.stt === 'sarvam' ? 'Sarvam ' + S.speech.stt_model : 'Browser hi-IN'} · ` +
    `🔊 ${voice.tts === 'sarvam' ? 'Sarvam ' + S.speech.tts_model : 'Browser'}`;
  $('#engineBadge').title = sar ? 'Sarvam key found on the server' : 'Sarvam: key not set (optional). Browser speech needs no key.';

  const t = S.totals;
  $('#stats').innerHTML = [
    stat('हाज़िरी', 'Present', `${t.present}/${t.members}`, S.meeting.open ? 'आज की बैठक' : 'बैठक शुरू नहीं'),
    stat('आज की बचत', 'Savings today', inr(t.savings), ''),
    stat('किस्त', 'Instalments', inr(t.repayments), `ब्याज ${inr(t.interest)}`),
    stat('नया लोन', 'Loans out', inr(t.loans), ''),
    stat('हाथ में कैश', 'Cash in hand', inr(t.cash), 'बही के हिसाब से · per the books', 'cash'),
  ].join('');

  $('#memberGrid').innerHTML = S.members.map(card).join('');
  for (const m of S.members) {
    if (m.status === 'locked' && prevStatus[m.id] && prevStatus[m.id] !== 'locked') {
      const el = document.querySelector(`[data-member="${m.id}"]`);
      el && el.classList.add('flash');
    }
    prevStatus[m.id] = m.status;
  }

  renderLog();
  renderChoices(S.choices);
}

function stat(hi, en, value, sub, cls = '') {
  return `<div class="stat ${cls}"><div class="label"><b>${hi}</b> · ${en}</div>
    <div class="value">${value}</div><div class="sub">${sub}</div></div>`;
}

function card(m) {
  const today = m.today.map((e) => `<span class="tag ${e.type}">${TYPE[e.type][0]} ${inr(e.amount)}</span>`).join('');
  const present = m.present && !m.today.length ? '<span class="tag present">हाज़िर</span>' : '';
  const role = m.role === 'leader' ? '<span class="role">अध्यक्ष</span>'
    : m.role === 'treasurer' ? '<span class="role">कोषाध्यक्ष</span>' : '';
  return `<article class="card ${m.status}" data-member="${m.id}">
    <span class="num">#${m.number}</span>
    <div class="card-top">
      <div class="avatar" style="background:${AVATAR[(m.number - 1) % AVATAR.length]}">${esc(m.name_hi[0])}</div>
      <div class="who"><div class="hi">${esc(m.display_hi)}${role}</div><div class="en">${esc(m.display_en)}</div></div>
    </div>
    <div class="bal"><span>बचत <b>${inr(m.savings)}</b></span>${m.loan ? `<span class="loan">लोन <b>${inr(m.loan)}</b></span>` : ''}</div>
    <div class="today">${today}${present}</div>
  </article>`;
}

function renderLog(pending) {
  const log = $('#log');
  const items = S.log.map((t) => t.who === 'user'
    ? `<div class="bubble user"><div class="hi">${esc(t.text)}</div><div class="meta">${t.source === 'button' ? '👆 बटन' : t.source === 'typed' ? '⌨ लिखा' : t.source === 'guided' ? '▶ guided demo' : '🎙 बोला'}${t.confidence != null && t.source === 'voice' ? ` · confidence ${Number(t.confidence).toFixed(2)}` : ''}</div></div>`
    : `<div class="bubble bot ${t.tone}"><div class="hi">${esc(t.hi)}</div><div class="en">${esc(t.en)}</div></div>`);
  if (pending) items.push(`<div class="bubble user"><div class="hi">${esc(pending)}</div><div class="meta">…</div></div>`);
  if (!items.length) {
    log.innerHTML = `<div class="empty"><b>माइक दबाकर बोलिए:<br>"मीटिंग शुरू करो"</b>
      Hold the mic (or Space) and say <i>"meeting shuru karo"</i>. No mic? Press ⌨ or open <b>?</b> to try lines by tapping.</div>`;
    return;
  }
  log.innerHTML = items.join('');
  requestAnimationFrame(() => { log.scrollTop = log.scrollHeight; });
}

function renderChoices(choices) {
  $('#choices').innerHTML = (choices || []).map((c, i) =>
    `<button class="choice" data-choice="${i}">${esc(c.hi)}<small>${esc(c.en)}</small></button>`).join('');
}

function caption(text, listening = false) {
  const c = $('#caption');
  c.textContent = text || '';
  c.classList.toggle('listening', listening);
}

function toast(msg, ms = 3200) {
  const t = $('#toast');
  t.textContent = msg;
  t.classList.add('show');
  clearTimeout(toast._t);
  toast._t = setTimeout(() => t.classList.remove('show'), ms);
}

// ------------------------------------------------------------ the loop
async function send(u, blob) {
  if (touring && u.source !== 'guided') stopTour();   // the visitor took over
  cancelAuto();
  voice.stopSpeaking();
  if (!u.text || !u.text.trim()) return;
  busy = true;
  mic.classList.add('busy');
  caption(u.text);
  renderLog(u.text);
  renderChoices([]);
  let audio_sha = null;
  if (blob && blob.size > 800) {
    try {
      const r = await fetch('/api/audio', { method: 'POST', headers: { 'content-type': blob.type || 'audio/webm' }, body: blob });
      if (r.ok) audio_sha = (await r.json()).sha;
    } catch { /* the entry still works without its clip */ }
  }
  try {
    const resp = await api('/api/utterance', { ...u, audio_sha });
    busy = false;
    mic.classList.remove('busy');
    await applyTurn(resp);
  } catch (e) {
    busy = false;
    mic.classList.remove('busy');
    toast('सर्वर से जवाब नहीं आया · Server error');
    console.error(e);
  }
}

async function event(type) {
  busy = true;
  let resp;
  try { resp = await api('/api/event', { type }); } finally { busy = false; }
  await applyTurn(resp);
}

async function applyTurn({ turn, state }) {
  S = state;
  render();
  stopTimer();
  if (turn.say) {
    caption('');
    mic.classList.add('speaking');
    speakingNow = true;
    mark('reply_start', { hi: turn.say.hi, en: turn.say.en });
    await voice.speak(turn.say.hi);
    mark('reply_end');
    speakingNow = false;
    mic.classList.remove('speaking');
  }
  if (turn.timer) startTimer(turn.timer);
  else if (turn.listen && prefs.autoListen && voice.canListen && !touring) autoListen();
}

async function autoListen() {
  const my = ++listenSeq;
  await wait(250);
  if (my !== listenSeq || holding || busy) return;
  caption('सुन रही हूँ…', true);
  mic.classList.add('on');
  let res = null;
  try { res = await voice.listenAuto(7000); } catch (e) { micDenied(e); }
  mic.classList.remove('on');
  if (my !== listenSeq) return;
  caption('');
  await heard(res, true);
}

function cancelAuto() {
  listenSeq++;
  voice.abort();
  mic.classList.remove('on');
}

async function heard(res, auto = false) {
  if (!res) return;
  if (res.error === 'not-allowed') return micDenied();
  if (res.error === 'key-not-set' || res.error === 'stt-failed') {
    toast("Sarvam is unavailable right now, so I switched to the browser's speech. Please say it again.", 5000);
    prefs.stt = 'browser'; prefs.tts = 'browser'; savePrefs(); applyPrefs(); render();
    if (!res.text) { caption('फिर से बोलिए · Please say it again'); return; }
  }
  if (res.text) return send({ text: res.text, confidence: res.confidence, alternatives: res.alternatives, source: 'voice' }, res.blob);
  if (res.noise) return event('noise');
  if (S && !['idle', 'open'].includes(S.mode)) return event('silence');
  if (!auto) caption('कुछ सुनाई नहीं दिया। फिर से दबाकर बोलिए।');
}

function micDenied() {
  toast('माइक की अनुमति दीजिए · Allow the microphone (or type with ⌨)', 5000);
  $('#typeRow').hidden = false;
}

// ------------------------------------------------- hold to talk
async function beginHold() {
  if (touring) stopTour();
  if (holding || busy) return;
  if (!voice.canListen) {
    toast('इस ब्राउज़र में आवाज़ पहचान नहीं है। Chrome/Edge खोलें या ⌨ से लिखें।', 5000);
    $('#typeRow').hidden = false;
    return;
  }
  cancelAuto();
  voice.stopSpeaking();
  holding = true;
  mic.classList.add('on');
  caption('सुन रही हूँ…', true);
  try { await voice.start('hold'); } catch (e) { holding = false; mic.classList.remove('on'); caption(''); micDenied(e); }
}

async function endHold() {
  if (!holding) return;
  holding = false;
  await wait(350);              // let the last syllable reach the recogniser
  mic.classList.remove('on');
  const res = await voice.stop();
  caption('');
  if (timerState && !(res && res.text)) { resumeTimerListening(); return; }
  if (timerState) stopTimer();
  await heard(res);
}

mic.addEventListener('pointerdown', (e) => { e.preventDefault(); mic.setPointerCapture?.(e.pointerId); beginHold(); });
['pointerup', 'pointercancel'].forEach((ev) => mic.addEventListener(ev, endHold));
mic.addEventListener('contextmenu', (e) => e.preventDefault());

const typing = () => ['INPUT', 'SELECT', 'TEXTAREA'].includes(document.activeElement?.tagName) || document.querySelector('dialog[open]');
document.addEventListener('keydown', (e) => {
  if (e.code === 'Space' && !e.repeat && !typing()) { e.preventDefault(); beginHold(); }
});
document.addEventListener('keyup', (e) => {
  if (e.code === 'Space' && !typing()) { e.preventDefault(); endHold(); }
});

// --------------------------------------------- objection window
function startTimer({ seconds, event: ev }) {
  mark('timer_start', { seconds });
  const ring = $('#timerRing');
  const circle = ring.querySelector('circle');
  const total = seconds * 1000;
  const end = Date.now() + total;
  timerState = { end, ev };
  ring.classList.add('on');
  const tick = () => {
    if (!timerState) return;
    const left = Math.max(0, timerState.end - Date.now());
    circle.style.strokeDashoffset = String(339.3 * (1 - left / total));
    $('#timerLabel').textContent = `आपत्ति के लिए ${Math.ceil(left / 1000)} सेकंड`;
    if (left <= 0) {
      const e2 = timerState.ev;
      stopTimer();
      cancelAuto();
      event(e2);
      return;
    }
    timerState.raf = requestAnimationFrame(tick);
  };
  tick();
  resumeTimerListening();
}

async function resumeTimerListening() {
  if (!voice.canListen || AUTOPILOT || touring) return;
  const my = ++listenSeq;
  while (timerState && my === listenSeq) {
    mic.classList.add('on');
    caption('आपत्ति हो तो बोलिए… · Speak to object', true);
    let res = null;
    try { res = await voice.listenAuto(Math.max(1000, timerState.end - Date.now())); } catch { break; }
    mic.classList.remove('on');
    if (my !== listenSeq || !timerState) return;
    if (res && res.text) { stopTimer(); caption(''); return send({ text: res.text, confidence: res.confidence, alternatives: res.alternatives, source: 'voice' }, res.blob); }
  }
}

function stopTimer() {
  if (!timerState) return;
  cancelAnimationFrame(timerState.raf);
  timerState = null;
  $('#timerRing').classList.remove('on');
  $('#timerLabel').textContent = '';
  caption('');
}

// --------------------------------------------------- choices & typing
$('#choices').addEventListener('click', (e) => {
  const b = e.target.closest('[data-choice]');
  if (!b || busy) return;
  const c = S.choices[Number(b.dataset.choice)];
  stopTimer();
  send({ text: c.say, confidence: 1, source: 'button' });
});

$('#typeToggle').addEventListener('click', () => {
  const row = $('#typeRow');
  row.hidden = !row.hidden;
  if (!row.hidden) $('#typeInput').focus();
});
$('#typeRow').addEventListener('submit', (e) => {
  e.preventDefault();
  const v = $('#typeInput').value.trim();
  if (!v || busy) return;
  $('#typeInput').value = '';
  stopTimer();
  send({ text: v, confidence: prefs.noisy ? 0.6 : 1, source: 'typed' });
});

// ---------------------------------------------------------- sheets
document.querySelectorAll('dialog [data-close]').forEach((b) => b.addEventListener('click', () => b.closest('dialog').close()));
document.querySelectorAll('dialog').forEach((d) => d.addEventListener('click', (e) => { if (e.target === d) d.close(); }));

const HELP = [
  ['बैठक · Meeting', [['BolBahi, मीटिंग शुरू करो', 'Start the meeting'], ['मीटिंग बंद करो', 'Seal and close (after the cash count)']]],
  ['हाज़िरी · Attendance', [['सब हाज़िर, सावित्री और लक्ष्मी नहीं आईं', 'Everyone except two'], ['सुनीता, नंबर तीन, हाज़िर', 'One member, by number']]],
  ['बचत · Savings', [['रेखा, सौ रुपये बचत', 'One member'], ['बाकी सबने सौ-सौ जमा किए, गीता ने पचास', 'Everyone else, with one exception'], ['सुनीता, सौ रुपये बचत', 'Two Sunitas: it asks which']]],
  ['किस्त · Instalments', [['रेखा की किस्त पाँच सौ', 'Splits interest and principal'], ['Rekha ki EMI 500', 'Hinglish works too']]],
  ['लोन · Loans', [['मीना को दो हज़ार, दस महीने, बच्चे की फीस', '10-second objection window'], ['कमला को एक हज़ार, दस महीने', "Leader's loan needs two named 'haan'"], ['शांति को पाँच हज़ार', 'Blocked by the group rules']]],
  ['सुधार · Fixing mistakes', [['गलती, रेखा का सौ नहीं, दो सौ', 'Reversal + new entry, never an edit'], ['नहीं, दो सौ', 'Say "no" with the right amount'], ['रद्द', 'Cancel the pending entry']]],
  ['हिसाब · Balances & cash', [['सुनीता का कितना जमा है?', 'Balance of one member'], ['हिसाब सुनाओ', "Today's totals and the blind cash count"], ['साढ़े सात सौ', 'Hindi fractions: 750']]],
];
$('#helpList').innerHTML = HELP.map(([title, lines]) => `<div><h4>${title}</h4>${lines.map(([hi, en]) =>
  `<button data-say="${esc(hi)}"><div class="hi">${esc(hi)}</div><div class="en">${esc(en)}</div></button>`).join('')}</div>`).join('');
$('#helpList').addEventListener('click', (e) => {
  const b = e.target.closest('[data-say]');
  if (!b || busy) return;
  $('#helpSheet').close();
  stopTimer();
  send({ text: b.dataset.say, confidence: prefs.noisy ? 0.6 : 1, source: 'typed' });
});
$('#helpBtn').addEventListener('click', () => $('#helpSheet').showModal());

// ------------------------------------------- start here: guided meeting
// A full weekly meeting, sent line by line through the same dialog as a spoken
// sentence, so a visitor with no microphone (or no Hindi) can watch every feature.
const TOUR = [
  ['बोलबही, मीटिंग शुरू करो।', 'BolBahi, meeting shuru karo.', 'BolBahi, start the meeting.', 'Start', 'One shared phone runs the whole meeting.'],
  ['सब हाज़िर, सावित्री और लक्ष्मी नहीं आईं।', 'Sab haazir, Savitri aur Lakshmi nahi aayi.', "Everyone's here except Savitri and Lakshmi.", 'Attendance', 'One sentence marks all 12 members.'],
  ['रेखा, सौ रुपये बचत।', 'Rekha, sau rupaye bachat.', 'Rekha, ₹100 savings.', 'Read back first', 'Her card turns yellow while the group hears it read back.'],
  ['हाँ।', 'Haan.', 'Yes.', 'Locked by "haan"', 'Nothing is saved until the group says haan.'],
  ['सुनीता, सौ रुपये बचत।', 'Sunita, sau rupaye bachat.', 'Sunita, ₹100 savings.', 'Same name?', 'There are two Sunitas, so it asks instead of guessing.'],
  ['रमेश जी वाली।', 'Ramesh ji wali.', 'The one married to Ramesh ji.', 'Same name?', 'Answered the way the group really says it: by her husband\'s name.'],
  ['हाँ।', 'Haan.', 'Yes.', 'Locked', 'Saved only after the group agrees.'],
  ['बाकी सबने सौ-सौ जमा किए, गीता ने पचास।', 'Baaki sabne sau-sau jama kiye, Geeta ne pachaas.', 'Everyone else saved ₹100 each, Geeta ₹50.', 'One sentence', 'Eight entries at once, with one exception.'],
  ['हाँ।', 'Haan.', 'Yes.', 'Locked', 'All eight saved together.'],
  ['गलती, रेखा का सौ नहीं, दो सौ।', 'Galti, Rekha ka sau nahi, do sau.', "Mistake: Rekha's was ₹200, not ₹100.", 'A mistake', 'Never edited: the old entry is reversed and a new one added.'],
  ['हाँ।', 'Haan.', 'Yes.', 'Corrected', 'Both the reversal and the fix stay in the ledger.'],
  ['रेखा की किस्त पाँच सौ।', 'Rekha ki kisht paanch sau.', "Rekha's loan instalment, ₹500.", 'Loan instalment', 'Interest and principal are worked out by code, not by AI.'],
  ['हाँ।', 'Haan.', 'Yes.', 'Locked', 'Her loan balance drops on her card.'],
  ['मीना को दो हज़ार, दस महीने, बच्चे की फ़ीस।', 'Meena ko do hazaar, das mahine, bachche ki fees.', '₹2,000 to Meena, 10 months, for school fees.', 'New loan', 'Group rules are checked first, then anyone can object for 10 seconds.'],
  ['हिसाब सुनाओ।', 'Hisaab sunao.', "Read out today's totals.", 'Blind cash count', 'It asks how much cash is in hand before saying what the books expect.'],
  ['सात सौ।', 'Saat sau.', '₹700.', 'Blind cash count', 'A ₹50 gap is caught on the spot.'],
  ['साढ़े सात सौ।', 'Saadhe saat sau.', '₹750.', 'Recounted', 'Hindi fractions work: saadhe saat sau is ₹750. Cash matches the books.'],
  ['मीटिंग बंद करो।', 'Meeting band karo.', 'Close the meeting.', 'Sealed', 'The day is sealed into the hash chain. Open the ledger chip to check it.'],
];

function openGuide() {
  const g = S.group;
  const members = (S.members || []).length || 12;
  $('#guideData').innerHTML = (S.sandbox
    ? `Your own demo group is loaded: <b>${esc(g.name_en || g.name_hi)}</b>, ${members} members with savings and loans. Only you see it; other visitors get their own copy.`
    : `Demo group loaded: <b>${esc(g.name_en || g.name_hi)}</b>, ${members} members with savings and loans.`);
  $('#guideSpeech').textContent = S.speech.sarvam
    ? 'Speech: Sarvam AI (listening and speaking) on this server, with your browser\'s free Hindi speech as the automatic fallback.'
    : 'Speech: your browser\'s free Hindi speech (Chrome or Edge). No API key is needed; Sarvam is an optional upgrade.';
  $('#guideSheet').showModal();
}

function showTourStep(i) {
  const [, roman, en, title, note] = TOUR[i];
  $('#tourStep').textContent = `${i + 1}/${TOUR.length}`;
  $('#tourTitle').textContent = title;
  $('#tourNote').textContent = note;
  $('#tourSaid').textContent = `Said to the app: “${roman}” (${en})`;
}

function stopTour() {
  touring = false;
  $('#tourBar').hidden = true;
}

async function runTour() {
  $('#guideSheet').close();
  if (touring) return;
  if (!S.sandbox && !confirm('The guided meeting starts from fresh demo data. Reset this demo group first?')) return;
  stopTimer(); cancelAuto(); voice.stopSpeaking();
  S = await api('/api/demo/reset', {});
  render();
  touring = true;
  $('#tourBar').hidden = false;
  const settled = async () => { do { await wait(200); } while (touring && (busy || speakingNow || timerState)); };
  for (let i = 0; i < TOUR.length && touring; i++) {
    showTourStep(i);
    await wait(1100);                        // time to read the step before it is "said"
    if (!touring) break;
    await send({ text: TOUR[i][0], confidence: 1, source: 'guided' });
    await settled();
    await wait(500);
  }
  const finished = touring;
  stopTour();
  if (finished) toast('Guided meeting done. Tap the ✓ ledger chip to see every entry and verify the hash chain.', 8000);
}

$('#guideBtn').addEventListener('click', openGuide);
$('#tourBtn').addEventListener('click', runTour);
$('#tourStop').addEventListener('click', () => { stopTour(); stopTimer(); voice.stopSpeaking(); });
$('#speakBtn').addEventListener('click', () => {
  $('#guideSheet').close();
  caption('🎙 बटन दबाकर बोलिए: “बोलबही, मीटिंग शुरू करो” · Hold the mic and say “BolBahi, meeting shuru karo”');
  if (!voice.canListen) $('#typeRow').hidden = false;
});

$('#ledgerChip').addEventListener('click', openLedger);
async function openLedger() {
  const L = await api('/api/ledger');
  const banner = $('#verifyBanner');
  banner.className = 'verify ' + (L.ok ? 'ok' : 'bad');
  banner.innerHTML = L.ok
    ? `<span>✓ हैश-श्रृंखला सही है · Hash chain verified: ${L.checked} entries, none altered</span><code>head ${esc(S.ledger.head.slice(0, 16))}…</code>`
    : `<span>⚠ छेड़छाड़ मिली · Entry #${L.broken_seq} was changed after it was written. The ${L.checked} entries before it are intact.</span>`;
  const reversed = new Set(L.entries.filter((e) => e.type === 'reversal').map((e) => e.meta.reverses));
  const rows = L.entries.slice().reverse().map((e) => {
    const [thi, ten] = TYPE[e.type] || [e.type, ''];
    let who = esc(e.member_hi);
    if (e.type === 'attendance') who = `${e.meta.present.length} हाज़िर${e.meta.absent.length ? `, ${e.meta.absent.length} नहीं` : ''}`;
    let amt = e.amount ? inr(e.amount) : '';
    if (e.type === 'repayment') amt += `<br><small>ब्याज ${inr(e.meta.interest)} · मूल ${inr(e.meta.principal)}</small>`;
    if (e.type === 'cash_count') amt = `${inr(e.meta.counted)}<br><small>बही ${inr(e.meta.expected)}${e.meta.variance ? ` · अंतर ${inr(e.meta.variance)}` : ' ✓'}</small>`;
    if (e.type === 'reversal') amt = '−' + inr(e.amount) + `<br><small>#${e.meta.reverses}</small>`;
    const said = e.transcript ? `“${esc(e.transcript)}”${e.confidence != null ? ` <small>(${e.confidence})</small>` : ''}` : (e.meta.source ? esc(e.meta.source) : '');
    const play = e.audio_sha ? `<button class="play" data-audio="${e.audio_sha}">▶ आवाज़</button>` : '';
    const time = new Date(e.ts).toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' });
    return `<tr class="${reversed.has(e.seq) ? 'reversed' : ''} ${e.valid ? '' : 'invalid'}">
      <td>#${e.seq}</td><td>${time}</td><td><span class="type">${thi}</span><br><small>${ten}</small></td>
      <td>${who}</td><td class="amt">${amt}</td><td class="said">${said}</td><td>${play}</td>
      <td><code>${e.hash.slice(0, 10)}…</code></td></tr>`;
  }).join('');
  $('#ledgerTable').innerHTML = `<thead><tr><th>#</th><th>समय</th><th>प्रकार</th><th>सदस्य</th><th style="text-align:right">रकम</th><th>कहा गया · words spoken</th><th>रसीद</th><th>hash</th></tr></thead><tbody>${rows}</tbody>`;
  $('#ledgerSheet').showModal();
}
$('#ledgerTable').addEventListener('click', (e) => {
  const b = e.target.closest('[data-audio]');
  if (b) new Audio(`/api/audio/${b.dataset.audio}`).play().catch(() => toast('Clip could not be played'));
});

$('#settingsBtn').addEventListener('click', () => {
  const sar = S.speech.sarvam;
  $('#sttEngine').value = voice.stt;
  $('#ttsEngine').value = voice.tts;
  for (const sel of ['#sttEngine', '#ttsEngine']) $(sel).querySelector('[value="sarvam"]').disabled = !sar;
  $('#sttNote').textContent = sar ? `Sarvam key found on the server: ${S.speech.stt_model} for listening, ${S.speech.tts_model} (${S.speech.tts_speaker}) for speaking.`
    : 'Sarvam: key not set (add SARVAM_API_KEY to .env). Browser speech works without any key.';
  $('#sandboxNote').textContent = S.sandbox
    ? 'Public demo: this group is yours alone. Other visitors get their own copy, and it resets when the server restarts.'
    : 'Shared ledger: everyone using this server sees the same group.';
  $('#autoListen').checked = prefs.autoListen;
  $('#noisy').checked = prefs.noisy;
  $('#settingsSheet').showModal();
});
$('#sttEngine').addEventListener('change', (e) => { prefs.stt = e.target.value; savePrefs(); applyPrefs(); render(); });
$('#ttsEngine').addEventListener('change', (e) => { prefs.tts = e.target.value; savePrefs(); applyPrefs(); render(); });
$('#autoListen').addEventListener('change', (e) => { prefs.autoListen = e.target.checked; savePrefs(); });
$('#noisy').addEventListener('change', (e) => { prefs.noisy = e.target.checked; savePrefs(); applyPrefs(); });
$('#tamperBtn').addEventListener('click', async () => {
  const r = await fetch('/api/demo/tamper', { method: 'POST' });
  if (!r.ok) {
    toast('On the public demo only. Locally run: docker compose exec bolbahi python -m bolbahi tamper', 6000);
    return;
  }
  const res = await r.json();
  S = res.state;
  render();
  $('#settingsSheet').close();
  toast(`Entry #${res.seq} changed from ₹${res.old} to ₹${res.new} directly in the database. Open the ledger.`, 6000);
});
$('#resetBtn').addEventListener('click', async () => {
  if (!confirm('Reset the demo group to its starting balances? This clears all meetings.')) return;
  stopTimer(); cancelAuto(); voice.stopSpeaking();
  S = await api('/api/demo/reset', {});
  render();
  $('#settingsSheet').close();
  toast('Demo data reset');
});

// ------------------------------------------------- recording mode
// Used only to record the demo video: the presenter's recorded clip goes through the
// same path as a live microphone (upload, Sarvam speech-to-text, the dialog).
if (AUTOPILOT) {
  window.bolbahiAutopilot = {
    async say(url) {
      cancelAuto();
      voice.stopSpeaking();
      const blob = await (await fetch(url)).blob();
      const audio = new Audio(URL.createObjectURL(blob));
      await new Promise((r) => { audio.onloadedmetadata = r; audio.onerror = r; });
      mic.classList.add('on');
      caption('सुन रही हूँ…', true);
      mark('mic_on', { url });
      await wait(Math.max(400, (audio.duration || 1) * 1000));
      mark('mic_off');
      mic.classList.remove('on');
      caption('पहचान रहे हैं… · Recognising');
      const r = await fetch('/api/stt', { method: 'POST', headers: { 'content-type': blob.type || 'audio/wav' }, body: blob });
      const text = r.ok ? (await r.json()).text : '';
      await send({ text, confidence: null, alternatives: [], source: 'voice' }, blob);
      return text;
    },
    state: () => ({ busy, speaking: speakingNow, timer: !!timerState, mode: S && S.mode }),
  };
}

// ------------------------------------------------------------------ boot
(async function boot() {
  const dock = document.querySelector('.dock');
  const fitDock = () => document.documentElement.style.setProperty('--dock-h', `${dock.offsetHeight}px`);
  if (window.ResizeObserver) new ResizeObserver(fitDock).observe(dock);
  fitDock();
  S = await api('/api/state');
  applyPrefs();
  render();
  if (!voice.browserRecognition && voice.stt === 'browser') {
    $('#typeRow').hidden = false;
    caption('इस ब्राउज़र में आवाज़ पहचान नहीं। Chrome या Edge में खोलें, या नीचे लिखें।');
  }
  if (!AUTOPILOT && !localStorage.getItem('bolbahi.guide.v1')) {   // first visit: show "Start here"
    localStorage.setItem('bolbahi.guide.v1', '1');
    openGuide();
  }
  setInterval(async () => {       // keep in sync if another device or the phone page changes things
    if (busy || holding || timerState) return;
    try {
      const fresh = await api('/api/state');
      if (fresh.ledger.head !== S.ledger.head || fresh.ledger.ok !== S.ledger.ok) { S = fresh; render(); }
    } catch { /* offline */ }
  }, 5000);
})();
