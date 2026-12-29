import json

import pytest
from ingest_helpers import NEXT_DATA, REGISTRY, edit_data, page

from mf_faq.ingest.errors import SourceError
from mf_faq.ingest.scheme_page import CORE_FIELDS, EXTRA_FIELDS, FIELDS, parse_scheme_page

# From docs/eval.md, read from the pages on 27 December 2026.
YEAR = "Exit load of 1% if redeemed within 1 year"
EXPECTED = {
    "hdfc-mid-cap": ("0.73%", YEAR, "NIFTY Midcap 150 Total Return Index"),
    "hdfc-small-cap": ("0.78%", YEAR, "BSE 250 SmallCap Total Return Index"),
    "hdfc-large-cap": ("1.00%", YEAR, "NIFTY 100 Total Return Index"),
    "hdfc-silver-fof": (
        "0.22%",
        "Exit load of 1%, if redeemed within 15 days",
        "Domestic Price of Silver",
    ),
    "hdfc-multi-cap": ("0.94%", YEAR, "Nifty 500 Multicap 50:25:25 Total Return Index"),
    "hdfc-flexi-cap": ("0.74%", YEAR, "NIFTY 500 Total Return Index"),
    "hdfc-large-mid-cap": ("0.89%", YEAR, "NIFTY Large Midcap 250 Total Return Index"),
    "hdfc-focused": ("0.82%", YEAR, "NIFTY 500 Total Return Index"),
    "hdfc-value": ("1.08%", YEAR, "NIFTY 500 Total Return Index"),
    "hdfc-balanced-advantage": (
        "0.77%",
        "Exit Load for units in excess of 15% of the investment,1% will be charged for "
        "redemption within 1 year",
        "NIFTY 50 Hybrid Composite Debt 50:50 Index",
    ),
}
EQUITY_TAX = (
    "If you redeem within one year, returns are taxed at 20%. If you redeem after one year, "
    "returns exceeding Rs 1.25 lakh in a financial year are taxed at 12.5%."
)
# NAV, fund size, first manager, largest holding and category, as shown on the saved pages.
EXTRAS = {
    "hdfc-mid-cap": (
        "₹230.813",
        "₹1,09,847.79 crore",
        "Chirag Setalvad (since January 2013)",
        "The Federal Bank Ltd (4.39%)",
        "Equity, Mid Cap",
    ),
    "hdfc-small-cap": (
        "₹155.076",
        "₹40,825.89 crore",
        "Chirag Setalvad (since June 2014)",
        "Firstsource Solutions Ltd (4.00%)",
        "Equity, Small Cap",
    ),
    "hdfc-large-cap": (
        "₹1,272.418",
        "₹41,863.23 crore",
        "Rahul Baijal (since July 2022)",
        "ICICI Bank Ltd (10.36%)",
        "Equity, Large Cap",
    ),
    "hdfc-silver-fof": (
        "₹24.3847",
        "₹3,222.10 crore",
        "Arun Agarwal (since February 2023)",
        "HDFC Silver ETF Regular - Growth (100.20%)",
        "Commodities, Silver",
    ),
    "hdfc-multi-cap": (
        "₹20.086",
        "₹21,151.56 crore",
        "Amar Kalkundrikar (since September 2025)",
        "HDFC Bank Ltd (4.46%)",
        "Equity, Multi Cap",
    ),
    "hdfc-flexi-cap": (
        "₹2,425.275",
        "₹1,24,983.04 crore",
        "Amit Ganatra (since February 2026)",
        "ICICI Bank Ltd (9.64%)",
        "Equity, Flexi Cap",
    ),
    "hdfc-large-mid-cap": (
        "₹373.464",
        "₹31,005.54 crore",
        "Gopal Agrawal (since July 2020)",
        "ICICI Bank Ltd (4.19%)",
        "Equity, Large & MidCap",
    ),
    "hdfc-focused": (
        "₹288.529",
        "₹30,230.02 crore",
        "Amit Ganatra (since February 2026)",
        "ICICI Bank Ltd (10.10%)",
        "Equity, Focused",
    ),
    "hdfc-value": (
        "₹921.264",
        "₹9,031.20 crore",
        "Gopal Agrawal (since September 2026)",
        "ICICI Bank Ltd (7.00%)",
        "Equity, Value Oriented",
    ),
    "hdfc-balanced-advantage": (
        "₹583.142",
        "₹1,10,118.08 crore",
        "Anil Bamboli (since July 2022)",
        "ICICI Bank Ltd (5.97%)",
        "Hybrid, Dynamic Asset Allocation",
    ),
}
MID_CAP = REGISTRY.scheme("hdfc-mid-cap")


