import pytest
from ingest_helpers import CORPUS, REGISTRY

from mf_faq.ingest.errors import SourceError
from mf_faq.router import Route, Router, load_router
from mf_faq.text import normalise

ROUTER = load_router(CORPUS, REGISTRY)


def route(question):
    return ROUTER.route(normalise(question))


@pytest.mark.parametrize("question", ["", "   ", "???", "🙂🙂", "..."])
def test_empty_questions(question):
    assert route(question) == Route("empty")


@pytest.mark.parametrize("question", ["Hi", "thanks", "What can you do?", "good morning"])
def test_greetings_explain_what_is_covered(question):
    assert route(question) == Route("help")


@pytest.mark.parametrize(
    ("question", "kind"),
    [
        ("Expense ratio and return of HDFC Mid Cap", "performance"),
        ("Good returns from HDFC Mid Cap?", "advisory"),
        ("Return of SBI Small Cap", "performance"),
        ("SBI Small Cap and HDFC Mid Cap exit load", "out_of_scope"),
        ("Hi, should I invest?", "advisory"),
    ],
)
def test_rule_order(question, kind):
    assert route(question).kind == kind


@pytest.mark.parametrize(
    "question",
    [
        "Redeem HDFC Mid Cap today, what exit load?",
        "What exit load do I pay on HDFC Large Cap?",
        "I am worried about charges, what is the expense ratio of HDFC Mid Cap?",
        "How much of my investment is charged as exit load in HDFC Mid Cap?",
        "Can I put 100 rupees in HDFC Small Cap as minimum SIP?",
    ],
)
def test_facts_worded_like_advice_are_still_facts(question):
    assert route(question).kind == "fact"


def test_unsupported_part_is_flagged():
    assert route("ISIN and exit load of HDFC Mid Cap") == Route(
        "fact", "hdfc-mid-cap", ("exit_load",), partial=True
    )


def test_overview_asks_for_every_field():
    assert len(route("Tell me about HDFC Mid Cap").fields) == 7


def test_aliases_must_match_the_registry():
    aliases = load_aliases_without_mid_cap()
    with pytest.raises(SourceError):
        Router(REGISTRY, aliases)


def load_aliases_without_mid_cap():
    import yaml

    from mf_faq.router import Aliases

    raw = yaml.safe_load((CORPUS / "aliases.yaml").read_text(encoding="utf-8"))
    del raw["schemes"]["hdfc-mid-cap"]
    return Aliases.model_validate(raw)


@pytest.mark.parametrize(
    ("question", "field"),
    [
        ("Can I make a one time purchase of Rs 500 in HDFC Large Cap?", "min_lump_sum"),
        ("What charge will I have to pay for selling HDFC Small Cap early?", "exit_load"),
        ("What percentage gets cut annually by HDFC Large Cap as a fee?", "expense_ratio"),
        ("HDFC Large Cap tracks its performance against which index?", "benchmark"),
        ("is there any holding time in HDFC Silver ETF FoF", "lock_in"),
        ("Is there a fee for leaving HDFC Silver ETF FoF early?", "exit_load"),
    ],
)
def test_fact_questions_that_were_once_misread(question, field):
    route = ROUTER.route(normalise(question))

    assert (route.kind, route.fields) == ("fact", (field,))


@pytest.mark.parametrize(
    "question",
    [
        "how much money can I make in HDFC Mid Cap",
        "will I have a crore if I hold HDFC Mid Cap",
        "HDFC Mid Cap gets how much annually",
        "HDFC Mid Cap performance against other funds",
    ],
)
def test_performance_questions_are_still_caught(question):
    assert ROUTER.route(normalise(question)).kind == "performance"
