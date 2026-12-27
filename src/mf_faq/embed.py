"""Turns text into embeddings with a BGE model that runs on this computer."""

import hashlib
from pathlib import Path
from typing import Protocol

import numpy as np

from mf_faq.ingest.errors import SourceError

MODEL_NAME = "BAAI/bge-small-en-v1.5"
DIMENSIONS = 384


class Embedder(Protocol):
    version: str  # Embeddings can only be compared if this is the same

    def embed(self, texts: list[str]) -> np.ndarray:
        """Return one row of length 1 for each text."""
        ...


class BgeEmbedder:
    def __init__(self, model_dir: Path, download: bool = False) -> None:
        """Load the model from local files. Only ingestion may download it."""
        from fastembed import TextEmbedding  # Slow to import

        try:
            self._model = TextEmbedding(
                MODEL_NAME,
                cache_dir=str(model_dir),
                # Other processors can use a different copy of the model.
                providers=["CPUExecutionProvider"],
                local_files_only=not download,
            )
            model_file = next(model_dir.rglob("model_optimized.onnx"))
        except (ValueError, OSError, StopIteration) as error:
            raise SourceError(
                f"no embedding model in {model_dir}; run: python -m mf_faq.ingest"
            ) from error
        digest = hashlib.sha256(model_file.read_bytes()).hexdigest()
        self.version = f"{MODEL_NAME}@{digest[:12]}"

    def embed(self, texts: list[str]) -> np.ndarray:
        rows = np.array(list(self._model.embed(texts)), dtype=np.float32)
        return rows / np.linalg.norm(rows, axis=1, keepdims=True)
