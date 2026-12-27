"""Builds a new index and publishes it only if every check passes."""

import fcntl
import hashlib
import os
import shutil
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from mf_faq.chunks import chunks_path, write_chunks
from mf_faq.embed import Embedder
from mf_faq.ingest.errors import SourceError
from mf_faq.ingest.fetch import Fetcher
from mf_faq.ingest.registry import Registry, Source, load_registry
from mf_faq.ingest.scheme_page import REQUIRED_FIELDS, parse_scheme_page
from mf_faq.ingest.store import IndexedSource, read_fact_values, write_index
from mf_faq.retrieve import load_index
from mf_faq.vectors import (
    Vectors,
    load_phrases,
    remove_old_vectors,
    vectors_folder,
    vectors_path,
    write_vectors,
)

# These change all the time, so only a value that appears or disappears is flagged.
ROUTINE_CHANGES = ("aum", "holdings")
# An expense ratio or NAV moving by more than this share of its old value is flagged for review.
LARGE_CHANGE = Decimal("0.2")


def run(corpus_dir: Path, index_path: Path, fetcher: Fetcher, embedder: Embedder) -> list[str]:
    """Rebuild the index and return warnings for a person to review.

    Raises SourceError if anything fails, leaving the previous index untouched.
    """
    registry = load_registry(corpus_dir / "sources.yaml")
    phrases = load_phrases(corpus_dir)
    index_path.parent.mkdir(parents=True, exist_ok=True)
    with _only_one_job(index_path):
        items, warnings = _collect(registry, fetcher)
        _check_complete(registry, items)
        warnings += _changes(index_path, items)
        building = index_path.with_name(f"{index_path.name}.building")
        chunks = chunks_path(index_path)
        chunks_building = chunks.with_name(f"{chunks.name}.building")
        vectors_root = vectors_path(index_path)
        folder = None
        building.unlink(missing_ok=True)
        try:
            write_index(building, items, datetime.now(UTC))
            index = load_index(building)
            folder = vectors_folder(vectors_root, index)
            write_vectors(vectors_root, index, embedder, phrases)
            vectors = Vectors(vectors_root, embedder.version)
            vectors.check(index)
            vectors.close()
            write_chunks(building, chunks_building)
            os.replace(building, index_path)
            folder = None  # The live index now uses it.
            os.replace(chunks_building, chunks)
            remove_old_vectors(vectors_root)
        finally:
            building.unlink(missing_ok=True)
            chunks_building.unlink(missing_ok=True)
            if folder:
                shutil.rmtree(folder, ignore_errors=True)
    return warnings


@contextmanager
def _only_one_job(index_path: Path) -> Iterator[None]:
    with open(index_path.with_name(f"{index_path.name}.lock"), "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SourceError("another ingestion job is already running") from None
        yield


def _collect(registry: Registry, fetcher: Fetcher) -> tuple[list[IndexedSource], list[str]]:
    items: list[IndexedSource] = []
    warnings: list[str] = []
    problems: list[str] = []
    for source in registry.sources:
        try:
            if source.kind == "scheme_page":
                item, notes = _from_web(source, registry, fetcher)
                items.append(item)
                warnings += notes
            elif source.checked_on is None:
                warnings.append(f"{source.id}: left out until a person checks it")
            else:
                items.append(IndexedSource(source, source.checked_on.isoformat()))
        except SourceError as error:
            problems.append(f"{source.id}: {error}")
    if problems:
        raise SourceError("; ".join(problems))
    return items, warnings


def _from_web(
    source: Source, registry: Registry, fetcher: Fetcher
) -> tuple[IndexedSource, list[str]]:
    content = fetcher.get_page(source.url)
    fetched_at = datetime.now(UTC).isoformat(timespec="seconds")
    facts, warnings = parse_scheme_page(content, registry.scheme(str(source.scheme_id)))
    digest = hashlib.sha256(content).hexdigest()
    return IndexedSource(source, fetched_at, digest, tuple(facts)), warnings


def _check_complete(registry: Registry, items: list[IndexedSource]) -> None:
    stated = {(f.scheme_id, f.field) for item in items for f in item.facts if f.value}
    missing = [
        f"{scheme.id}/{field}"
        for scheme in registry.schemes
        for field in REQUIRED_FIELDS
        if (scheme.id, field) not in stated
    ]
    if missing:
        raise SourceError(f"missing required facts: {', '.join(missing)}")


def _changes(index_path: Path, items: list[IndexedSource]) -> list[str]:
    if not index_path.exists():
        return []
    try:
        before = read_fact_values(index_path)
    except sqlite3.Error as error:
        return [f"previous index could not be read for comparison ({error})"]
    after = {(f.scheme_id, f.field): f.value for item in items for f in item.facts}
    return [
        f"{scheme_id}/{field} changed from {old!r} to {after.get((scheme_id, field))!r}"
        for (scheme_id, field), old in before.items()
        if _needs_review(field, old, after.get((scheme_id, field)))
    ]


def _needs_review(field: str, old: str | None, new: str | None) -> bool:
    if old and new and field in ROUTINE_CHANGES:
        return False
    if old and new and field in ("expense_ratio", "nav"):
        before, after = (Decimal(value.strip("₹%").replace(",", "")) for value in (old, new))
        return abs(after - before) > LARGE_CHANGE * before
    return old != new
