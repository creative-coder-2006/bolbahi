import { Voice } from './voice.js';

const $ = (s) => document.querySelector(s);
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
const voice = new Voice();
let clockTimer = null;

function show(id) {
  for (const el of document.querySelectorAll('.pstate')) el.hidden = el.id !== id;
}

async function boot() {
  const s = await (await fetch('/api/state')).json();
  const prefs = JSON.parse(localStorage.getItem('bolbahi.prefs.v2') || '{}');
  const want = prefs.tts || 'auto';
  voice.tts = s.speech.sarvam && (want === 'sarvam' || want === 'auto') ? 'sarvam' : 'browser';
  $('#member').innerHTML = s.members.map((m) =>
    `<option value="${m.id}">${m.display_hi} · ${m.phone_masked}</option>`).join('');
  $('#member').value = '3';
}

$('#missed').addEventListener('click', async () => {
  show('ringing');
  await wait(1800);
  if (!$('#ringing').hidden) answer();
});
$('#answer').addEventListener('click', answer);
$('#hangup').addEventListener('click', hangup);

async function answer() {
  if ($('#ringing').hidden) return;
  show('oncall');
  const start = Date.now();
  clearInterval(clockTimer);
  clockTimer = setInterval(() => {
    const s = Math.floor((Date.now() - start) / 1000);
    $('#clock').textContent = `00:${String(s).padStart(2, '0')}`;
  }, 500);
  $('#captionHi').textContent = '';
  $('#captionEn').textContent = '';
  const r = await fetch('/api/phone/call', {
    method: 'POST', headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ member_id: Number($('#member').value) }),
  });
  const { say } = await r.json();
  $('#captionHi').textContent = say.hi;
  $('#captionEn').textContent = say.en;
  document.querySelector('.pwave').classList.add('on');
  (window.__ev = window.__ev || []).push({ t: Date.now(), type: 'reply_start', hi: say.hi, en: say.en });
  await voice.speak(say.hi);
  window.__ev.push({ t: Date.now(), type: 'reply_end' });
  document.querySelector('.pwave').classList.remove('on');
  await wait(1200);
  if (!$('#oncall').hidden) hangup();
}

function hangup() {
  voice.stopSpeaking();
  clearInterval(clockTimer);
  show('idle');
}

boot();
