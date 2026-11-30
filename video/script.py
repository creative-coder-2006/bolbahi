"""The demo video, as data. produce.py turns this into the final MP4."""

PRESENTER = "Surya"
VOICE = "aditya"            # Sarvam bulbul:v3 male voice for the presenter
APP_VOICE = "priya"         # what BolBahi itself speaks with (the app's own setting)

# Narration (English, en-IN). Keys are referenced by the SEQUENCE below.
NARRATION = {
    "hook": "Every week, ten crore women in India's self-help groups say their money out loud. Only one of them writes it down.",
    "problem": "Many of them can't read the register. And when the books break, bank loans stop.",
    "intro": "I'm Surya, and I built BolBahi: the group ledger you speak to, and that speaks back.",
    "live": "This is the live app, the same link you can open right now. I hold the mic and speak Hindi.",
    "haan": "Nothing is saved until the group hears it and says haan.",
    "trust": "Every entry keeps the words spoken, a voice receipt and a hash chain. Change one rupee behind its back, and the ledger points straight at it.",
    "phone": "And on any day, a missed call gets her own balance back. Only hers.",
    "try": "Try it yourself: open the link, hold the mic, and say, BolBahi, meeting shuru karo. No mic? Tap any line under the question mark.",
    "close": "No AI does the maths. Nothing can be edited. And a woman who can't read can finally check her own money. That's BolBahi.",
}

# Hindi lines spoken to the app: (romanised caption, Devanagari for the voice, English meaning)
COMMANDS = [
    ("BolBahi, meeting shuru karo.", "बोलबही, मीटिंग शुरू करो।", "BolBahi, start the meeting."),
    ("Sab haazir, Savitri aur Lakshmi nahi aayi.", "सब हाज़िर, सावित्री और लक्ष्मी नहीं आईं।", "Everyone's here except Savitri and Lakshmi."),
    ("Rekha, sau rupaye bachat.", "रेखा, सौ रुपये बचत।", "Rekha, ₹100 savings."),
    ("Haan.", "हाँ।", "Yes."),
    ("Sunita, sau rupaye bachat.", "सुनीता, सौ रुपये बचत।", "Sunita, ₹100 savings."),
    ("Ramesh ji wali.", "रमेश जी वाली।", "The one married to Ramesh ji."),
    ("Haan.", "हाँ।", "Yes."),
    ("Baaki sabne sau-sau jama kiye, Geeta ne pachaas.", "बाकी सबने सौ-सौ जमा किए, गीता ने पचास।", "Everyone else saved ₹100 each, Geeta ₹50."),
    ("Haan.", "हाँ।", "Yes."),
    ("Galti, Rekha ka sau nahi, do sau.", "गलती, रेखा का सौ नहीं, दो सौ।", "Mistake: Rekha's was ₹200, not ₹100."),
    ("Haan.", "हाँ।", "Yes."),
    ("Rekha ki kisht paanch sau.", "रेखा की किस्त पाँच सौ।", "Rekha's loan instalment, ₹500."),
    ("Haan.", "हाँ।", "Yes."),
    ("Meena ko do hazaar, das mahine, bachche ki fees.", "मीना को दो हज़ार, दस महीने, बच्चे की फ़ीस।", "₹2,000 to Meena, 10 months, for school fees."),
    ("Hisaab sunao.", "हिसाब सुनाओ।", "Read out today's totals."),
    ("Saat sau.", "सात सौ।", "₹700."),
    ("Saadhe saat sau.", "साढ़े सात सौ।", "₹750."),
    ("Meeting band karo.", "मीटिंग बंद करो।", "Close the meeting."),
]

# Right-hand callout shown while each command (by index) and its reply play.
CALLOUTS = {
    0: ("Start", "One shared phone runs the meeting."),
    1: ("Attendance", "One sentence marks all 12 members."),
    2: ("Read back, then haan", "Her card turns yellow while the group listens."),
    3: ("Locked", "Saved only after the group says haan."),
    4: ("Same name?", "Two Sunitas. It asks instead of guessing."),
    5: ("Same name?", "Answered by her husband's name."),
    7: ("One sentence", "Eight entries, with one exception."),
    9: ("A mistake", "Never edited: the old entry is reversed, a new one added."),
    11: ("Loan instalment", "Interest is worked out by code, not by AI."),
    13: ("New loan", "Group rules checked first. Anyone can object for 10 seconds."),
    14: ("Blind cash count", "It asks how much cash is in hand before it says what the books expect."),
    15: ("Blind cash count", "A ₹50 gap is caught on the spot."),
    16: ("Blind cash count", "Recounted. Cash matches the books."),
    17: ("Sealed", "The day's ledger is sealed into the hash chain."),
}

STATS = [
    ("10.13 crore", "women in 94.4 lakh self-help groups"),
    ("1 in 3", "can't read the register in rural Rajasthan, MP and Bihar"),
    ("15%", "of groups keep complete, accurate books"),
]
