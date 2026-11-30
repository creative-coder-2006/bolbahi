# बोलबही BolBahi

**The self-help group ledger you speak to, and that speaks back.**

Every week, 10 to 15 women in a self-help group (SHG) sit in a circle and say their money out loud: *"Rekha, sau rupaye bachat."* Today one literate member writes it into paper registers, and later an e-bookkeeper re-types it into the government's LokOS app. Everyone else has to trust the pen.

BolBahi listens to the meeting on one shared phone, writes each entry itself, reads it back, and locks it only when the group says **"haan"**. Any member, even one who cannot read, can give a missed call and hear her own balance.

> Built for the Scaler × Wispr Flow hackathon *India Runs on Voice*, track **Livelihoods and small business**.

**▶ Live demo: https://suryar999-bolbahi.hf.space** (Chrome or Edge) · **Demo video:** https://youtu.be/jvCi0WryXkY · **Code:** https://github.com/creative-coder-2006/bolbahi · **Pitch deck:** [docs/BolBahi-Pitch-Deck.pdf](docs/BolBahi-Pitch-Deck.pdf). Every visitor gets a private demo group, already loaded with 12 members and their savings and loans.

* **No microphone, or no Hindi?** The **Start here** guide opens on your first visit: **▶ Watch a guided meeting** plays a full 18-step meeting through the real app in about three minutes (attendance, savings, a same-name question, a correction, a loan with its objection window, the blind cash count, the seal).
* **Want to speak?** Allow the microphone, hold the mic button (or Space) and say *"BolBahi, meeting shuru karo"*. Press **?** for lines to say or tap.
* **Then check** the ✓ ledger chip (every entry, the words spoken, a voice receipt and its hash), **⚙ Settings → Simulate tampering** (the ledger points at the changed entry), and **📞 फ़ोन** (a missed call reads back one member's balance).

| | |
|---|---|
| **Who** | 10.13 crore women in 94.4 lakh SHGs (DAY-NRLM, Nov 2026). They borrowed Rs 2.08 lakh crore from banks in FY25. |
| **Problem** | Up-to-date books are one of the five rules for bank credit, yet one field study found only 15% of SHGs had complete, accurate records. Female literacy is about 62 to 65% in rural Rajasthan, MP and Bihar (PLFS 2023-24). |
| **Why voice** | The meeting is already spoken. The bookkeeper is a human keyboard. Voice removes the gatekeeper, and read-back lets women who cannot read check their own money. |

---

## Run it (no keys needed)

```bash
docker compose up --build
```

Open **http://localhost:8080** in **Chrome or Edge**, allow the microphone, **hold the mic button** (or hold **Space**) and speak Hindi.

* No `.env` file and no API keys are needed. Speech uses the browser's built-in Hindi recogniser and voice.
* With `SARVAM_API_KEY` in `.env`, Sarvam (saaras:v3 to listen, bulbul:v3 to speak) becomes the default and works in any browser.
* No microphone? Press **▶ Start here → Watch a guided meeting**, type with **⌨ लिखें**, or open **?** and tap any example line.
* **⚙ Settings → Reset demo data** returns the demo group to its starting balances.
* The member's phone screen is at **http://localhost:8080/phone.html**.

Without Docker:

```bash
python -m venv .venv && .venv/bin/pip install -r requirements.txt   # Windows: .venv\Scripts\pip
.venv/bin/uvicorn bolbahi.app:app --port 8080
```

---

## The core flow, end to end

The demo group is *Durga Mahila Samooh, Sitapur*: 12 members, ₹100 savings per meeting, 2% monthly interest, and opening balances migrated from the paper register. Two members are both called **Sunita** on purpose.

| # | Someone says | BolBahi says back |
|---|---|---|
| 1 | *BolBahi, meeting shuru karo* | दुर्गा महिला समूह की बैठक शुरू। हाज़िरी बोलिए… |
| 2 | *Sab haazir, Savitri aur Lakshmi nahi aayi* | 12 में से 10 हाज़िर। सावित्री और लक्ष्मी नहीं आईं। |
| 3 | *Rekha, sau rupaye bachat* | रेखा, बचत, सौ रुपये। सही है? → **"haan"** locks it ✓ |
| 4 | *Baaki sabne sau-sau jama kiye, Geeta ne pachaas* | 8 सदस्य सौ-सौ, गीता पचास। कुल 850 रुपये। सही है? |
| 5 | *Galti, Rekha ka sau nahi, do sau* | रेखा की बचत: 100 की जगह 200। पुरानी एंट्री उलटी होगी, नई जुड़ेगी। सही है? |
| 6 | *Rekha ki kisht paanch sau* | रेखा, किस्त 500: ब्याज 40, मूल 460। बाकी लोन 1,540। सही है? |
| 7 | *Meena ko do hazaar, das mahine, bachche ki fees* | मीना को 2,000 रुपये, दस महीने, 2% ब्याज… **कोई आपत्ति हो तो अभी बोलिए।** (10-second objection window) |
| 8 | *Hisaab sunao* | Today's totals, then a **blind cash count**: हाथ में कितने रुपये हैं? |
| 9 | *Saat sau* | हिसाब 750 कहता है, आपने 700 बताया। 50 रुपये का अंतर। दोबारा गिनें? |
| 10 | *Haan… saadhe saat sau* | हिसाब मिल गया: 750 रुपये। |
| 11 | *Meeting band karo* | बैठक बंद। आज की बही पर मोहर लग गई: *(4-character seal from the hash chain)* |
| 📞 | A member gives a missed call | सुनीता जी, नमस्ते। आपकी बचत 2,500 रुपये है। लोन बाकी 1,500 रुपये। अगली किस्त 5 दिसंबर को। |

The same meeting runs as an automated test: [`tests/test_dialog.py::test_full_meeting`](tests/test_dialog.py).

---

## When things go wrong

Voice in a village meeting means noise, accents, two people talking at once, and similar-sounding numbers. Every case below has a defined behaviour and a test.

| Situation | What BolBahi does |
|---|---|
| Name or amount missing | Asks only for the missing piece: *"Kitne rupaye? Phir se boliye."* |
| Two members share a name | *"Kaun si Sunita, Ramesh ji wali ya Mohan ji wali?"* Answer by husband's name, member number, or button. |
| Unknown name | *"Yeh naam samooh mein nahi hai."* Matching is phonetic, so *Suneeta* still matches *Sunita*. |
| Confusable numbers in a noisy room (सात/साठ, सत्रह/सत्तर, पच्चीस/पचास) | If confidence is below 0.85, or the recogniser's alternatives disagree: *"Saath ya sattar?"* with both shown as buttons. |
| Mixed language | *bachat / jama / saving / deposit*, *kisht / EMI / wapsi* and *loan / karz / udhaar* map to one intent. Devanagari, Latin script and digits all parse. |
| Hindi money words | *dedh sau* 150, *dhai hazaar* 2,500, *paune do sau* 175, *saadhe saat sau* 750, *sau-sau* = ₹100 each. |
| "Nahi" after a read-back | *"Kya galat hai, naam ya rakam?"* Only that part is fixed. *"Nahi, do sau"* fixes the amount in one breath. |
| Unusually large amount (over 5× normal savings) | Asks a second time: *"…aam se bahut zyada hai. Pakka sahi hai?"* |
| Silence | Repeats the question once, then waits for the mic. |
| Loud noise, no words | *"Bahut shor hai, phone paas laakar boliye."* |
| Two names in one sentence | Splits them into separate entries and confirms each one. |
| Recogniser unavailable (Firefox, Safari, or mic denied) | Typing and tap-to-answer buttons keep working. Optional Sarvam speech via the server. |

---

## Guardrails: safe, trustworthy, scalable

**Safe**
- **The model never does maths.** Speech becomes text, and a deterministic parser turns the text into *who / how much / what kind*. All money arithmetic is plain integer code in [`ledger.py`](bolbahi/ledger.py).
- **Group rules are enforced by code.** A loan cannot exceed the cash in hand or 3× the member's savings, and a member has one active loan at a time. A loan to the group's leader needs two other members to say *haan* by name.
- **It records money; it never moves money.** BolBahi never asks for bank details, OTPs or passwords.
- **Only her own data on her phone.** The callback goes to the member's registered number and speaks only her balance.

**Trustworthy**
- **Read-back before every lock.** Nothing is written until the group hears it and says *haan*.
- **Append-only ledger.** SQLite triggers refuse `UPDATE` and `DELETE`. A mistake is fixed with a *reversal entry* plus a new entry, so history is never rewritten.
- **Hash chain.** Each entry stores `sha256(previous hash + entry)`. Change any past row and **Verify** points to the first altered entry. Try it:
  ```bash
  docker compose exec bolbahi python -m bolbahi tamper   # edits the database file directly
  docker compose exec bolbahi python -m bolbahi verify   # → TAMPERED: entry #N ...
  ```
  (**⚙ Settings → Reset demo data** restores it. On the public demo link, **⚙ Settings → Simulate tampering** does the same in one click.)
- **Voice receipts.** Each entry keeps the exact words spoken, the recogniser's confidence and the SHA-256 of the voice clip. A dispute is settled by replaying who said what (**बही → ▶ आवाज़**).
- **Blind cash count.** The app asks how much cash is in hand *before* saying what the books expect. A mismatch is recorded, never hidden, and a meeting cannot be sealed without a count.
- **Meeting seal.** Closing the meeting stamps the chain head, a short code the group can say out loud.

**Scalable**
- **One group = one hash chain = one shard.** Groups never touch each other's data.
- **Languages are data, not code.** Number words, synonyms and names live in lexicons ([`numbers.py`](bolbahi/numbers.py), [`parser.py`](bolbahi/parser.py)). Adding Odia or Marathi means adding words.
- **Swappable speech.** Browser Web Speech (free, no key) or Sarvam saarika/bulbul through a server adapter ([`speech.py`](bolbahi/speech.py)). Bhashini can slot in the same way.
- **Cheap to run.** Parsing and the ledger run on a small CPU-only server: no GPU and no LLM call per entry. Speech is the only per-meeting cost, and it is zero on the browser engine.
- **LokOS-shaped data.** Entries carry the same facts LokOS records (savings, loans, repayments, meetings), so export is a mapping job.

---

## Architecture

```mermaid
flowchart LR
  subgraph Meeting["Shared phone in the meeting (PWA)"]
    MIC["🎙 Hold-to-talk"] --> STT["Speech to text<br/>Web Speech hi-IN · or Sarvam"]
    MIC --> REC["Voice clip<br/>MediaRecorder"]
    TTS["🔊 Read-back<br/>speechSynthesis · or Sarvam"]
  end
  STT -- "transcript + alternatives + confidence" --> API["FastAPI"]
  REC -- "clip → sha256" --> API
  API --> P["Parser<br/>Hindi numbers · names · intents"]
  P --> D["Dialog state machine<br/>ask · read back · haan · repair"]
  D --> R["Rules + ledger engine<br/>(deterministic)"]
  R --> DB[("SQLite<br/>append-only · hash-chained")]
  D -- "reply (hi + en)" --> TTS
  PHONE["📞 Member's phone"] -- "missed call" --> API
  API -- "her balance only" --> PHONE
```

| Path | What it is |
|---|---|
| [`bolbahi/text.py`](bolbahi/text.py) | Normalises Devanagari, Latin script, digits, nukta and chandrabindu; phonetic name keys |
| [`bolbahi/numbers.py`](bolbahi/numbers.py) | Every Hindi number word 1–99, सौ/हज़ार/लाख, सवा/डेढ़/ढाई/साढ़े/पौने, reduplication, confusable pairs |
| [`bolbahi/parser.py`](bolbahi/parser.py) | Sentence → intent, members, amounts, months, member number, yes/no/objection |
| [`bolbahi/dialog.py`](bolbahi/dialog.py) | The meeting conversation (13 states), read-backs, repairs, objection window, cash count |
| [`bolbahi/ledger.py`](bolbahi/ledger.py) | Hash-chained, append-only entries; balances; loan and repayment rules |
| [`bolbahi/db.py`](bolbahi/db.py) | Schema, append-only triggers, demo group |
| [`bolbahi/speech.py`](bolbahi/speech.py) | Optional Sarvam speech-to-text and text-to-speech adapter |
| [`bolbahi/app.py`](bolbahi/app.py) | HTTP API and static web app |
| [`web/`](web/) | Voice-first PWA: meeting screen, ledger, member phone simulator |
| [`tests/`](tests/) | 95 tests: numbers, parser, ledger integrity, full spoken conversations, and API isolation between visitors |

### API

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/state` | Group, members, balances, today's totals, conversation, ledger status |
| `POST` | `/api/utterance` | `{text, confidence, alternatives[], audio_sha}` → what to say, whether to listen, choices, timer |
| `POST` | `/api/event` | `silence`, `noise`, `objection_timeout` |
| `POST` | `/api/audio` | Store a voice clip (raw `audio/*` body) → its sha256 |
| `GET` | `/api/ledger` | All entries plus hash-chain verification |
| `POST` | `/api/phone/call` | Missed-call callback text for one member |
| `POST` | `/api/stt`, `/api/tts` | Sarvam speech; returns `503 key not set` without `SARVAM_API_KEY` |
| `POST` | `/api/demo/reset` | Restore the demo group |

---

## Tests

```bash
pytest -q                                   # 94 passed
docker compose exec bolbahi pytest -q       # same, inside the container
```

## Configuration

Everything is optional. Copy [`.env.example`](.env.example) to `.env` only if you need it.

| Variable | Default | Purpose |
|---|---|---|
| `BOLBAHI_SANDBOX` | `0` | `1` gives every browser its own private demo group (used on the public live link) |
| `BOLBAHI_MAX_SANDBOXES` | `300` | Most demo groups kept in memory at once |
| `SARVAM_API_KEY` | *(empty)* | Turns on Sarvam speech-to-text and voice, and makes them the default engine; without it the app uses browser speech and Sarvam shows "key not set" |
| `SARVAM_DAILY_LIMIT_RUPEES` | `25` | Most Sarvam spend per day; after that the app switches to free browser speech. Identical replies are cached, so repeat demo runs cost almost nothing |
| `SARVAM_STT_MODEL` | `saaras:v3` | Sarvam speech-to-text model |
| `SARVAM_TTS_MODEL` | `bulbul:v3` | Sarvam text-to-speech model |
| `SARVAM_TTS_SPEAKER` | `priya` | Sarvam voice |

## Dependencies and their risks

| Dependency | Used for | Cost / availability risk | Fallback |
|---|---|---|---|
| Browser Web Speech API (Chrome/Edge) | Hindi speech recognition | Free, but audio goes to the browser vendor's cloud; no SLA; not in Firefox/Safari | Sarvam via server; typing and buttons |
| Browser `speechSynthesis` | Hindi read-back | Free; voice quality varies by device | Sarvam bulbul |
| Sarvam AI (saaras:v3, bulbul:v3) | Indian-accent speech-to-text and voice; default when a key is set (verified end to end) | ₹30/hour of audio, ₹30 per 10K characters; needs a key | Browser speech |
| FastAPI, SQLite, Python 3.12 | API and storage | Open source | n/a |

## Prototype vs product (honest scope)

| In this prototype | In the product |
|---|---|
| Missed-call balance check simulated in the browser | IVR line (Exotel/Twilio) for feature phones |
| One demo group, SQLite | One shard per group, sync to Postgres, LokOS export |
| Sarvam speech (verified) or browser speech | Plus on-device recognition for offline villages, Bhojpuri/Awadhi fine-tuning |
| Voice consent stored at seed | Recorded consent at enrolment, DPDP Act 2023 data handling, audio stored in India |

Round 1 submissions (idea, prototype prompt, impact) are in [`docs/round1/`](docs/round1/).

## License

MIT
