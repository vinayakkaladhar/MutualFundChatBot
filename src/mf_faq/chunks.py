"""The chunks file: every stored fact as one chunk, in one JSON file next to the index.

The language model is only ever given chunks from this file. Ingestion writes it
together with the index.
"""

import json
import sqlite3
from contextlib import closing
from pathlib import Path

from pydantic import BaseModel, ConfigDict, ValidationError

from mf_faq.ingest.errors import SourceError
from mf_faq.retrieve import Index


class Chunk(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str  # scheme_id/field
    scheme_id: str
    field: str
    text: str
    value: str | None  # None when the source does not state it
    as_of: str | None
    source_id: str
    source_url: str


class ChunkFile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    built_at: str
    chunks: list[Chunk]


def chunks_path(index_path: Path) -> Path:
    return index_path.with_name("chunks.json")


def write_chunks(index_path: Path, path: Path) -> None:
    """Write every fact in the index to one file."""
    with closing(sqlite3.connect(f"{index_path.resolve().as_uri()}?mode=ro", uri=True)) as db:
        (built_at,) = db.execute("SELECT value FROM meta WHERE key = 'built_at'").fetchone()
        rows = db.execute(
            "SELECT f.scheme_id || '/' || f.field, f.scheme_id, f.field, f.display_text, f.value,"
            " f.as_of, f.source_id, s.url FROM facts f JOIN sources s ON s.id = f.source_id"
            " ORDER BY f.rowid"
        ).fetchall()
    chunks = [Chunk(**dict(zip(Chunk.model_fields, row, strict=True))) for row in rows]
    content = ChunkFile(built_at=built_at, chunks=chunks).model_dump()
    path.write_text(json.dumps(content, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def load_chunks(path: Path, index: Index) -> list[Chunk]:
    """Read the chunks file, checking that it says the same as the index."""
    try:
        chunks = ChunkFile.model_validate_json(path.read_bytes()).chunks
    except (OSError, ValidationError) as error:
        raise SourceError(f"cannot read {path}; run: python -m mf_faq.ingest") from error
    if len(chunks) != len(index.facts) or index.facts != {
        (chunk.scheme_id, chunk.field): chunk.text for chunk in chunks
    }:
        raise SourceError(f"{path} does not match the index; run: python -m mf_faq.ingest")
    return chunks
