"""End-to-end conversations, exactly as they would be spoken in a meeting."""

from bolbahi.dialog import Utterance
from bolbahi.ledger import compute_books


def open_meeting(say):
    say("मीटिंग शुरू करो")
    say("सब हाज़िर, सावित्री और लक्ष्मी नहीं आईं")


def test_full_meeting(dlg, say):
    t = say("BolBahi, मीटिंग शुरू करो")
    assert dlg.mode == "open" and "बैठक शुरू" in t.say.hi

    t = say("सब हाज़िर, सावित्री और लक्ष्मी नहीं आईं")
    assert "12 में से 10 हाज़िर" in t.say.hi

    t = say("रेखा, सौ रुपये बचत")
    assert dlg.mode == "confirm" and t.say.hi == "रेखा, बचत, सौ रुपये। सही है?"
    t = say("हाँ")
    assert t.say.tone == "ok" and dlg.mode == "open"

    t = say("बाकी सबने सौ-सौ जमा किए, गीता ने पचास")
    assert "8 सदस्य सौ-सौ, गीता पचास" in t.say.hi and "कुल 850" in t.say.hi
    say("हाँ")

    t = say("गलती, रेखा का सौ नहीं, दो सौ")
    assert "100 की जगह 200" in t.say.hi
    say("हाँ")
    assert compute_books(dlg.entries()).m(2).savings == 2200 + 200

    t = say("रेखा की किस्त पाँच सौ")
    assert "ब्याज 40, मूल 460" in t.say.hi and "बाकी लोन 1,540" in t.say.hi
    say("हाँ")

    t = say("मीना को दो हज़ार, दस महीने, बच्चे की फीस")
    assert dlg.mode == "objection" and t.timer["seconds"] == 10
    dlg.deadline = 0                                  # the 10 seconds pass in silence
    t = dlg.objection_timeout()
    assert "किसी ने आपत्ति नहीं की" in t.say.hi

    t = say("मीटिंग बंद करो")                          # not allowed before the cash count
    assert t.say.tone == "warn" and dlg.mode == "open"

    t = say("हिसाब सुनाओ")
    assert dlg.mode == "cash_count"
    expected = 1200 + 100 + 850 + 100 + 500 - 2000
    assert compute_books(dlg.entries()).cash == expected == 750

    t = say("सात सौ")
    assert dlg.mode == "cash_recount" and "50 रुपये का अंतर" in t.say.hi
    say("हाँ")
    t = say("साढ़े सात सौ")
    assert "हिसाब मिल गया" in t.say.hi

    t = say("मीटिंग बंद करो")
    assert dlg.mode == "idle" and "मोहर" in t.say.hi
    assert dlg.ledger.verify(1).ok


def test_two_sunitas(dlg, say):
    open_meeting(say)
    t = say("सुनीता, सौ रुपये बचत")
    assert dlg.mode == "choose_member" and "रमेश जी वाली" in t.say.hi
    assert len(t.choices) == 2
    t = say("रमेश जी वाली")
    assert dlg.mode == "confirm" and "सुनीता (रमेश जी वाली)" in t.say.hi


def test_member_number_picks_twin(dlg, say):
    open_meeting(say)
    t = say("सुनीता नंबर आठ, सौ रुपये बचत")
    assert dlg.mode == "confirm" and "मोहन जी वाली" in t.say.hi


def test_noisy_room_confusable_amount(dlg, say):
    open_meeting(say)
    t = say("गीता, साठ रुपये बचत", confidence=0.6)
    assert dlg.mode == "choose_amount" and t.say.hi == "साठ या सत्तर?"
    t = say("70", source="button")
    assert dlg.mode == "confirm" and "सत्तर रुपये" in t.say.hi


def test_recogniser_alternatives_disagree(dlg, say):
    open_meeting(say)
    t = dlg.handle(Utterance(text="गीता, सत्रह रुपये बचत", confidence=0.9, alternatives=[
        {"text": "गीता, सत्रह रुपये बचत"}, {"text": "गीता, सत्तर रुपये बचत"}]))
    assert dlg.mode == "choose_amount" and len(t.choices) == 2


