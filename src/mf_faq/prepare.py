"""Builds the app's data from dataset/, which the daily GitHub workflow keeps up to date.

Run it with: uv run python -m mf_faq.prepare
It does not contact Groww. The first run downloads the embedding model.
"""

import logging
import os
import shutil
import sqlite3
import sys
from pathlib import Path

from mf_faq.chunks import chunks_path, load_chunks
from mf_faq.config import get_settings
from mf_faq.embed import BgeEmbedder, Embedder
from mf_faq.ingest.errors import SourceError
from mf_faq.ingest.job import only_one_job
from mf_faq.ingest.registry import check_sources, load_registry
from mf_faq.retrieve import check_index, load_index
from mf_faq.vectors import (
    Vectors,
    load_phrases,
    remove_old_vectors,
    vectors_folder,
    vectors_path,
    write_vectors,
)

DATASET = Path("dataset")

log = logging.getLogger("mf_faq.prepare")


def prepare(dataset: Path, corpus_dir: Path, index_path: Path, embedder: Embedder) -> None:
    """Replace the app's data with the dataset. Raises SourceError if anything is wrong."""
    source = dataset / "index.sqlite"
    registry = load_registry(corpus_dir / "sources.yaml")
    phrases = load_phrases(corpus_dir)
    index = load_index(source)
    check_index(index, registry)
    check_sources(index.sources, registry)
    load_chunks(chunks_path(source), index)

    index_path.parent.mkdir(parents=True, exist_ok=True)
    with only_one_job(index_path):
        root = vectors_path(index_path)
        vectors = Vectors(root, embedder.version)
        try:
            vectors.check(index)  # Already built by an earlier run
        except SourceError:
            shutil.rmtree(vectors_folder(root, index), ignore_errors=True)
            write_vectors(root, index, embedder, phrases)
            vectors.check(index)
        finally:
            vectors.close()
        for new, live in (
            (source, index_path),
            (chunks_path(source), chunks_path(index_path)),
        ):
            building = live.with_name(f"{live.name}.building")
            shutil.copyfile(new, building)
            os.replace(building, live)
        remove_old_vectors(root)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    settings = get_settings()
    try:
        embedder = BgeEmbedder(settings.model_dir, download=True)
        prepare(DATASET, settings.corpus_dir, settings.index_path, embedder)
        built_at = load_index(settings.index_path).built_at
    except (SourceError, OSError, sqlite3.Error) as error:
        log.error("Data not prepared. %s", error)
        return 1
    log.info("Ready, with data collected at %s", built_at.isoformat(timespec="seconds"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
