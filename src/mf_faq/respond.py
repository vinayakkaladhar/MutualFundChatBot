"""Turns a route into a response. Every message, link and date comes from here or the index."""

from datetime import date
from typing import Literal

from pydantic import BaseModel

from mf_faq.ingest.registry import Registry
from mf_faq.retrieve import Index, IndexSource
from mf_faq.router import Route

MAX_SENTENCES = 3


class Answer(BaseModel):
    type: Literal["answer", "refusal", "performance", "clarify", "not_found", "privacy", "error"]
    text: str
    source_url: str | None = None
    last_updated: date | None = None
    footer: str | None = None


PRIVACY = Answer(
    type="privacy",
    text="Your message seems to contain personal details, so I have not used or saved it. "
    "Please ask again without any PAN, Aadhaar, account, phone, email or OTP details.",
)
TOO_LONG = Answer(type="error", text="Please keep your question to 500 characters or fewer.")
BAD_REQUEST = Answer(type="error", text="Please send a question as text.")
TOO_MANY = Answer(
    type="error", text="There have been too many questions in a short time. Please try again soon."
)
FAILED = Answer(type="error", text="Something went wrong. Please try again later.")

REFUSAL = (
    "I can only share facts about mutual fund schemes, so I can't advise on whether to invest "
    "or which fund is better. SEBI's investor guide explains how mutual funds work."
)
PERFORMANCE = (
    "I can't share or compare returns. HDFC Mutual Fund's official factsheets have "
    "performance details."
)
PERFORMANCE_NO_LINK = (
    "I can't share or compare returns. HDFC Mutual Fund publishes performance details in its "
    "official factsheets, but I don't have a confirmed link to them yet."
)
# Rules cannot spot every request for advice, so the fallback replies also say this.
NO_ADVICE = "I share facts only and can't advise on investments."
FACTS = (
    "NAV, expense ratio, exit load, minimum investment, riskometer, benchmark, fund size, "
    "managers, holdings and tax rule"
)


def respond(route: Route, index: Index, registry: Registry) -> Answer:
    names = [scheme.name for scheme in registry.schemes]
    schemes = f"{', '.join(names[:-1])} or {names[-1]}"
    guide = index.link("education_link")
    page = index.scheme_page(route.scheme_id) if route.scheme_id else None
    nearest = page or guide

    match route.kind:
        case "fact":
            return _with_source("answer", _facts_text(route, index), page)
        case "advisory":
            return _with_source("refusal", REFUSAL, guide)
        case "performance":
            factsheets = index.link("performance_link")
            text = PERFORMANCE if factsheets else PERFORMANCE_NO_LINK
            return _with_source("performance", text, factsheets)
        case "empty":
            return Answer(type="clarify", text="Please type a question about one of the schemes.")
        case "help":
            return Answer(
                type="clarify",
                text=f"I can tell you the {FACTS} of {schemes}. Which would you like?",
            )
        case "multi_scheme":
            return Answer(
                type="clarify",
                text=f"I can answer about one scheme at a time. Please choose {schemes}.",
            )
        case "unclear_scheme":
            return Answer(type="clarify", text=f"Which scheme do you mean: {schemes}?")
        case "unclear_silver":
            return Answer(
                type="clarify",
                text="Do you mean HDFC Silver ETF FoF? I don't cover HDFC Silver ETF, which is a "
                "separate product.",
            )
        case "out_of_scope":
            text = f"I can't help with that. I only cover the {FACTS} of {schemes}. {NO_ADVICE}"
        case "plan_not_covered":
            text = "I only cover the Direct Plan with the Growth option, so I don't have that."
        case "procedure":
            text = "Steps for statements, reports and account services are not in my sources."
        case "definition":
            text = f"Definitions are not in my sources. I can tell you a scheme's {FACTS}."
        case "not_found" | "unclear_topic":
            text = f"That is not in my sources. I can tell you a scheme's {FACTS}. {NO_ADVICE}"
    return _with_source("not_found", text, nearest)


def verified(text: str, page: IndexSource) -> Answer:
    """Wrap a draft that has passed every check in validate.py."""
    return _with_source("answer", text, page)


def unverified(page: IndexSource) -> Answer:
    text = f"I couldn't produce a verified answer to that. {NO_ADVICE}"
    return _with_source("not_found", text, page)


def _facts_text(route: Route, index: Index) -> str:
    sentences = [index.facts[str(route.scheme_id), field] for field in route.fields]
    if len(sentences) + route.partial > MAX_SENTENCES:
        sentences = [*sentences[: MAX_SENTENCES - 1], "The source page has more details."]
    elif route.partial:
        sentences.append("The other detail you asked for is not in my sources.")
    return " ".join(sentences)


def _with_source(kind: str, text: str, source: IndexSource | None) -> Answer:
    if source is None:
        return Answer(type=kind, text=text)
    day = source.updated_on
    return Answer(
        type=kind,
        text=text,
        source_url=source.url,
        last_updated=day,
        footer=f"Last updated from sources: {day.day} {day:%B %Y}",
    )
