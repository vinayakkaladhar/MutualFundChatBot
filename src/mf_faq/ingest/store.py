"""Writes the SQLite index."""

import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from mf_faq.ingest.errors import SourceError
from mf_faq.ingest.registry import Source
from mf_faq.ingest.scheme_page import FIELDS, Fact

_FIELD_LIST = ", ".join(f"'{field}'" for field in FIELDS)

SCHEMA = f"""
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE sources (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    scheme_id TEXT,
    url TEXT NOT NULL,
    title TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    content_hash TEXT
);
CREATE TABLE facts (
    scheme_id TEXT NOT NULL,
    field TEXT NOT NULL CHECK (field IN ({_FIELD_LIST})),
    value TEXT,
    display_text TEXT NOT NULL,
    as_of TEXT,
    source_id TEXT NOT NULL REFERENCES sources (id),
    PRIMARY KEY (scheme_id, field)
);
"""


@dataclass(frozen=True)
class IndexedSource:
    source: Source
    fetched_at: str  # ISO date, or ISO date and time in UTC
    content_hash: str | None = None
    facts: tuple[Fact, ...] = ()


def write_index(path: Path, items: list[IndexedSource], built_at: datetime) -> None:
    with closing(sqlite3.connect(path)) as db:
        db.execute("PRAGMA foreign_keys = ON")
        db.executescript(SCHEMA)
        db.execute("INSERT INTO meta VALUES ('built_at', ?)", (built_at.isoformat(),))
        for item in items:
            source = item.source
            db.execute(
                "INSERT INTO sources VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    source.id,
                    source.kind,
                    source.scheme_id,
                    source.url,
                    source.title,
                    item.fetched_at,
                    item.content_hash,
                ),
            )
            db.executemany(
                "INSERT INTO facts VALUES (?, ?, ?, ?, ?, ?)",
                [
                    (
                        fact.scheme_id,
                        fact.field,
                        fact.value,
                        fact.display_text,
                        fact.as_of.isoformat() if fact.as_of else None,
                        source.id,
                    )
                    for fact in item.facts
                ],
            )
        db.commit()
        if db.execute("PRAGMA integrity_check").fetchone() != ("ok",):
            raise SourceError("the new index failed its integrity check")


def read_fact_values(path: Path) -> dict[tuple[str, str], str | None]:
    with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as db:
        rows = db.execute("SELECT scheme_id, field, value FROM facts")
        return {(scheme_id, field): value for scheme_id, field, value in rows}
