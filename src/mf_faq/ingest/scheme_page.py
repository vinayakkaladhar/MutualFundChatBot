"""Extracts the approved facts from a Groww scheme page.

Only the fields named here are read. Returns, ratings, rankings, pros and cons, and peer
comparisons are on the same page and must never reach the index.

A few values are in the page's data but not in what a reader sees, or contradict it, so they are
left out: ISIN, launch date, base expense ratio, portfolio turnover and minimum withdrawal.
"""

import json
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import Any

from bs4 import BeautifulSoup

from mf_faq.ingest.errors import SourceError
from mf_faq.ingest.registry import Scheme

REQUIRED_FIELDS = (
    "expense_ratio",
    "exit_load",
    "min_sip",
    "min_lump_sum",
    "riskometer",
    "benchmark",
)
CORE_FIELDS = (*REQUIRED_FIELDS, "lock_in")
# Always shown as stored, never in the language model's words. See assistant.py.
EXTRA_FIELDS = (
    "nav",
    "aum",
    "fund_manager",
    "holdings",
    "category",
    "objective",
    "min_additional",
    "tax",
    "stamp_duty",
    "registrar",
)
FIELDS = (*CORE_FIELDS, *EXTRA_FIELDS)

RISK_LABELS = ("Low to Moderate", "Moderately High", "Very High", "Low", "Moderate", "High")
VISIBLE_RISK = re.compile(rf"\b({'|'.join(RISK_LABELS)})\s+[Rr]isk\b")

MAX_EXPENSE_RATIO = Decimal(3)
MAX_MINIMUM_RUPEES = Decimal(99_999)
MAX_NAV = Decimal(1_000_000)
MAX_AUM_CRORE = Decimal(10_000_000)
TOP_HOLDINGS = 10

INDIA = timezone(timedelta(hours=5, minutes=30))


@dataclass(frozen=True)
class Fact:
    scheme_id: str
    field: str
    value: str | None  # None means the source does not state it
    display_text: str
    as_of: date | None = None


def parse_scheme_page(html: bytes, scheme: Scheme) -> tuple[list[Fact], list[str]]:
    """Return the scheme's facts and any warnings, or raise SourceError."""
    soup = BeautifulSoup(html, "html.parser")
    try:
        script = soup.find("script", id="__NEXT_DATA__")
        if script is None:
            raise SourceError("__NEXT_DATA__ is missing")
        data = json.loads(script.string or "")["props"]["pageProps"]["mfServerSideData"]
        return _extract(data, soup, scheme)
    except SourceError as error:
        raise SourceError(f"{scheme.id}: {error}") from error
    except (KeyError, IndexError, TypeError, ValueError, AttributeError) as error:
        raise SourceError(f"{scheme.id}: unexpected page data ({error!r})") from error


def _extract(
    data: dict[str, Any], soup: BeautifulSoup, scheme: Scheme
) -> tuple[list[Fact], list[str]]:
    if data["isin"] != scheme.isin:
        raise SourceError(f"ISIN is {data['isin']}, expected {scheme.isin}")
    # Groww uses either wording for the same plan and option.
    expected_names = (f"{scheme.name} Direct Growth", f"{scheme.name} Direct Plan Growth")
    if data["scheme_name"] not in expected_names:
        raise SourceError(f"name is {data['scheme_name']!r}, expected {expected_names[0]!r}")

    warnings = []
    if data["closed_scheme"]:
        warnings.append(f"{scheme.id}: source marks this scheme as closed")

    name = f"{scheme.name} (Direct, Growth)"

    ratio = _number(data, "expense_ratio", MAX_EXPENSE_RATIO)
    ratio_date = _expense_ratio_date(data, ratio)
    if ratio_date is None:
        warnings.append(f"{scheme.id}: latest expense history does not match expense_ratio")
    ratio_text = _percent(ratio)
    dated = f", as of {ratio_date.day} {ratio_date:%B %Y}" if ratio_date else ""

    exit_load = _text(data, "exit_load").rstrip(".")
    load_rule = re.sub(r"^Exit load of\s+", "", exit_load, flags=re.IGNORECASE)
    if load_rule != exit_load:
        load_sentence = f"The exit load of {name} is {load_rule}."
    else:
        load_sentence = f"The source states the exit load of {name} as: {exit_load}."

    min_sip = _rupees(data, "min_sip_investment")
    min_lump_sum = _rupees(data, "min_investment_amount")
    benchmark = _text(data, "benchmark_name")
    risk = _risk(data, soup)
    lock_in = _lock_in(data["lock_in"])

    def fact(field: str, value: str | None, sentence: str, as_of: date | None = None) -> Fact:
        return Fact(scheme.id, field, value, sentence, as_of)

    facts = [
        fact(
            "expense_ratio",
            ratio_text,
            f"The expense ratio of {name} is {ratio_text}{dated}.",
            ratio_date,
        ),
        fact("exit_load", exit_load, load_sentence),
        fact("min_sip", min_sip, f"The minimum SIP investment for {name} is ₹{min_sip}."),
        fact(
            "min_lump_sum",
            min_lump_sum,
            f"The minimum lump sum investment for {name} is ₹{min_lump_sum}.",
        ),
        fact("riskometer", risk, f"The riskometer classification of {name} is {risk}."),
        fact("benchmark", benchmark, f"The benchmark of {name} is {benchmark}."),
        fact(
            "lock_in",
            lock_in,
            f"The lock-in period of {name} is {lock_in}."
            if lock_in
            else f"The source does not state a lock-in period for {name}.",
        ),
    ]
    return facts + _extra_facts(data, scheme.id, name), warnings


