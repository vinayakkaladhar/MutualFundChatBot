import os
import shutil

import pytest
from fastapi.testclient import TestClient
from ingest_helpers import CORPUS, FakeEmbedder, fake_fetcher

from mf_faq import api
from mf_faq.api import app
from mf_faq.chunks import chunks_path, write_chunks
from mf_faq.config import get_settings
from mf_faq.generate import GenerationError, GroqModel
from mf_faq.ingest.job import run
from mf_faq.vectors import vectors_path


@pytest.fixture(autouse=True)
def clean_settings(monkeypatch):
    """Keep the developer's own MF_FAQ_ variables and cached settings out of tests."""
    for name in list(os.environ):
        if name.upper().startswith(("MF_FAQ_", "GROQ_")) and name != "GROQ_API_KEY":
            monkeypatch.delenv(name)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture(autouse=True)
def no_llm(request, monkeypatch):
    """Act as if Groq is unavailable, so that no ordinary test can call it."""

    def unavailable(*_):
        raise GenerationError("offline")

    if "llm" not in request.keywords:
        monkeypatch.delenv("GROQ_API_KEY", raising=False)
        monkeypatch.setattr(GroqModel, "draft", unavailable)
        monkeypatch.setattr(api, "BgeEmbedder", lambda _: FakeEmbedder())


@pytest.fixture(scope="session")
def built(tmp_path_factory):
    """The path of an index built from the saved pages. Do not change it."""
    path = tmp_path_factory.mktemp("good") / "index.sqlite"
    run(CORPUS, path, fake_fetcher(), FakeEmbedder())
    return path


@pytest.fixture(scope="session")
def good_index(built):
    return built.read_bytes()


@pytest.fixture
def index(tmp_path, built, good_index):
    path = tmp_path / "index.sqlite"
    path.write_bytes(good_index)
    write_chunks(path, chunks_path(path))
    shutil.copytree(vectors_path(built), vectors_path(path))
    return path


@pytest.fixture
def client(index, monkeypatch):
    monkeypatch.setenv("MF_FAQ_INDEX_PATH", str(index))
    monkeypatch.setenv("MF_FAQ_RATE_LIMIT_PER_MINUTE", "1000")
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client
