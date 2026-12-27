"""Stores the embeddings that find each chunk in ChromaDB, on this computer.

A chunk is embedded several times: once as its own sentence and once for each phrase in
corpus/search_phrases.yaml. Its score is that of its closest match. One embedding of the full
sentence is not enough, because the sentences are nearly the same apart from the fact's name.

Each build of the index has its own folder, named after its build time. A refresh therefore
never changes the folder that a running app is using.
"""

import re
import shutil
import threading
from collections import Counter
from contextlib import suppress
from pathlib import Path

import chromadb
import numpy as np
import yaml
from chromadb.api import ClientAPI
from chromadb.config import Settings as ChromaSettings

from mf_faq.embed import DIMENSIONS, Embedder
from mf_faq.ingest.errors import SourceError
from mf_faq.ingest.scheme_page import FIELDS
from mf_faq.retrieve import Index

COLLECTION = "facts"
_FOLDER = re.compile(r"\d{8}T\d{12}")
_NAME = re.compile(r"\bHDFC [^()]+ \(Direct, Growth\)")


def vectors_path(index_path: Path) -> Path:
    return index_path.with_name("chroma")


def vectors_folder(root: Path, index: Index) -> Path:
    return root / f"{index.built_at:%Y%m%dT%H%M%S%f}"


def load_phrases(corpus_dir: Path) -> dict[str, list[str]]:
    path = corpus_dir / "search_phrases.yaml"
    try:
        phrases = yaml.safe_load(path.read_text("utf-8"))
        every = [phrase for field in FIELDS for phrase in phrases[field]]
        if set(phrases) != set(FIELDS) or not all(phrases.values()):
            raise ValueError("it must have phrases for every fact and nothing else")
        if not all(isinstance(phrase, str) and phrase.strip() for phrase in every):
            raise ValueError("a phrase is empty or not text")
        if len(every) != len({phrase.lower() for phrase in every}):
            raise ValueError("a phrase is repeated")
    except (OSError, yaml.YAMLError, KeyError, TypeError, AttributeError, ValueError) as error:
        raise SourceError(f"cannot use {path}: {error}") from error
    return phrases


def own_text(sentence: str) -> str:
    """A chunk's sentence without the scheme's name, which would only blur the comparison."""
    return _NAME.sub("the scheme", sentence)


def _connect(folder: Path) -> ClientAPI:
    return chromadb.PersistentClient(
        str(folder.resolve()), settings=ChromaSettings(anonymized_telemetry=False)
    )


def write_vectors(
    root: Path, index: Index, embedder: Embedder, phrases: dict[str, list[str]]
) -> None:
    """Embed every way of asking for each fact and save them in the folder for that index."""
    rows = [
        (scheme_id, field, number, text)
        for (scheme_id, field), sentence in index.facts.items()
        for number, text in enumerate([own_text(sentence), *phrases[field]])
    ]
    client = _connect(vectors_folder(root, index))
    try:
        collection = client.create_collection(
            COLLECTION,
            embedding_function=None,  # Chroma's own would download another model.
            configuration={"hnsw": {"space": "cosine"}},
            metadata={"embedding_model": embedder.version, "rows": len(rows)},
        )
        texts = [text for _, _, _, text in rows]
        collection.add(
            ids=[f"{scheme_id}/{field}#{number}" for scheme_id, field, number, _ in rows],
            documents=texts,
            metadatas=[{"scheme_id": s, "field": field} for s, field, _, _ in rows],
            embeddings=embedder.embed(texts),
        )
    finally:
        client.close()


def remove_old_vectors(root: Path) -> None:
    """Keep the newest folder and the one before it, which an app may still be reading."""
    folders = sorted(path for path in root.iterdir() if _FOLDER.fullmatch(path.name))
    for folder in folders[:-2]:
        shutil.rmtree(folder, ignore_errors=True)


class Vectors:
    """Searches the folder that belongs to the current index."""

    def __init__(self, root: Path, version: str) -> None:
        self._root = root
        self._version = version
        self._lock = threading.Lock()
        self._folder: Path | None = None
        self._client: ClientAPI | None = None

    def rank(self, index: Index, scheme_id: str, question: np.ndarray) -> list[tuple[str, float]]:
        """One scheme's fields and their similarity to an embedded question, best first."""
        expected = {field for scheme, field in index.facts if scheme == scheme_id}
        with self._lock:
            collection = self._open(index)
            try:
                found = collection.query(
                    query_embeddings=[question],
                    n_results=self._rows[scheme_id],
                    where={"scheme_id": scheme_id},
                    include=["metadatas", "distances"],
                )
            except Exception as error:  # noqa: BLE001
                raise self._unusable() from error
        best: dict[str, float] = {}
        for metadata, distance in zip(found["metadatas"][0], found["distances"][0], strict=True):
            # Results come closest first, so the first match for a field is its best.
            best.setdefault(str(metadata["field"]), 1 - distance)
        if set(best) != expected:
            raise self._unusable()
        return list(best.items())

    def check(self, index: Index) -> None:
        """Raise SourceError unless the folder matches the index and the embedding model."""
        with self._lock:
            self._open(index)

    def close(self) -> None:
        if self._client:
            with suppress(Exception):
                self._client.close()
        self._client = self._folder = None

    def _open(self, index: Index) -> chromadb.Collection:
        folder = vectors_folder(self._root, index)
        if folder != self._folder:
            self.close()
            if not folder.is_dir():  # Chroma would create an empty one.
                raise self._unusable()
            try:
                self._client = _connect(folder)
                self._collection = self._client.get_collection(COLLECTION, embedding_function=None)
                self._check_contents(index)
            except Exception as error:  # noqa: BLE001
                self.close()
                raise self._unusable() from error
            self._folder = folder
        return self._collection

    def _check_contents(self, index: Index) -> None:
        stored = self._collection.get(include=["documents", "embeddings", "metadatas"])
        documents = dict(zip(stored["ids"], stored["documents"], strict=True))
        texts = {f"{s}/{field}#0": own_text(text) for (s, field), text in index.facts.items()}
        about = self._collection.metadata or {}
        embeddings = np.asarray(stored["embeddings"])
        if (
            about.get("embedding_model") != self._version
            or {row: text for row, text in documents.items() if row.endswith("#0")} != texts
            or embeddings.shape != (about.get("rows"), DIMENSIONS)
            or not np.allclose(np.linalg.norm(embeddings, axis=1), 1, atol=1e-3)
        ):
            raise ValueError("contents differ")
        self._rows = Counter(str(metadata["scheme_id"]) for metadata in stored["metadatas"])

    def _unusable(self) -> SourceError:
        return SourceError(
            f"the ChromaDB data in {self._root} is missing, damaged or does not match the index "
            "and embedding model; run: python -m mf_faq.ingest"
        )
