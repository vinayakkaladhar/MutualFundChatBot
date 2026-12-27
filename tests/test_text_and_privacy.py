import pytest

from mf_faq.privacy import has_personal_data
from mf_faq.text import normalise, to_words


def test_normalise_undoes_spelling_tricks():
    assert normalise("Sh\u200bould  Ｉ\nbuy") == "should i buy"
    assert normalise("sh\u043euld") == "should"
    assert normalise("shóuld") == "should"
    assert normalise("९८") == "98"


def test_hindi_survives_normalising():
    assert to_words(normalise("निवेश करना चाहिए?")) == "निवेश करना चाहिए ?"


@pytest.mark.parametrize(
    "question",
    [
        "expense ratio of INF179K01XQ0",
        "minimum SIP of ₹1000000000",
        "I have 1000000000 rupees",
        "Rs. 1,00,00,000 in mid cap",
        "₹123456789012",
        "exit load on 24/12/2026 or 24-12-2026",
        "NIFTY 500 Multicap 50:25:25",
        "is it about 1000 a month",
        "worth 5000 a month",
        "Will I need an OTP or PAN to download a statement?",
        "account statement for 2025-26",
        "is the exit load shown at groww.in",
        "is the load 1% at 6 months dot",
        "0.73% vs 0.78%",
    ],
)
def test_ordinary_questions_are_not_personal_data(question):
    assert not has_personal_data(normalise(question))


def test_money_does_not_hide_personal_data():
    assert has_personal_data(normalise("I have ₹5000, call 9876543210"))
