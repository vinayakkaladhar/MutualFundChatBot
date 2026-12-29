import json

import pytest
from fastapi.testclient import TestClient

from mf_faq.api import app
from mf_faq.chunks import chunks_path, load_chunks
from mf_faq.ingest.errors import SourceError
from mf_faq.ingest.scheme_page import FIELDS
from mf_faq.retrieve import load_index


def test_one_file_holds_every_fact_once(index):
    content = json.loads(chunks_path(index).read_text(encoding="utf-8"))
    chunks = content["chunks"]

    assert len(chunks) == 10 * len(FIELDS)
    assert len({chunk["id"] for chunk in chunks}) == 10 * len(FIELDS)
    assert all(chunk["id"] == f"{chunk['scheme_id']}/{chunk['field']}" for chunk in chunks)
    assert all(chunk["source_url"].startswith("https://groww.in/") for chunk in chunks)
    example = next(chunk for chunk in chunks if chunk["id"] == "hdfc-mid-cap/expense_ratio")
    assert example["value"] == "0.73%"
    assert example["as_of"] == "2026-12-24"


def test_ingestion_writes_the_file(tmp_path):
    from ingest_helpers import CORPUS, FakeEmbedder, fake_fetcher

    from mf_faq.ingest.job import run

    path = tmp_path / "index.sqlite"
    run(CORPUS, path, fake_fetcher(), FakeEmbedder())

    assert len(load_chunks(chunks_path(path), load_index(path))) == 10 * len(FIELDS)
    assert not list(tmp_path.glob("*.building"))


@pytest.mark.parametrize("damage", ["missing", "not json", "changed", "duplicate"])
def test_a_file_that_differs_from_the_index_is_refused(index, monkeypatch, damage):
    path = chunks_path(index)
    content = json.loads(path.read_text(encoding="utf-8"))
    if damage == "missing":
        path.unlink()
    elif damage == "not json":
        path.write_text("{")
    else:
        if damage == "changed":
            content["chunks"][0]["text"] = "The expense ratio is 0%."
        else:
            content["chunks"].append(content["chunks"][0])
        path.write_text(json.dumps(content))
    monkeypatch.setenv("MF_FAQ_INDEX_PATH", str(index))

    with pytest.raises(SourceError, match=r"mf_faq\.ingest"):
        load_chunks(path, load_index(index))
    with pytest.raises(SourceError), TestClient(app):
        pass
