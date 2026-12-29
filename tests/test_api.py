import logging
import socket
import sqlite3
from contextlib import closing
from datetime import date

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from mf_faq import api, respond
from mf_faq.api import app
from mf_faq.ingest.errors import SourceError
from mf_faq.retrieve import IndexSource


def ask(client, question):
    return client.post("/api/ask", json={"question": question})


def edit(index, sql, *values):
    with closing(sqlite3.connect(index)) as db:
        db.execute(sql, values)
        db.commit()


def test_health_reports_index_and_unchecked_links(client):
    body = client.get("/api/health").json()

    assert body["status"] == "ok"
    assert body["index_built_at"]
    assert body["stale_sources"] == []
    assert body["unchecked_links"] == ["hdfc-factsheet"]


def test_health_reports_stale_sources_and_answers_keep_the_real_date(client, index):
    edit(
        index,
        "UPDATE sources SET fetched_at = '2026-01-02T20:00:00+00:00' WHERE scheme_id = ?",
        "hdfc-mid-cap",
    )

    health = client.get("/api/health").json()
    body = ask(client, "Exit load of HDFC Mid Cap").json()

    assert health["status"] == "stale"
    assert health["stale_sources"] == ["groww-hdfc-mid-cap"]
    assert body["last_updated"] == "2026-01-03"  # already the next day in India
    assert body["footer"] == "Last updated from sources: 3 January 2026"


def test_link_dates_have_no_time_zone_shift():
    source = IndexSource("x", "education_link", None, "https://example.com", "2026-12-27")

    assert source.updated_on == date(2026, 12, 27)


@pytest.mark.parametrize(
    ("name", "value", "error"),
    [
        ("MF_FAQ_STALE_AFTER_DAYS", "-1", ValidationError),
        ("MF_FAQ_INDEX_PATH", "/nonexistent/index.sqlite", SourceError),
        ("MF_FAQ_CORPUS_DIR", "/nonexistent", SourceError),
    ],
)
def test_app_does_not_start_when_misconfigured(index, monkeypatch, name, value, error):
    monkeypatch.setenv("MF_FAQ_INDEX_PATH", str(index))
    monkeypatch.setenv(name, value)

    with pytest.raises(error), TestClient(app):
        pass


def test_app_does_not_start_with_an_incomplete_index(index, monkeypatch):
    edit(index, "DELETE FROM facts WHERE field = 'benchmark' AND scheme_id = 'hdfc-mid-cap'")
    monkeypatch.setenv("MF_FAQ_INDEX_PATH", str(index))

    with pytest.raises(SourceError, match="incomplete"), TestClient(app):
        pass


def test_index_lost_while_running(client, index):
    index.unlink()

    response = ask(client, "Exit load of HDFC Mid Cap")

    assert response.status_code == 500
    assert response.json()["type"] == "error"
    assert client.get("/api/health").status_code == 503
    assert not index.exists()


def test_refreshed_index_is_used_without_a_restart(client, index):
    edit(index, "UPDATE facts SET display_text = 'New value.' WHERE field = 'exit_load'")

    assert ask(client, "Exit load of HDFC Mid Cap").json()["text"] == "New value."


def test_length_limit(client):
    question = "Exit load of HDFC Mid Cap?"

    assert ask(client, question.ljust(500)).json()["type"] == "answer"
    response = ask(client, question.ljust(501))
    assert response.status_code == 422
    assert "500 characters" in response.json()["text"]


@pytest.mark.parametrize(
    "request_body",
    [
        {"json": {}},
        {"json": {"question": None}},
        {"json": {"question": {"pan": "ABCDE1234F"}}},
        {"json": ["ABCDE1234F"]},
        {"content": b'{"question": "ABCDE1234F'},
        {"content": b'{"question": "\\ud800 ABCDE1234F"}'},
        {"content": b"\xff\xfe"},
    ],
)
def test_bad_requests_do_not_repeat_the_input(client, request_body):
    response = client.post("/api/ask", **request_body)

    assert 400 <= response.status_code < 500
    assert "ABCDE1234F" not in response.text


def test_rate_limit(index, monkeypatch):
    monkeypatch.setenv("MF_FAQ_INDEX_PATH", str(index))
    monkeypatch.setenv("MF_FAQ_RATE_LIMIT_PER_MINUTE", "2")
    with TestClient(app) as client:
        codes = [ask(client, "hi").status_code for _ in range(3)]
        last = ask(client, "hi")

    assert codes == [200, 200, 429]
    assert last.headers["retry-after"] == "60"
    assert last.json()["type"] == "error"


def test_logs_never_contain_the_question(client, caplog, monkeypatch):
    caplog.set_level(logging.DEBUG)
    ask(client, "My PAN is ABCDE1234F")
    ask(client, "zebra exit load of HDFC Mid Cap")

    def fail(*_):
        raise ValueError("zebra ABCDE1234F")

    monkeypatch.setattr(api, "load_index", fail)
    response = ask(client, "zebra exit load of HDFC Mid Cap")

    assert response.status_code == 500
    assert "route=privacy" in caplog.text
    assert "route=fact scheme=hdfc-mid-cap" in caplog.text
    assert "error=ValueError" in caplog.text
    for secret in ("ABCDE1234F", "abcde1234f", "zebra"):
        assert secret not in caplog.text
        assert secret not in response.text


def test_answering_makes_no_network_calls(client, monkeypatch):
    def refuse(*_):
        raise AssertionError("network used")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)

    assert ask(client, "Exit load of HDFC Mid Cap").json()["type"] == "answer"


def test_performance_links_only_to_the_factsheet_once_it_is_checked(client, index):
    url = "https://www.hdfcfund.com/mutual-funds/factsheets"
    question = "What was the 3-year return of HDFC Mid Cap?"

    before = ask(client, question).json()
    edit(
        index,
        "INSERT INTO sources VALUES ('hdfc-factsheet', 'performance_link', NULL, ?, 'F', ?, NULL)",
        url,
        "2026-12-28",
    )
    after = ask(client, question).json()

    assert before["source_url"] is None
    assert before["text"] == respond.PERFORMANCE_NO_LINK
    assert after["source_url"] == url
    assert after["footer"] == "Last updated from sources: 28 December 2026"
    assert client.get("/api/health").json()["unchecked_links"] == []


def test_long_and_partial_answers_stay_within_three_sentences(client):
    overview = ask(client, "Tell me about HDFC Mid Cap").json()["text"]
    partial = ask(client, "ISIN and exit load of HDFC Mid Cap").json()["text"]

    assert overview.endswith("The source page has more details.")
    assert overview.count(". ") == 2
    assert partial.endswith("The other detail you asked for is not in my sources.")


def test_schemes_have_the_stored_values(client):
    schemes = client.get("/api/schemes").json()

    assert len(schemes) == 10
    assert schemes[0] == {
        "id": "hdfc-mid-cap",
        "name": "HDFC Mid Cap Fund",
        "source_url": "https://groww.in/mutual-funds/hdfc-mid-cap-fund-direct-growth",
        "nav": "₹230.813",
        "nav_as_of": "2026-12-24",
    }