def test_missing_amount_asks_only_for_amount(dlg, say):
    open_meeting(say)
    t = say("रेखा की बचत")
    assert dlg.mode == "ask_amount" and "कितने रुपये" in t.say.hi
    t = say("डेढ़ सौ")
    assert dlg.mode == "confirm" and "सौ पचास रुपये" in t.say.hi


def test_unknown_name(dlg, say):
    open_meeting(say)
    say("बचत सौ रुपये")
    t = say("प्रियंका")
    assert "समूह में नहीं" in t.say.hi


def test_no_then_repair_amount(dlg, say):
    open_meeting(say)
    say("रेखा, सौ रुपये बचत")
    t = say("नहीं")
    assert dlg.mode == "repair"
    t = say("रकम")
    assert dlg.mode == "ask_amount"
    t = say("दो सौ")
    assert "दो सौ रुपये" in t.say.hi


def test_quick_repair_in_one_breath(dlg, say):
    open_meeting(say)
    say("रेखा, सौ रुपये बचत")
    t = say("नहीं, दो सौ")
    assert dlg.mode == "confirm" and "दो सौ रुपये" in t.say.hi


def test_unusual_amount_needs_second_yes(dlg, say):
    open_meeting(say)
    say("रेखा, एक हज़ार बचत")
    t = say("हाँ")
    assert dlg.mode == "confirm" and "पक्का" in t.say.hi
    t = say("हाँ")
    assert t.say.tone == "ok"


def test_ask_kind_when_unclear(dlg, say):
    open_meeting(say)
    t = say("रेखा पचास")
    assert dlg.mode == "ask_kind"
    t = say("बचत")
    assert dlg.mode == "confirm"


def test_loan_rules(dlg, say):
    open_meeting(say)
    t = say("शांति को पाँच हज़ार, दस महीने")
    assert t.say.tone == "error" and "पिछला लोन" in t.say.hi and "हाथ में सिर्फ़" in t.say.hi


def test_loan_objection_holds_it(dlg, say):
    open_meeting(say)
    say("मीना को एक हज़ार, दस महीने")
    t = say("आपत्ति")
    assert t.say.tone == "warn" and dlg.mode == "open"
    assert compute_books(dlg.entries()).m(5).loan == 0


def test_leader_loan_needs_two_named_yes(dlg, say):
    open_meeting(say)
    t = say("कमला को एक हज़ार, दस महीने")
    assert dlg.mode == "leader_ok"
    say("रेखा, हाँ")
    assert dlg.mode == "leader_ok"
    t = say("गीता, हाँ")
    assert dlg.mode == "objection"


def test_repayment_without_loan(dlg, say):
    open_meeting(say)
    t = say("गीता की किस्त सौ")
    assert "कोई लोन बाकी नहीं" in t.say.hi


def test_silence_reprompts_once(dlg, say):
    open_meeting(say)
    say("रेखा, सौ रुपये बचत")
    t = dlg.silence_event()
    assert t.say.hi.endswith("सही है?") and t.listen
    t = dlg.silence_event()
    assert not t.listen


def test_phone_callback_only_her_data(dlg):
    s = dlg.phone_callback(3)
    assert "सुनीता जी" in s.hi and "2,400" in s.hi and "1,500" in s.hi
    assert "रेखा" not in s.hi


def test_full_meeting_as_sarvam_actually_transcribed_it(dlg, say):
    """Exact transcripts Sarvam saaras:v3 returned for the demo lines (joined words,
    digits for numbers, '₹', the 'haazar' spelling)."""
    heard = ["बोल बही, मीटिंग शुरू करो।", "सब हाज़र सावित्री और लक्ष्मी नहीं आई।", "रेखा सौ रुपये बचत।", "हाँ।",
             "सुनीता सौ रुपये बचत।", "रमेश जीवाली।", "हाँ।", "बाकी सब ने 100 100 जमा किए, गीता ने 50।", "हाँ।",
             "गलती रेखा का 100 नहीं 200।", "हाँ।", "रेखा के किस्त ₹500।", "हाँ।"]
    for line in heard:
        t = say(line)
        assert t.say.tone != "warn" or "पहले से" in t.say.hi, (line, t.say.hi)
    from bolbahi.ledger import compute_books
    books = compute_books(dlg.entries())
    assert books.m(2).savings == 2200 + 200 and books.m(2).loan == 1540
    assert books.m(3).savings == 2500