def _extra_facts(data: dict[str, Any], scheme_id: str, name: str) -> list[Fact]:
    """Facts the assistant can do without. One that is missing is stored as not stated."""

    def fact(field: str, label: str, value: str | None, sentence: str, as_of=None) -> Fact:
        if value is None:
            return Fact(scheme_id, field, None, f"The source does not state the {label} of {name}.")
        return Fact(scheme_id, field, value, sentence, as_of)

    nav = nav_date = None
    # A NAV without its date would mislead.
    if data["nav"] is not None and data["nav_date"]:
        nav = f"₹{_indian(_number(data, 'nav', MAX_NAV))}"
        nav_date = datetime.strptime(data["nav_date"], "%d-%b-%Y").date()
    size = None
    if data["aum"] is not None:
        size = f"₹{_indian(_number(data, 'aum', MAX_AUM_CRORE))} crore"
    managers = _managers(data["fund_manager_details"])
    holdings, holdings_date = _holdings(data["holdings"])
    category = _optional(data, "category")
    kind = _optional(data, "sub_category")
    if category and kind:
        category = f"{category}, {kind}"
    objective = _optional(data, "description")
    objective = objective and objective.rstrip(".")
    additional = None
    if data["mini_additional_investment"] is not None:
        additional = f"₹{_rupees(data, 'mini_additional_investment')}"
    tax = _optional(data["category_info"] or {"tax_impact": None}, "tax_impact")
    tax_rule = re.sub(r"\.\s+(\w)", lambda m: f"; {m[1].lower()}", tax or "")
    tax_rule = tax_rule[:1].lower() + tax_rule[1:]
    duty = _optional(data, "stamp_duty")
    registrar = _optional(data, "registrar_agent")
    registrar = registrar and registrar.upper()

    return [
        fact(
            "nav",
            "NAV",
            nav,
            f"The NAV of {name} is {nav} per unit, as of {_long_date(nav_date)}.",
            nav_date,
        ),
        fact("aum", "fund size", size, f"The fund size (AUM) of {name} is {size}."),
        fact(
            "fund_manager",
            "fund managers",
            managers,
            f"The source lists these fund managers for {name}: {managers}.",
        ),
        fact(
            "holdings",
            "top holdings",
            holdings,
            f"The largest holdings of {name}, leaving out cash, as of "
            f"{_long_date(holdings_date)}: {holdings}.",
            holdings_date,
        ),
        fact("category", "category", category, f"The category of {name} is {category}."),
        fact(
            "objective",
            "investment objective",
            objective,
            f'The source gives the investment objective of {name} as: "{objective}".',
        ),
        fact(
            "min_additional",
            "minimum additional investment",
            additional,
            f"The minimum additional investment for {name} is {additional}.",
        ),
        fact("tax", "tax rule", tax, f"The source gives this tax rule for {name}: {tax_rule}"),
        fact("stamp_duty", "stamp duty", duty, f"The stamp duty on investing in {name} is {duty}."),
        fact(
            "registrar",
            "registrar",
            registrar,
            f"The registrar and transfer agent of {name} is {registrar}.",
        ),
    ]


def _long_date(day: date | None) -> str:
    return f"{day.day} {day:%B %Y}" if day else ""