def parse(change=None, html=None):
    html = html or page("groww-hdfc-mid-cap")
    facts, warnings = parse_scheme_page(edit_data(html, change) if change else html, MID_CAP)
    return {fact.field: fact for fact in facts}, warnings


@pytest.mark.parametrize("scheme", REGISTRY.schemes, ids=lambda s: s.id)
def test_saved_pages_give_the_expected_facts(scheme):
    facts, warnings = parse_scheme_page(page(f"groww-{scheme.id}"), scheme)
    values = {fact.field: fact.value for fact in facts}
    ratio, exit_load, benchmark = EXPECTED[scheme.id]

    assert {field: values[field] for field in CORE_FIELDS} == {
        "expense_ratio": ratio,
        "exit_load": exit_load,
        "min_sip": "100",
        "min_lump_sum": "100",
        "riskometer": "Very High",
        "benchmark": benchmark,
        "lock_in": None,
    }
    assert set(values) == set(FIELDS)
    assert warnings == []
    assert all(scheme.name in fact.display_text for fact in facts)


@pytest.mark.parametrize("scheme_id", ["hdfc-mid-cap", "hdfc-small-cap", "hdfc-large-cap"])
def test_fixtures_contain_the_misleading_risk_field(scheme_id):
    data = json.loads(NEXT_DATA.search(page(f"groww-{scheme_id}"))[2])

    nfo_risk = data["props"]["pageProps"]["mfServerSideData"]["nfo_risk"]
    assert nfo_risk.startswith("Moderately High")


def test_display_text_reads_as_a_sentence():
    facts, _ = parse()

    name = "HDFC Mid Cap Fund (Direct, Growth)"
    assert facts["expense_ratio"].display_text == (
        f"The expense ratio of {name} is 0.73%, as of 24 December 2026."
    )
    assert facts["exit_load"].display_text == (
        f"The exit load of {name} is 1% if redeemed within 1 year."
    )
    assert facts["lock_in"].display_text == (
        f"The source does not state a lock-in period for {name}."
    )


@pytest.mark.parametrize("scheme", REGISTRY.schemes, ids=lambda s: s.id)
def test_saved_pages_give_the_expected_extra_facts(scheme):
    facts = {f.field: f for f in parse_scheme_page(page(f"groww-{scheme.id}"), scheme)[0]}
    nav, size, manager, holding, category = EXTRAS[scheme.id]

    assert (facts["nav"].value, str(facts["nav"].as_of)) == (nav, "2026-12-24")
    assert facts["aum"].value == size
    assert facts["fund_manager"].value.startswith(manager)
    assert "Prashant Jain" not in facts["fund_manager"].value  # Left, but still in the page data
    assert facts["holdings"].value.startswith(holding)
    assert "Repo" not in facts["holdings"].value
    assert str(facts["holdings"].as_of) == "2026-11-30"
    assert facts["category"].value == category
    assert facts["min_additional"].value == "₹100"
    assert (facts["tax"].value == EQUITY_TAX) == (scheme.id != "hdfc-silver-fof")
    assert facts["stamp_duty"].value == "0.005% (from July 1st, 2020)"
    assert facts["registrar"].value == "CAMS"
    assert facts["objective"].value.lower().startswith("the scheme")


