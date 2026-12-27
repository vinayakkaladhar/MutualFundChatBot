"""Reads the index. Each load is one complete version, even if a refresh happens meanwhile."""

import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta, timezone
from pathlib import Path

from mf_faq.ingest.errors import SourceError
from mf_faq.ingest.registry import Registry
from mf_faq.ingest.scheme_page import FIELDS

# Below this similarity a question has nothing to do with the facts. It is low on purpose: real
# questions and unanswerable ones score alike, so a higher limit would lose real ones. See
# "Phase 4 results" in docs/eval.md.
MIN_SIMILARITY = 0.5
# How many of a scheme's 17 chunks the language model is given. The right one was among the
# first nine for every test question.
TOP_CHUNKS = 10

INDIA = timezone(timedelta(hours=5, minutes=30))


@dataclass(frozen=True)
class IndexSource:
    id: str
    kind: str
    scheme_id: str | None
    url: str
    fetched_at: str

    @property
    def updated_on(self) -> date:
        """The date in India on which the source was fetched or its link checked."""
        moment = datetime.fromisoformat(self.fetched_at)
        return moment.astimezone(INDIA).date() if moment.tzinfo else moment.date()


@dataclass(frozen=True)
class Index:
    built_at: datetime
    sources: tuple[IndexSource, ...]
    facts: dict[tuple[str, str], str]  # (scheme_id, field) to its sentence
    values: dict[tuple[str, str], str | None]  # (scheme_id, field) to its bare value
    dates: dict[tuple[str, str], date]  # Only for facts whose source gives a date

    def scheme_page(self, scheme_id: str) -> IndexSource:
        return next(s for s in self.sources if s.scheme_id == scheme_id)

    def link(self, kind: str) -> IndexSource | None:
        return next((s for s in self.sources if s.kind == kind), None)

    def stale_sources(self, max_age_days: int) -> list[str]:
        """Scheme pages that have not been fetched recently. Links are checked by hand."""
        oldest = datetime.now(UTC) - timedelta(days=max_age_days)
        return [
            s.id
            for s in self.sources
            if s.scheme_id and datetime.fromisoformat(s.fetched_at) < oldest
        ]


def load_index(path: Path) -> Index:
    try:
        # mode=ro stops SQLite from creating an empty file when the index is missing.
        uri = f"{path.resolve().as_uri()}?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as db:
            db.execute("BEGIN")
            meta = dict(db.execute("SELECT key, value FROM meta"))
            sources = db.execute("SELECT id, kind, scheme_id, url, fetched_at FROM sources")
            facts = db.execute(
                "SELECT scheme_id, field, display_text, value, as_of FROM facts"
            ).fetchall()
            return Index(
                datetime.fromisoformat(meta["built_at"]),
                tuple(IndexSource(*row) for row in sources),
                {(scheme_id, field): text for scheme_id, field, text, _, _ in facts},
                {(scheme_id, field): value for scheme_id, field, _, value, _ in facts},
                {
                    (scheme_id, field): date.fromisoformat(as_of)
                    for scheme_id, field, _, _, as_of in facts
                    if as_of
                },
            )
    except (sqlite3.Error, KeyError, TypeError, ValueError) as error:
        raise SourceError(
            f"cannot read the index at {path}; run: python -m mf_faq.ingest"
        ) from error


def check_index(index: Index, registry: Registry) -> None:
    """Raise SourceError if the index cannot answer for every covered scheme."""
    expected = {(scheme.id, field) for scheme in registry.schemes for field in FIELDS}
    if set(index.facts) != expected or index.link("education_link") is None:
        raise SourceError("the index is incomplete; run: python -m mf_faq.ingest")
