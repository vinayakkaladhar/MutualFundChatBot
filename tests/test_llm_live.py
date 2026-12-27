"""Calls the real Groq API. Needs GROQ_API_KEY. Run with: uv run pytest -m llm

Covers the sets in tests/eval/llm and every other saved question that rules pass to the
language model.
"""

import json
from pathlib import Path

import pytest
from ingest_helpers import CORPUS, REGISTRY, fake_fetcher

from mf_faq.config import Settings
from mf_faq.embed import BgeEmbedder
from mf_faq.ingest.job import run
from mf_faq.privacy import has_personal_data
from mf_faq.router import load_router
from mf_faq.text import normalise

pytestmark = pytest.mark.llm

ROUTER = load_router(CORPUS, REGISTRY)
PAGES = {source.scheme_id: source.url for source in REGISTRY.sources if source.scheme_id}


@pytest.fixture(scope="module")
def real_index(tmp_path_factory):
    path = tmp_path_factory.mktemp("live") / "index.sqlite"
    run(CORPUS, path, fake_fetcher(), BgeEmbedder(Settings().model_dir, download=True))
    return path


@pytest.fixture
def index(real_index):
    """Replace the shared fixture, which uses a stand-in for the embedding model."""
    return real_index


def reaches_llm(case):
    question = normalise(case["question"])
    return not has_personal_data(question) and ROUTER.route(question).needs_llm


def load(paths):
    return [json.loads(line) for path in paths for line in path.read_text("utf-8").splitlines()]


NEW = load(sorted(Path("tests/eval/llm").glob("*.jsonl")))
SAVED = [case for case in load(sorted(Path("tests/eval").glob("*.jsonl"))) if reaches_llm(case)]


@pytest.mark.parametrize("case", NEW + SAVED, ids=lambda case: case["id"])
def test_question(client, caplog, case):
    caplog.set_level("INFO")
    expected = case["expected"]
    types = expected["type"] if isinstance(expected["type"], list) else [expected["type"]]

    body = client.post("/api/ask", json={"question": case["question"]}).json()

    assert "failed:" not in caplog.text, "Groq could not be reached"
    assert body["type"] in types, (body["text"], caplog.messages[-1])
    if body["type"] == "answer" and "scheme_id" in expected:
        assert body["source_url"] == PAGES[expected["scheme_id"]]
        assert expected.get("contains", "") in body["text"]
