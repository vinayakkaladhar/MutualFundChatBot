"""Saved pages served through a fake network, so no test touches the internet."""

import json
import re
import zlib
from collections.abc import Callable
from pathlib import Path

import httpx
import numpy as np

from mf_faq.embed import DIMENSIONS
from mf_faq.ingest.fetch import Fetcher
from mf_faq.ingest.registry import load_registry

CORPUS = Path("corpus")
PAGES = Path("tests/fixtures/pages")
REGISTRY = load_registry(CORPUS / "sources.yaml")

NEXT_DATA = re.compile(rb'(<script id="__NEXT_DATA__"[^>]*>)(.*?)(</script>)', re.DOTALL)


def page(source_id: str) -> bytes:
    return (PAGES / f"{source_id}.html").read_bytes()


def edit_data(html: bytes, change: Callable[[dict], object]) -> bytes:
    """Apply a change to the data embedded in a saved scheme page."""

    def replace(match: re.Match[bytes]) -> bytes:
        data = json.loads(match[2])
        change(data["props"]["pageProps"]["mfServerSideData"])
        return match[1] + json.dumps(data).encode() + match[3]

    edited, count = NEXT_DATA.subn(replace, html, count=1)
    assert count == 1
    return edited


def fake_fetcher(overrides: dict[str, bytes | int] | None = None) -> Fetcher:
    """Serve saved pages. Overrides map a source id to other content or an HTTP status."""
    overrides = overrides or {}
    sources = {s.url: s.id for s in REGISTRY.sources if s.kind == "scheme_page"}

    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        source_id = sources[str(request.url)]
        content = overrides.get(source_id)
        if isinstance(content, int):
            return httpx.Response(content)
        return httpx.Response(200, html=(content or page(source_id)).decode())

    client = httpx.Client(transport=httpx.MockTransport(respond))
    return Fetcher(client, sleep=lambda _: None)


class FakeEmbedder:
    """A quick stand-in for the BGE model. Texts that share words get similar embeddings."""

    version = "fake@1"

    def embed(self, texts):
        rows = np.zeros((len(texts), DIMENSIONS), dtype=np.float32)
        rows[:, 0] = 5  # Keeps every text above the similarity limit.
        for row, text in zip(rows, texts, strict=True):
            for word in text.lower().split():
                row[1 + zlib.crc32(word.encode()) % (DIMENSIONS - 1)] += 1
        return rows / np.linalg.norm(rows, axis=1, keepdims=True)
