import json
import re
import shutil
import socket
import sqlite3
from contextlib import closing
from pathlib import Path

import numpy as np
import pytest
import yaml
from fastapi.testclient import TestClient
from ingest_helpers import CORPUS, REGISTRY, FakeEmbedder, fake_fetcher

from mf_faq import api
from mf_faq.api import app
from mf_faq.chunks import chunks_path, write_chunks
from mf_faq.config import Settings
from mf_faq.embed import DIMENSIONS, MODEL_NAME, BgeEmbedder
from mf_faq.ingest.errors import SourceError
from mf_faq.ingest.job import run
from mf_faq.ingest.scheme_page import FIELDS
from mf_faq.retrieve import MIN_SIMILARITY, TOP_CHUNKS, load_index
from mf_faq.router import load_router
from mf_faq.text import normalise, to_words
from mf_faq.vectors import Vectors, load_phrases, own_text, vectors_path

MODEL_DIR = Settings().model_dir
needs_model = pytest.mark.skipif(
    not list(MODEL_DIR.rglob("*.onnx")), reason="run python -m mf_faq.ingest to get the model"
)


def start(index, monkeypatch):
    monkeypatch.setenv("MF_FAQ_INDEX_PATH", str(index))
    with TestClient(app):
        pass


def folders(index):
    return sorted(path.name for path in vectors_path(index).iterdir())


@pytest.mark.parametrize("damage", ["missing", "empty", "other text", "other model"])
def test_app_refuses_chroma_data_that_does_not_match(index, monkeypatch, damage):
    (name,) = folders(index)
    folder = vectors_path(index) / name
    if damage in ("missing", "empty"):
        shutil.rmtree(folder)
    if damage == "empty":
        folder.mkdir()
    if damage == "other text":
        with closing(sqlite3.connect(index)) as db:
            db.execute("UPDATE facts SET display_text = 'x' WHERE field = 'benchmark'")
            db.commit()
        write_chunks(index, chunks_path(index))
    if damage == "other model":
        monkeypatch.setattr(FakeEmbedder, "version", "fake@2")

    with pytest.raises(SourceError, match="ChromaDB"):
        start(index, monkeypatch)
    if damage == "missing":
        assert not folder.exists()


@pytest.mark.parametrize("width", [3, DIMENSIONS])
def test_bad_embeddings_are_never_published(index, good_index, width):
    class Bad(FakeEmbedder):
        def embed(self, texts):
            # Too short, or the right size but all zeros.
            return np.full((len(texts), width), float(width == 3), dtype=np.float32)

    before = folders(index)
    with pytest.raises(SourceError, match="ChromaDB"):
        run(CORPUS, index, fake_fetcher(), Bad())
    assert index.read_bytes() == good_index
    assert folders(index) == before


def test_refresh_is_picked_up_and_old_folders_are_removed(index):
    vectors = Vectors(vectors_path(index), FakeEmbedder.version)
    question = FakeEmbedder().embed(["benchmark"])[0]
    vectors_path(index).joinpath("notes").mkdir()  # Not ours, so it must stay.
    old = load_index(index)
    assert vectors.rank(old, "hdfc-mid-cap", question)

    run(CORPUS, index, fake_fetcher(), FakeEmbedder())

    assert vectors.rank(old, "hdfc-mid-cap", question)
    new = load_index(index)
    assert new.built_at != old.built_at
    assert vectors.rank(new, "hdfc-mid-cap", question)
    run(CORPUS, index, fake_fetcher(), FakeEmbedder())
    assert len(folders(index)) == 3
    assert "notes" in folders(index)
    vectors.close()


def test_missing_model_stops_the_app(index, monkeypatch, tmp_path):
    monkeypatch.setattr(api, "BgeEmbedder", BgeEmbedder)
    monkeypatch.setenv("MF_FAQ_MODEL_DIR", str(tmp_path / "none"))

    with pytest.raises(SourceError, match="no embedding model"):
        start(index, monkeypatch)


# The tests below use the real model.


@pytest.fixture(scope="module")
def bge():
    return BgeEmbedder(MODEL_DIR)


@pytest.fixture(scope="module")
def real_index(bge, tmp_path_factory):
    path = tmp_path_factory.mktemp("bge") / "index.sqlite"
    run(CORPUS, path, fake_fetcher(), bge)
    vectors = Vectors(vectors_path(path), bge.version)
    yield load_index(path), vectors
    vectors.close()


