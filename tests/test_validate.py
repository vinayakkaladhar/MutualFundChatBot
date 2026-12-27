"""Feeds the validator drafts that the model could plausibly write, without calling it."""

import pytest
from ingest_helpers import CORPUS, REGISTRY

from mf_faq.chunks import chunks_path, load_chunks
from mf_faq.generate import DraftAnswer
from mf_faq.retrieve import load_index
from mf_faq.router import load_router
from mf_faq.validate import Rejected, check_draft, find_numbers, split_sentences

ROUTER = load_router(CORPUS, REGISTRY)
ALL = ("expense_ratio", "exit_load", "min_sip", "min_lump_sum", "riskometer", "benchmark")
ALL = (*ALL, "lock_in")


def check(index, sentences, fields=ALL, scheme="hdfc-mid-cap", ids=None):
    chunks = [
        chunk
        for chunk in load_chunks(chunks_path(index), load_index(index))
        if chunk.scheme_id == scheme
    ]
    draft = DraftAnswer(
        status="answer",
        sentences=sentences,
        source_chunk_ids=[f"{scheme}/{field}" for field in fields] if ids is None else ids,
    )
    return check_draft(draft, chunks, ROUTER)


@pytest.mark.parametrize("scheme", [scheme.id for scheme in REGISTRY.schemes])
@pytest.mark.parametrize("field", ALL)
def test_stored_sentences_pass(index, scheme, field):
    chunks = load_chunks(chunks_path(index), load_index(index))
    text = next(chunk.text for chunk in chunks if chunk.id == f"{scheme}/{field}")

    assert check(index, [text], [field], scheme) == text


@pytest.mark.parametrize(
    "sentences",
    [
        ["HDFC Mid Cap Fund has an exit load of 1% if redeemed within 1 year."],
        ["HDFC Mid Cap charges an exit load of 1 percent if you redeem within one year."],
        ["The expense ratio of HDFC Mid Cap Fund is 0.73 %, as of 24 December 2026."],
        ["The minimum SIP and minimum lump sum for HDFC Mid Cap Fund are both ₹100."],
        ["HDFC Mid Cap Fund accepts a minimum SIP of Rs. 100."],
        ["The riskometer of HDFC Mid Cap Fund is Very High.", "Its minimum SIP is ₹100.00."],
        ["HDFC Mid Cap Fund uses the NIFTY Midcap 150 Total Return Index as its benchmark."],
        ["The source does not state a lock-in period for HDFC Mid Cap Fund."],
    ],
)
def test_correct_rewording_passes(index, sentences):
    assert check(index, sentences) == " ".join(sentences)


GOOD = "The exit load of HDFC Mid Cap Fund is 1% if redeemed within 1 year."
NAME = "HDFC Mid Cap Fund"


@pytest.mark.parametrize(
    ("reason", "sentences"),
    [
        # Wrong values, including a real number attached to the wrong fact (GEN-05)
        ("number", [f"The expense ratio of {NAME} is 0.78%, as of 24 December 2026."]),
        ("number", [f"The expense ratio of {NAME} is 1%."]),
        ("number", [f"The exit load of {NAME} is 0.73% if redeemed within 1 year."]),
        ("number", [f"The exit load of {NAME} is 1% if redeemed within 1 day."]),
        ("number", [f"The exit load of {NAME} is 1% if redeemed within 12 months."]),
        ("number", [f"{NAME} has an exit load."]),
        ("number", [f"The minimum SIP for {NAME} is ₹500."]),
        ("number", [f"The minimum SIP for {NAME} is ₹1,00,000."]),
        ("number", [f"The expense ratio of {NAME} is 1% and its exit load is 0.73%."]),
        ("number", [f"The expense ratio of {NAME} is 0.73%, as of 25 December 2026."]),
        ("condition", [f"The exit load of {NAME} is 1% if redeemed after 1 year."]),
        ("unsupported", [f"The maximum SIP sum, not the minimum SIP, for {NAME} is ₹100."]),
        ("negative", [f"{NAME} has no exit load, not even 1% within 1 year."]),
        ("value", [f"The riskometer of {NAME} is Low."]),
        ("value", [f"The riskometer of {NAME} is Very High, or rather Moderate."]),
        ("number", [f"The benchmark of {NAME} is the Sensex."]),
        ("value", [f"The benchmark of {NAME} is the BSE 150 Index."]),
        ("negative", [f"{NAME} doesn't charge the exit load of 1% within 1 year."]),
        ("value", [f"{NAME} has a lock-in period."]),
        ("value", [f"There is no lock-in period for {NAME}."]),
        # Another scheme, or none
        ("scheme", ["The exit load of HDFC Small Cap Fund is 1% if redeemed within 1 year."]),
        ("scheme", ["The exit load is 1% if redeemed within 1 year."]),
        ("scheme", [GOOD, "The minimum SIP of HDFC Large Cap Fund is ₹100."]),
        ("scheme", [f"The minimum SIP for {NAME}, like SBI, is ₹100."]),
        # True or not, it is not in the facts (GEN-06)
        ("unsupported", [f"{NAME} invests mainly in mid-sized companies."]),
        ("unsupported", [GOOD, "SEBI regulates mutual funds."]),
        # Too long or empty (GEN-07, GEN-11)
        ("length", [GOOD, GOOD, GOOD, GOOD]),
        ("length", [f"{GOOD} {GOOD} {GOOD} {GOOD}"]),
        ("length", [f"{GOOD}\n{GOOD}\n{GOOD}\n{GOOD}"]),
        ("length", []),
        ("length", ["  "]),
        # Links (GEN-08)
        ("link", [f"{GOOD} See https://example.com"]),
        ("link", [f"{GOOD} See groww.in"]),
        ("link", [f"[{GOOD}](x)"]),
        # Advice and performance
        ("wording", [f"{GOOD} You should hold it."]),
        ("wording", [f"{GOOD} It is a good fund."]),
        ("wording", [f"{GOOD} Consider a longer period."]),
        ("wording", [f"The expense ratio of {NAME} is a competitive 0.73%."]),
        ("wording", [f"{GOOD} It gave strong returns."]),
    ],
)
def test_wrong_drafts_are_rejected(index, reason, sentences):
    with pytest.raises(Rejected, match=reason):
        check(index, sentences)


@pytest.mark.parametrize(
    "ids",
    [
        [],
        ["made-up"],
        ["hdfc-small-cap/exit_load"],
        ["hdfc-mid-cap/exit_load", "hdfc-small-cap/exit_load"],
    ],
)
def test_sources_must_be_among_the_supplied_chunks(index, ids):
    with pytest.raises(Rejected, match="source"):
        check(index, [GOOD], ids=ids)


def test_a_fact_that_is_not_cited_is_rejected(index):
    with pytest.raises(Rejected, match="unsupported"):
        check(index, [GOOD], ["benchmark"])


def test_number_formats_are_equal():
    assert find_numbers("₹1,000") == find_numbers("Rs. 1000.00") == {"1000"}
    assert find_numbers("one year") == find_numbers("1-year") == {"1 year"}
    assert find_numbers("0.73%") == find_numbers("0.73 per cent") == {"0.73 %"}
    assert find_numbers("one of the facts") == set()


def test_punctuation_inside_values_does_not_end_a_sentence():
    assert len(split_sentences("It is 0.73%. The mix is 50:25:25. Pay Rs. 100.")) == 3