def test_missing_extra_facts_are_not_stated_and_do_not_stop_ingestion():
    empty = "nav aum fund_manager_details holdings category description category_info"
    empty += " mini_additional_investment stamp_duty registrar_agent"
    facts, _ = parse(lambda d: d.update(dict.fromkeys(empty.split())))

    for field in EXTRA_FIELDS:
        assert facts[field].value is None
        assert facts[field].display_text.startswith("The source does not state the ")


def test_nav_without_a_date_is_not_used():
    assert parse(lambda d: d.update(nav_date=None))[0]["nav"].value is None


def test_unusual_exit_load_is_quoted_as_published():
    facts, _ = parse(lambda d: d.update(exit_load="Nil"))

    assert facts["exit_load"].display_text.endswith("(Direct, Growth) as: Nil.")


def test_stated_lock_in_is_kept():
    facts, _ = parse(lambda d: d.update(lock_in={"years": 3, "months": None, "days": None}))

    assert facts["lock_in"].value == "3 years"


def test_extra_decimals_are_not_rounded_away():
    def change(data):
        data["expense_ratio"] = "0.735"
        data["historic_fund_expense"][0]["expense_ratio"] = 0.735

    assert parse(change)[0]["expense_ratio"].value == "0.735%"


def test_date_is_dropped_when_expense_history_disagrees():
    facts, warnings = parse(lambda d: d["historic_fund_expense"][0].update(expense_ratio=0.5))

    assert facts["expense_ratio"].as_of is None
    assert "as of" not in facts["expense_ratio"].display_text
    assert len(warnings) == 1


def test_risk_label_suffix_is_removed():
    facts, _ = parse(lambda d: d["return_stats"][0].update(risk="Very High Riskometer"))

    assert facts["riskometer"].value == "Very High"


def test_closed_scheme_is_flagged():
    assert "closed" in parse(lambda d: d.update(closed_scheme=True))[1][0]


@pytest.mark.parametrize(
    "change",
    [
        pytest.param({"isin": "INF179KA1RW5"}, id="wrong isin"),
        pytest.param({"scheme_name": "HDFC Mid Cap Fund Growth"}, id="regular plan"),
        pytest.param({"expense_ratio": None}, id="null ratio"),
        pytest.param({"expense_ratio": "0"}, id="zero ratio"),
        pytest.param({"expense_ratio": "-1"}, id="negative ratio"),
        pytest.param({"expense_ratio": "73"}, id="ratio too high"),
        pytest.param({"expense_ratio": "NaN"}, id="ratio not finite"),
        pytest.param({"expense_ratio": "n/a"}, id="text ratio"),
        pytest.param({"min_sip_investment": 0}, id="zero sip"),
        pytest.param({"min_sip_investment": 999999999}, id="placeholder sip"),
        pytest.param({"min_investment_amount": 100.5}, id="fractional rupees"),
        pytest.param({"exit_load": " "}, id="blank exit load"),
        pytest.param({"benchmark_name": None}, id="no benchmark"),
        pytest.param({"return_stats": []}, id="no risk"),
        pytest.param({"nav": -5}, id="negative nav"),
        pytest.param({"nav_date": "soon"}, id="unreadable nav date"),
        pytest.param({"aum": "lots"}, id="text fund size"),
        pytest.param({"return_stats": [{"risk": "Extreme"}]}, id="unknown risk"),
        pytest.param({"return_stats": [{"risk": "High"}]}, id="risk differs from page"),
    ],
)
def test_untrustworthy_data_is_rejected(change):
    with pytest.raises(SourceError, match="hdfc-mid-cap"):
        parse(lambda d: d.update(change))


@pytest.mark.parametrize(
    "html",
    [
        b"<html><body>Access denied. Please log in.</body></html>",
        b'<script id="__NEXT_DATA__">{not json</script>',
        b'<script id="__NEXT_DATA__">{"props": {}}</script>',
        b'<script id="__NEXT_DATA__"></script>',
    ],
)
def test_pages_without_usable_data_are_rejected(html):
    with pytest.raises(SourceError):
        parse(html=html)