def _india_date(moment: str) -> date:
    """The page's data holds midnight in India as the evening before in UTC."""
    return datetime.fromisoformat(moment).astimezone(INDIA).date()


def _indian(number: Decimal) -> str:
    """Group digits the Indian way, such as 1,09,847.79, with at least two decimals."""
    decimals = max(2, -int(number.normalize().as_tuple().exponent))
    whole, fraction = f"{number:.{decimals}f}".split(".")
    head, tail = whole[:-3], whole[-3:]
    groups = [tail]
    while head:
        groups.insert(0, head[-2:])
        head = head[:-2]
    return f"{','.join(groups)}.{fraction}"


def _optional(data: dict[str, Any], key: str) -> str | None:
    return _text(data, key) if data[key] else None


def _managers(people: list[dict[str, Any]] | None) -> str | None:
    # Never use the page data's fund_manager: it can name someone who left years ago.
    return (
        ", ".join(
            f"{_text(person, 'person_name')} (since {_india_date(person['date_from']):%B %Y})"
            for person in people or []
        )
        or None
    )


def _holdings(rows: list[dict[str, Any]] | None) -> tuple[str | None, date | None]:
    rows = [row for row in rows or [] if row["nature_name"] != "CASH" and row["corpus_per"]]
    if not rows:
        return None, None
    days = {_india_date(row["portfolio_date"]) for row in rows}
    if len(days) != 1:
        raise SourceError("holdings have different dates")
    rows.sort(key=lambda row: -row["corpus_per"])
    # Two decimals, as on the page; some pages' data has eight.
    largest = [
        f"{_text(row, 'company_name')} ({Decimal(str(row['corpus_per'])):.2f}%)"
        for row in rows[:TOP_HOLDINGS]
    ]
    return ", ".join(largest), days.pop()


def _number(data: dict[str, Any], key: str, maximum: Decimal) -> Decimal:
    raw = data[key]
    if raw is None or isinstance(raw, bool):
        raise SourceError(f"{key} is {raw!r}")
    try:
        number = Decimal(str(raw))
    except InvalidOperation:
        raise SourceError(f"{key} is not a number: {raw!r}") from None
    if not number.is_finite() or not 0 < number <= maximum:
        raise SourceError(f"{key} is outside the expected range: {raw!r}")
    return number


def _percent(number: Decimal) -> str:
    """Show at least two decimals, as the page does, without rounding any away."""
    decimals = max(2, -int(number.normalize().as_tuple().exponent))
    return f"{number:.{decimals}f}%"


def _rupees(data: dict[str, Any], key: str) -> str:
    amount = _number(data, key, MAX_MINIMUM_RUPEES)
    if amount != amount.to_integral_value():
        raise SourceError(f"{key} is not a whole number of rupees: {amount}")
    return f"{int(amount):,}"


def _text(data: dict[str, Any], key: str) -> str:
    raw = data[key]
    if not isinstance(raw, str) or not raw.strip():
        raise SourceError(f"{key} is empty")
    return " ".join(raw.split())


def _expense_ratio_date(data: dict[str, Any], ratio: Decimal) -> date | None:
    history = data["historic_fund_expense"] or []
    if not history:
        return None
    latest = max(history, key=lambda entry: entry["as_on_date"])
    if latest["expense_ratio"] is None or Decimal(str(latest["expense_ratio"])) != ratio:
        return None
    return datetime.fromisoformat(latest["as_on_date"]).date()


def _risk(data: dict[str, Any], soup: BeautifulSoup) -> str:
    # Never use nfo_risk: it disagrees with the page for several schemes.
    risk = data["return_stats"][0]["risk"]
    risk = re.sub(r"\s+Riskometer$", "", risk.strip())
    if risk not in RISK_LABELS:
        raise SourceError(f"unknown risk label: {risk!r}")
    for tag in soup(["script", "style"]):
        tag.decompose()
    visible = set(VISIBLE_RISK.findall(soup.get_text(" ")))
    if visible != {risk}:
        raise SourceError(f"risk is {risk!r} in the data but {sorted(visible)} on the page")
    return risk


def _lock_in(raw: dict[str, Any] | None) -> str | None:
    parts = []
    for unit in ("years", "months", "days"):
        count = (raw or {}).get(unit)
        if count:
            parts.append(f"{int(count)} {unit if int(count) != 1 else unit[:-1]}")
    return " ".join(parts) or None
