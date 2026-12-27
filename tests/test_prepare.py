import shutil

import pytest
from fastapi.testclient import TestClient
from ingest_helpers import CORPUS, FakeEmbedder

from mf_faq.api import app
from mf_faq.chunks import chunks_path
from mf_faq.ingest.errors import SourceError
from mf_faq.prepare import prepare
from mf_faq.retrieve import load_index
from mf_faq.vectors import vectors_path


@pytest.fixture
def dataset(index, tmp_path):
    """What the workflow commits: the facts and chunks, without embeddings."""
    folder = tmp_path / "dataset"
    folder.mkdir()
    shutil.copy(index, folder)
    shutil.copy(chunks_path(index), folder)
    return folder


def test_app_starts_from_the_dataset_alone(dataset, tmp_path, monkeypatch):
    path = tmp_path / "app" / "index.sqlite"
    for _ in range(2):  # Running it again must be harmless.
        prepare(dataset, CORPUS, path, FakeEmbedder())

    assert load_index(path) == load_index(dataset / "index.sqlite")
    assert len(list(vectors_path(path).iterdir())) == 1
    monkeypatch.setenv("MF_FAQ_INDEX_PATH", str(path))
    with TestClient(app) as client:
        reply = client.post("/api/ask", json={"question": "NAV of HDFC Mid Cap"}).json()
    assert "₹230.813" in reply["text"]


@pytest.mark.parametrize("damage", ["no index", "chunks"])
def test_a_damaged_dataset_changes_nothing(dataset, index, good_index, damage):
    if damage == "no index":
        (dataset / "index.sqlite").unlink()
    else:
        (dataset / "chunks.json").write_text("{}")

    with pytest.raises(SourceError):
        prepare(dataset, CORPUS, index, FakeEmbedder())

    assert index.read_bytes() == good_index
