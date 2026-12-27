import httpx
import pytest

from mf_faq.ingest import fetch
from mf_faq.ingest.errors import SourceError
from mf_faq.ingest.fetch import Fetcher

URL = "https://example.com/page"


def make(responses, robots=None):
    """Build a fetcher that returns each response in turn and records calls and waits."""
    calls, waits, queue = [], [], list(responses)

    def respond(request):
        if request.url.path == "/robots.txt":
            return robots or httpx.Response(404)
        calls.append(str(request.url))
        result = queue.pop(0)
        if isinstance(result, Exception):
            raise result
        return result

    client = httpx.Client(transport=httpx.MockTransport(respond))
    return Fetcher(client, sleep=waits.append), calls, waits


def ok():
    return httpx.Response(200, html="<p>hello</p>")


def test_waits_before_every_request_after_the_first():
    fetcher, calls, waits = make([ok(), ok()])

    fetcher.get_page(URL)
    fetcher.get_page(URL)

    assert len(calls) == 2
    assert waits == [2.0, 2.0]  # robots.txt was the first request


@pytest.mark.parametrize("problem", [httpx.Response(429), httpx.ReadTimeout("slow")])
def test_temporary_problems_are_retried_with_a_longer_wait(problem):
    fetcher, calls, waits = make([problem, ok()])

    assert b"hello" in fetcher.get_page(URL)
    assert len(calls) == 2
    assert waits == [2.0, 4.0]


def test_retries_are_limited():
    fetcher, calls, _ = make([httpx.Response(503)] * 9)

    with pytest.raises(SourceError, match="after 3 attempts"):
        fetcher.get_page(URL)
    assert len(calls) == 3


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(403),
        httpx.Response(404),
        httpx.Response(301, headers={"location": "https://example.com/other"}),
        httpx.Response(200, json={}),
    ],
)
def test_permanent_problems_are_not_retried(response):
    fetcher, calls, _ = make([response])

    with pytest.raises(SourceError):
        fetcher.get_page(URL)
    assert len(calls) == 1


def test_robots_rules_are_respected():
    fetcher, calls, _ = make(
        [ok()], robots=httpx.Response(200, text="User-agent: *\nDisallow: /page")
    )

    with pytest.raises(SourceError, match="robots"):
        fetcher.get_page(URL)
    assert calls == []


def test_oversized_page_is_rejected(monkeypatch):
    monkeypatch.setattr(fetch, "MAX_BYTES", 5)
    fetcher, _, _ = make([ok()])

    with pytest.raises(SourceError, match="larger"):
        fetcher.get_page(URL)
