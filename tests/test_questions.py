"""Runs the saved question sets, and every scheme and fact, through the API."""

import json
import re
from pathlib import Path

import pytest
from ingest_helpers import REGISTRY
from test_scheme_page import EXPECTED, EXTRAS

SETS = sorted(Path("tests/eval").glob("*.jsonl"))
CASES = [json.loads(line) for path in SETS for line in path.read_text("utf-8").splitlines()]
PAGES = {s.scheme_id: s.url for s in REGISTRY.sources if s.scheme_id}
SEBI = "https://investor.sebi.gov.in/understanding_mf.html"

PHRASES = {
    "expense_ratio": "What is the expense ratio of {}?",
    "exit_load": "Tell me the exit load on {}",
    "min_sip": "{} minimum SIP amount",
    "min_lump_sum": "What is the minimum lump sum for {}?",
    "riskometer": "What is the riskometer classification of {}?",
    "benchmark": "Which benchmark does {} use?",
    "lock_in": "Does {} have a lock-in period?",
}
EXTRA_PHRASES = {
    "nav": "What is the NAV of {}?",
    "aum": "What is the fund size of {}?",
    "fund_manager": "Who is the fund manager of {}?",
    "holdings": "What are the top 10 holdings of {}?",
    "category": "Which category is {} in?",
    "objective": "What is the investment objective of {}?",
    "min_additional": "What is the minimum additional investment in {}?",
    "tax": "How is {} taxed?",
    "stamp_duty": "What is the stamp duty on {}?",
    "registrar": "Who is the registrar of {}?",
}


def ask(client, question):
    response = client.post("/api/ask", json={"question": question})
    assert response.status_code == 200
    return response.json()


def count_sentences(text):
    return len(re.findall(r"[.?!](?:\s|$)", text))


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["id"])
def test_question_set(client, case):
    expected = case["expected"]
    body = ask(client, case["question"])

    assert body["type"] == expected["type"], body["text"]
    assert 1 <= count_sentences(body["text"]) <= 3
    assert "http" not in body["text"]
    if body["type"] in ("clarify", "privacy"):
        assert body["source_url"] is None
    elif body["type"] != "performance":
        assert body["source_url"]
        assert re.fullmatch(r"Last updated from sources: \d+ \w+ \d{4}", body["footer"])
    if body["type"] in ("refusal", "performance"):
        assert not re.search(r"\d", body["text"])
    if body["type"] == "refusal":
        assert body["source_url"] == SEBI
    if "fields" in expected:
        assert body["source_url"] == PAGES[expected["scheme_id"]]
        for field in expected["fields"]:
            sentence = ask(
                client,
                (PHRASES | EXTRA_PHRASES)[field].format(
                    REGISTRY.scheme(expected["scheme_id"]).name
                ),
            )["text"]
            assert sentence in body["text"]


@pytest.mark.parametrize("scheme", REGISTRY.schemes, ids=lambda s: s.id)
@pytest.mark.parametrize("field", PHRASES)
def test_every_scheme_and_fact(client, scheme, field):
    ratio, exit_load, benchmark = EXPECTED[scheme.id]
    value = {
        "expense_ratio": f"is {ratio}, as of 24 December 2026.",
        "exit_load": f"is {exit_load.removeprefix('Exit load of ')}.",
        "min_sip": "minimum SIP investment",
        "min_lump_sum": "minimum lump sum investment",
        "riskometer": "is Very High.",
        "benchmark": f"is {benchmark}.",
        "lock_in": "does not state a lock-in period",
    }[field]

    body = ask(client, PHRASES[field].format(scheme.name))

    assert body["type"] == "answer"
    assert value in body["text"]
    assert f"{scheme.name} (Direct, Growth)" in body["text"]
    assert count_sentences(body["text"]) == 1
    assert ("₹100." in body["text"]) == field.startswith("min_")
    assert body["source_url"] == PAGES[scheme.id]
    assert body["last_updated"] and body["footer"]


@pytest.mark.parametrize("scheme", REGISTRY.schemes, ids=lambda s: s.id)
@pytest.mark.parametrize("field", EXTRA_PHRASES)
def test_every_scheme_and_extra_fact(client, scheme, field):
    nav, size, manager, holding, category = EXTRAS[scheme.id]
    value = {
        "nav": f"is {nav} per unit, as of 24 December 2026.",
        "aum": f"is {size}.",
        "fund_manager": manager,
        "holdings": f"as of 30 November 2026: {holding}",
        "category": f"is {category}.",
        "objective": 'as: "The scheme',
        "min_additional": "additional investment",
        "tax": "tax rule",
        "stamp_duty": "is 0.005% (from July 1st, 2020).",
        "registrar": "is CAMS.",
    }[field]

    body = ask(client, EXTRA_PHRASES[field].format(scheme.name))

    assert body["type"] == "answer"
    assert value in body["text"]
    assert f"{scheme.name} (Direct, Growth)" in body["text"]
    assert count_sentences(body["text"]) == 1
    assert body["source_url"] == PAGES[scheme.id]


@pytest.mark.parametrize(
    ("question", "kind"),
    [
        ("NAV growth of HDFC Mid Cap", "performance"),
        ("Will the NAV of HDFC Mid Cap go up?", "performance"),
        ("Is the NAV of HDFC Mid Cap too high?", "refusal"),
        ("Should I invest because of the fund manager of HDFC Mid Cap?", "refusal"),
        ("NAV of HDFC Mid Cap yesterday", "not_found"),
        ("NAV of HDFC Mid Cap in 2020", "not_found"),
        ("ISIN of HDFC Mid Cap", "not_found"),
        ("When was HDFC Mid Cap launched?", "not_found"),
        ("Capital gains statement of HDFC Mid Cap", "not_found"),
        ("Capital gains tax on HDFC Mid Cap", "answer"),
        ("How are returns taxed in HDFC Mid Cap?", "answer"),
        ("What is the NAV?", "clarify"),
        ("What does NAV mean?", "not_found"),
    ],
)
def test_limits_around_the_extra_facts(client, question, kind):
    assert ask(client, question)["type"] == kind
