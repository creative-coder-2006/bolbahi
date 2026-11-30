import pytest

from bolbahi.numbers import find_numbers, hindi_words, parse_amount
from bolbahi.text import norm, rupees


@pytest.mark.parametrize("spoken, value", [
    ("सौ रुपये", 100),
    ("पचास", 50),
    ("पांच सौ", 500),
    ("पाँच सौ", 500),            # chandrabindu spelling
    ("दो हज़ार", 2000),          # nukta spelling
    ("दो हजार पांच सौ", 2500),
    ("एक सौ बीस", 120),
    ("बारह सौ", 1200),           # Hindi says "twelve hundred"
    ("डेढ़ सौ", 150),
    ("ढाई हज़ार", 2500),
    ("साढ़े सात सौ", 750),
    ("साढ़े तीन सौ", 350),
    ("पौने दो सौ", 175),
    ("सवा सौ", 125),
    ("सत्तर", 70),
    ("साठ", 60),
    ("निन्यानवे", 99),
    ("1,540 रुपए", 1540),        # recogniser digits with Indian grouping
    ("₹500", 500),
    ("५००", 500),                # Devanagari digits
    ("2 हजार", 2000),
    ("paanch sau", 500),         # Latin-script Hindi
    ("dhai hazaar", 2500),
    ("ek lakh", 100000),
])
def test_amounts(spoken, value):
    assert parse_amount(spoken) == value


def test_reduplication_means_each():
    spans = find_numbers(norm("सबने सौ-सौ जमा किए").split())
    assert len(spans) == 1 and spans[0].value == 100 and spans[0].each


def test_amount_and_months_split():
    spans = find_numbers(norm("मीना को दो हजार दस महीने").split())
    kinds = {s.kind: s.value for s in spans}
    assert kinds == {"amount": 2000, "months": 10}


def test_digit_amount_and_months():
    spans = find_numbers(norm("मीना को 2000 10 महीने").split())
    assert [(s.kind, s.value) for s in spans] == [("amount", 2000), ("months", 10)]


def test_member_number():
    spans = find_numbers(norm("सुनीता नंबर तीन हाजिर").split())
    assert spans[0].kind == "member_no" and spans[0].value == 3


def test_two_amounts_in_a_correction():
    spans = find_numbers(norm("गलती, रेखा का सौ नहीं, दो सौ").split())
    assert [s.value for s in spans] == [100, 200]


@pytest.mark.parametrize("n, words", [(100, "सौ"), (150, "एक सौ पचास"), (2500, "दो हज़ार पांच सौ"),
                                      (60, "साठ"), (70, "सत्तर")])
def test_hindi_words(n, words):
    assert hindi_words(n) == words


def test_indian_grouping():
    assert rupees(123456) == "1,23,456"
    assert rupees(1540) == "1,540"
    assert rupees(950) == "950"


@pytest.mark.parametrize("heard", ["बाकी सबने 100-100 जमा किए, गीता ने 50।", "सबने ₹100-₹100 जमा किए",
                                   "sabne sau-sau jama kiye", "सबने 100 – 100 जमा"])
def test_each_amount_as_recognisers_write_it(heard):
    spans = find_numbers(norm(heard).split())
    assert spans[0].value == 100 and spans[0].each, heard


def test_no_negative_amounts_from_hyphens():
    assert all(s.value > 0 for s in find_numbers(norm("रेखा -100 बचत 100-200").split()))