@needs_model
def test_embedding_and_search_use_no_network(monkeypatch, index):
    def refuse(*_):
        raise AssertionError("network used")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    embedder = BgeEmbedder(MODEL_DIR)

    assert embedder.embed(["how risky is it"]).shape == (1, DIMENSIONS)
    assert embedder.version.startswith(f"{MODEL_NAME}@")
    vectors = Vectors(vectors_path(index), FakeEmbedder.version)
    assert vectors.rank(load_index(index), "hdfc-mid-cap", FakeEmbedder().embed(["x"])[0])
    vectors.close()


@needs_model
@pytest.mark.parametrize("scheme", [scheme.id for scheme in REGISTRY.schemes])
def test_chroma_ranks_like_an_exact_comparison_within_one_scheme(bge, real_index, scheme):
    index, vectors = real_index
    phrases = load_phrases(CORPUS)
    rows = [
        (key, text)
        for key, sentence in index.facts.items()
        for text in (own_text(sentence), *phrases[key[1]])
    ]
    owners, texts = zip(*rows, strict=True)
    texts = list(texts)
    # Naming another scheme must not bring in its facts.
    for text in ("exit load of HDFC Small Cap Fund", "how risky", "compared with which index"):
        question = bge.embed([text])[0]
        # Embedded all together, as in ingestion: the batch size slightly changes the result.
        exact = {}
        for (owner, field), score in zip(owners, bge.embed(texts) @ question, strict=True):
            if owner == scheme:
                exact[field] = max(score, exact.get(field, -1))

        ranked = vectors.rank(index, scheme, question)

        assert dict(ranked) == pytest.approx(exact, abs=1e-5)
        in_order = sorted(exact.values(), reverse=True)
        assert [score for _, score in ranked] == pytest.approx(in_order, abs=1e-5)


def saved_questions():
    for path in ("retrieval/retrieval_tuning", "llm/paraphrases", "retrieval/retrieval_heldout"):
        for line in Path(f"tests/eval/{path}.jsonl").read_text("utf-8").splitlines():
            row = json.loads(line)
            expected = row["expected"]
            fields = expected["fields"] if "fields" in expected else [row["fact"]]
            if fields:
                yield path, row["question"], expected["scheme_id"], fields


@needs_model
def test_ranking_on_saved_questions(bge, real_index):
    router = load_router(CORPUS, REGISTRY)
    index, vectors = real_index
    firsts = []
    for _, question, scheme_id, fields in saved_questions():
        topic = router.without_names(to_words(normalise(question)))
        ranked = vectors.rank(index, scheme_id, bge.embed([topic])[0])
        assert len(ranked) == len(FIELDS)
        assert ranked[0][1] >= MIN_SIMILARITY, question
        order = [field for field, _ in ranked]
        assert set(fields) & set(order[:TOP_CHUNKS]), question
        firsts.append(order[0] in fields)

    assert len(firsts) == 94
    assert sum(firsts) / len(firsts) >= 0.8


@needs_model
def test_requests_for_advice_are_not_dropped_as_unrelated(bge, real_index):
    """The language model has to see them to refuse them."""
    router = load_router(CORPUS, REGISTRY)
    index, vectors = real_index
    for line in Path("tests/eval/llm/indirect_advice.jsonl").read_text("utf-8").splitlines():
        question = normalise(json.loads(line)["question"])
        scheme_id = router.route(question).scheme_id
        topic = router.without_names(to_words(question))
        ranked = vectors.rank(index, scheme_id, bge.embed([topic])[0])
        assert ranked[0][1] >= MIN_SIMILARITY, question


@pytest.mark.parametrize(
    "change",
    [
        lambda phrases: phrases.pop("lock_in"),
        lambda phrases: phrases.update(isin=["code of the scheme"]),
        lambda phrases: phrases.update(lock_in=[]),
        lambda phrases: phrases["lock_in"].append(" "),
        lambda phrases: phrases["lock_in"].append(phrases["benchmark"][0]),
    ],
)
def test_bad_search_phrases_are_refused(tmp_path, change):
    phrases = load_phrases(CORPUS)
    change(phrases)
    (tmp_path / "search_phrases.yaml").write_text(yaml.safe_dump(phrases))

    with pytest.raises(SourceError, match="search_phrases"):
        load_phrases(tmp_path)


def test_search_phrases_hold_no_values_or_scheme_names():
    router = load_router(CORPUS, REGISTRY)
    for phrases in load_phrases(CORPUS).values():
        for phrase in phrases:
            assert not re.search(r"[\d%₹]", phrase), phrase
            assert router.names_in(to_words(phrase)) == (set(), set()), phrase


def test_scheme_names_are_left_out_of_embedded_sentences(index):
    for (scheme_id, _), sentence in load_index(index).facts.items():
        assert REGISTRY.scheme(scheme_id).name + " (" not in own_text(sentence)
        assert "the scheme" in own_text(sentence)
