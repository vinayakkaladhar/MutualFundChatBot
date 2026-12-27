"""Run the ingestion job: uv run python -m mf_faq.ingest"""

import logging
import sqlite3
import sys

import httpx

from mf_faq.chunks import chunks_path
from mf_faq.config import get_settings
from mf_faq.embed import BgeEmbedder
from mf_faq.ingest.errors import SourceError
from mf_faq.ingest.fetch import Fetcher
from mf_faq.ingest.job import run
from mf_faq.vectors import vectors_path

log = logging.getLogger("mf_faq.ingest")


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    settings = get_settings()
    try:
        # The first run downloads the model, about 65 MB.
        embedder = BgeEmbedder(settings.model_dir, download=True)
        with httpx.Client(timeout=30) as client:
            fetcher = Fetcher(client)
            warnings = run(settings.corpus_dir, settings.index_path, fetcher, embedder)
    except (SourceError, OSError, sqlite3.Error) as error:
        log.error("Index not updated; any previous index is still in use. %s", error)
        return 1
    for warning in warnings:
        log.warning("Review needed: %s", warning)
    log.info("Index updated: %s", settings.index_path)
    log.info("ChromaDB updated: %s", vectors_path(settings.index_path))
    log.info("Chunks updated: %s", chunks_path(settings.index_path))
    return 0


if __name__ == "__main__":
    sys.exit(main())
