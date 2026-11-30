import pytest

from bolbahi.parser import parse


@pytest.mark.parametrize("text, intent", [
    ("BolBahi, मीटिंग शुरू करो", "start"),
    ("meeting shuru karo", "start"),
    ("मीटिंग बंद करो", "close"),
    ("हिसाब सुनाओ", "totals"),
    ("सब हाज़िर, सावित्री और लक्ष्मी नहीं आईं", "attendance"),
    ("सुनीता, नंबर तीन, हाज़िर", "attendance"),
    ("रेखा, सौ रुपये बचत", "savings"),
    ("Rekha sau rupaye jama", "savings"),
    ("रेखा की किस्त पाँच सौ", "repayment"),
    ("Rekha ki EMI 500", "repayment"),            # mixed language maps to the same intent
    ("मीना को दो हज़ार, दस महीने, बच्चे की फीस", "loan"),
    ("Meena ko udhaar do hazaar", "loan"),
    ("सबने सौ-सौ जमा किए, गीता ने पचास", "bulk_savings"),
    ("गलती, रेखा का सौ नहीं, दो सौ", "correction"),
    ("सुनीता का कितना जमा है?", "query"),
    ("रेखा पचास", "money_unclear"),
    ("हाँ", "yes"),
    ("नहीं", "no"),
    ("आपत्ति", "objection"),
])
def test_intents(text, intent, members):
    assert parse(text, members).intent == intent


def test_fuzzy_name_and_twins(members):
    p = parse("Suneeta sau rupaye bachat", members)
    assert sorted(p.members[0].ids) == [3, 8]          # both Sunitas


def test_husband_name_disambiguates(members):
    p = parse("रमेश जी वाली", members)
    assert p.husband_of == [3]


def test_month_word_is_not_a_name(members):
    p = parse("मीना को दो हज़ार दस महीने", members)
    assert [m.ids for m in p.members] == [[5]]


def test_loan_purpose(members):
    p = parse("मीना को दो हज़ार, दस महीने, बच्चे की फीस", members)
    assert p.months == 10 and p.purpose == "बच्चे की फीस"


def test_no_beats_yes(members):
    p = parse("नहीं, सही नहीं है", members)
    assert p.no
