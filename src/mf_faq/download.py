"""Loads the data that the daily GitHub workflow collected, if it is newer than this copy.

Run it once with: uv run python -m mf_faq.download
The app also does this by itself while it runs, if MF_FAQ_DATA_REPO is set.

It needs the GitHub CLI, signed in to any account that can see the repository.
"""

import json
import logging
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
from datetime import datetime
from pathlib import Path

from mf_faq.chunks import chunks_path, load_chunks
from mf_faq.config import get_settings
from mf_faq.embed import BgeEmbedder, Embedder
from mf_faq.ingest.errors import SourceError
from mf_faq.ingest.job import only_one_job
from mf_faq.ingest.registry import Registry, load_registry
from mf_faq.retrieve import check_index, load_index
from mf_faq.vectors import Vectors, remove_old_vectors, vectors_folder, vectors_path

WORKFLOW = "refresh-data.yml"
ARTIFACT = "groww-data"
CHECK_EVERY_SECONDS = 3600
TIMEOUT_SECONDS = 120

log = logging.getLogger("mf_faq.download")


def update(repo: str, index_path: Path, registry: Registry, embedder: Embedder) -> bool:
    """Replace this copy's data if GitHub has newer data. Return whether it did.

    Raises SourceError if anything is wrong, leaving the current data in use.
    """
    run = _latest_run(repo)
    current = load_index(index_path).built_at if index_path.exists() else None
    if run is None or (current and datetime.fromisoformat(run["createdAt"]) <= current):
        return False
    index_path.parent.mkdir(parents=True, exist_ok=True)
    # In the same folder, so that files can be moved into place in one step.
    with tempfile.TemporaryDirectory(dir=index_path.parent, prefix="download-") as folder:
        _gh("run", "download", str(run["databaseId"]), "-R", repo, "-n", ARTIFACT, "-D", folder)
        return _publish(Path(folder) / "index.sqlite", index_path, registry, embedder)


def _latest_run(repo: str) -> dict | None:
    """The newest successful run of the workflow itself.

    An artifact is never chosen by name alone: in a public repository, a stranger's pull request
    can create one with the same name.
    """
    fields = "databaseId,event,headBranch,createdAt"
    found = _gh(
        *("run", "list", "-R", repo, "--workflow", WORKFLOW, "--branch", "main"),
        *("--status", "success", "--limit", "20", "--json", fields),
    )
    try:
        runs = [
            run
            for run in json.loads(found)
            if run["event"] in ("schedule", "workflow_dispatch") and run["headBranch"] == "main"
        ]
        return max(runs, key=lambda run: datetime.fromisoformat(run["createdAt"]), default=None)
    except (ValueError, KeyError, TypeError) as error:
        raise SourceError("GitHub gave an unexpected list of runs") from error


def _gh(*arguments: str) -> str:
    environment = {name: value for name, value in os.environ.items() if name != "GROQ_API_KEY"}
    try:
        # The arguments are fixed, apart from the repository in the settings and a run number.
        return subprocess.run(  # noqa: S603
            ["gh", *arguments],  # noqa: S607
            env=environment,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=TIMEOUT_SECONDS,
            check=True,
        ).stdout
    except FileNotFoundError:
        raise SourceError("the GitHub CLI (gh) is not installed") from None
    except subprocess.TimeoutExpired:
        raise SourceError("GitHub took too long to answer") from None
    except subprocess.CalledProcessError as error:
        raise SourceError(f"GitHub CLI: {error.stderr.strip()[:300]}") from None


def _publish(new: Path, index_path: Path, registry: Registry, embedder: Embedder) -> bool:
    """Check the downloaded data as the app does at startup, then move it into place."""
    index = load_index(new)
    check_index(index, registry)
    _check_sources(index.sources, registry)
    load_chunks(chunks_path(new), index)
    vectors = Vectors(vectors_path(new), embedder.version)
    try:
        vectors.check(index)
    finally:
        vectors.close()

    with only_one_job(index_path):
        if index_path.exists() and index.built_at <= load_index(index_path).built_at:
            return False
        root = vectors_path(index_path)
        root.mkdir(exist_ok=True)
        folder = vectors_folder(root, index)
        shutil.rmtree(folder, ignore_errors=True)  # Left by a download that was cut off
        # The embeddings go first, so that the index never points to a missing folder.
        os.replace(vectors_folder(vectors_path(new), index), folder)
        os.replace(new, index_path)
        os.replace(chunks_path(new), chunks_path(index_path))
        remove_old_vectors(root)
    return True


def _check_sources(sources, registry: Registry) -> None:
    approved = {(source.id, source.url) for source in registry.sources}
    if not {(source.id, source.url) for source in sources} <= approved:
        raise SourceError("the downloaded data has a source that is not approved")


def keep_updated(
    repo: str, index_path: Path, registry: Registry, embedder: Embedder, stop: threading.Event
) -> None:
    """Check now and then every hour until told to stop. A problem never stops the app."""
    while True:
        try:
            if update(repo, index_path, registry, embedder):
                log.info("loaded newer data from GitHub")
        except (SourceError, OSError, sqlite3.Error) as error:
            log.warning("data not updated; the current data is still in use. %s", error)
        if stop.wait(CHECK_EVERY_SECONDS):
            return


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    settings = get_settings()
    if not settings.data_repo:
        log.error("Set MF_FAQ_DATA_REPO to the GitHub repository, such as owner/name.")
        return 1
    try:
        registry = load_registry(settings.corpus_dir / "sources.yaml")
        embedder = BgeEmbedder(settings.model_dir, download=True)
        changed = update(settings.data_repo, settings.index_path, registry, embedder)
    except (SourceError, OSError, sqlite3.Error) as error:
        log.error("Data not updated; any previous data is still in use. %s", error)
        return 1
    log.info("Loaded newer data from GitHub." if changed else "This copy is already up to date.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
