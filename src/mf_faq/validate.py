"""Checks the language model's draft against the stored facts. Anything doubtful is rejected."""

import re
from decimal import Decimal

from mf_faq.chunks import Chunk
from mf_faq.generate import DraftAnswer
from mf_faq.respond import MAX_SENTENCES
from mf_faq.router import Router, find_fields, is_advice, is_performance
from mf_faq.text import normalise, to_words

_LINK = re.compile(r"https?:|www\.|\]\(|\b[\w-]+\.(?:com|in|org|net|gov|co|io)\b", re.IGNORECASE)
_SUGGESTION = re.compile(
    r"\b(?:should|must|ought|consider|recommended|better|ideal|attractive|competitive)\b"
)
_NEGATIVE = re.compile(
    r"\b(?:no|not|never|none|nil|without|free|cannot"
    r"|(?:is|are|do|does|did|has|have|wo|ca)nt)\b"
)
_NOT_STATED = re.compile(r"\bnot (?:state|stated|mention|mentioned|specify|specified|say)\b")
_RISK_LEVEL = re.compile(r"\b(?:low|moderate|moderately|high)\b")
# Words that change what a figure means, such as "after 1 year" for "within 1 year".
_CONDITION = re.compile(
    r"\b(?:within|after|before|beyond|until|more|less|above|below|over|under|max|maximum|most)\b"
)

_UNITS = {"percent": "%", "per cent": "%"}
_NUMBER_WORDS = dict(
    zip("one two three four five six seven eight nine ten".split(), range(1, 11), strict=True)
)
_NUMBER = re.compile(
    rf"(?<![\w.])(\d+(?:\.\d+)?|{'|'.join(_NUMBER_WORDS)})"
    r"[\s-]*(%|per ?cent\b|years?\b|months?\b|weeks?\b|days?\b)?"
)


class Rejected(Exception):
    """The draft must not be shown. The message names the check that failed."""


def check_draft(draft: DraftAnswer, chunks: list[Chunk], router: Router) -> str:
    """Return the answer text, or raise Rejected."""
    supplied = {chunk.id: chunk for chunk in chunks}
    if not draft.source_chunk_ids or not set(draft.source_chunk_ids) <= set(supplied):
        raise Rejected("source")
    cited = {supplied[chunk_id].field: supplied[chunk_id] for chunk_id in draft.source_chunk_ids}

    text = " ".join(sentence.strip() for sentence in draft.sentences).strip()
    sentences = split_sentences("\n".join(draft.sentences))
    if not 1 <= len(sentences) <= MAX_SENTENCES:
        raise Rejected("length")
    if _LINK.search(text):
        raise Rejected("link")

    words = to_words(normalise(text))
    groups, schemes = router.names_in(words)
    if schemes != {chunks[0].scheme_id} or groups & {"not_covered", "other_amcs"}:
        raise Rejected("scheme")
    if is_advice(words) or is_performance(words) or _SUGGESTION.search(words):
        raise Rejected("wording")

    for sentence in sentences:
        _check_sentence(sentence, cited, router)
    return text


def split_sentences(text: str) -> list[str]:
    text = re.sub(r"\b(rs|approx|no)\.\s*(?=\d)", r"\1 ", text, flags=re.IGNORECASE)
    return [part for part in re.split(r"(?<=[.!?।])\s+|\n+", text) if part.strip()]


def _check_sentence(sentence: str, cited: dict[str, Chunk], router: Router) -> None:
    """Every sentence must state one or more cited facts, each with its exact stored value."""
    words = to_words(normalise(sentence))
    fields = find_fields(router.without_names(words))
    if not fields or not fields <= set(cited):
        raise Rejected("unsupported")
    for field in fields:
        chunk = cited[field]
        if (
            not find_numbers(chunk.value or "")
            <= find_numbers(sentence)
            <= find_numbers(chunk.text)
        ):
            raise Rejected("number")
        stored = to_words(normalise(chunk.text))
        if not set(_CONDITION.findall(words)) <= set(_CONDITION.findall(stored)):
            raise Rejected("condition")
        if chunk.value is None:
            if not _NOT_STATED.search(words):
                raise Rejected("value")
        elif _NEGATIVE.search(words):
            raise Rejected("negative")
        if field in ("riskometer", "benchmark"):
            value = to_words(normalise(chunk.value or ""))
            if not re.search(rf"\b{re.escape(value)}\b", words):
                raise Rejected("value")
            if field == "riskometer" and _RISK_LEVEL.search(words.replace(value, "")):
                raise Rejected("value")


def find_numbers(text: str) -> set[str]:
    """Numbers with their units, written one way: "one year" and "1 years" are the same."""
    text = re.sub(r"(?<=\d),(?=\d)", "", normalise(text)).replace("₹", "")
    text = re.sub(r"\brs\.?(?=\s*\d)", "", text)
    found = set()
    for number, unit in _NUMBER.findall(text):
        if number in _NUMBER_WORDS:
            if not unit:  # "one of the facts"
                continue
            number = str(_NUMBER_WORDS[number])
        plain = f"{Decimal(number).normalize():f}"
        found.add(f"{plain} {_UNITS.get(unit, unit.rstrip('s'))}".strip())
    return found
