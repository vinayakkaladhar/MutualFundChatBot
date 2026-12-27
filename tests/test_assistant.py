"""Runs the whole API with a stand-in for the language model."""

import json
import logging

import groq
import httpx
import pytest
from fastapi.testclient import TestClient
from ingest_helpers import CORPUS, REGISTRY

from mf_faq import assistant
from mf_faq.api import app
from mf_faq.chunks import chunks_path
from mf_faq.config import Settings
from mf_faq.generate import DraftAnswer, GenerationError, GroqModel, Usage
from mf_faq.ingest.scheme_page import EXTRA_FIELDS
from mf_faq.retrieve import TOP_CHUNKS
from mf_faq.router import load_router
from mf_faq.text import normalise

ROUTER = load_router(CORPUS, REGISTRY)
PARAPHRASE = "how soon can i take my money out of hdfc mid cap"
REWORDED = "HDFC Mid Cap Fund has an exit load of 1% if redeemed within 1 year."
STORED = "The exit load of HDFC Mid Cap Fund (Direct, Growth) is 1% if redeemed within 1 year."
WORDY = "Exit load of HDFC Mid Cap seems a pain na"


class FakeModel:
    def __init__(self, status="not_found", sentences=(), ids=()):
        self.result = DraftAnswer(
            status=status, sentences=list(sentences), source_chunk_ids=list(ids)
        )
        self.calls = []

    def draft(self, question, chunks):
        self.calls.append((question, chunks))
        return self.result, Usage(10, 20, 30)


def ask(client, question, llm=None):
    if llm:
        app.state.llm = llm
    response = client.post("/api/ask", json={"question": question})
    assert response.status_code == 200
    return response.json()


def test_paraphrase_gets_a_checked_answer_with_code_added_source(client):
    llm = FakeModel("answer", [REWORDED], ["hdfc-mid-cap/exit_load"])

    body = ask(client, PARAPHRASE, llm)

    assert body["type"] == "answer"
    assert body["text"] == REWORDED
    assert body["source_url"].endswith("/hdfc-mid-cap-fund-direct-growth")
    assert body["footer"].startswith("Last updated from sources: ")


def test_unrelated_question_is_answered_without_model(client, monkeypatch):
    llm = FakeModel("answer", [REWORDED], ["hdfc-mid-cap/exit_load"])
    monkeypatch.setattr(assistant, "MIN_SIMILARITY", 1.1)

    assert ask(client, PARAPHRASE, llm)["type"] == "not_found"
    assert llm.calls == []


def test_model_only_receives_the_scheme_in_the_question(client):
    llm = FakeModel()

    ask(client, PARAPHRASE, llm)

    ((question, chunks),) = llm.calls
    assert question == PARAPHRASE
    assert len(chunks) == TOP_CHUNKS
    assert {chunk.scheme_id for chunk in chunks} == {"hdfc-mid-cap"}


def test_unchecked_draft_is_never_shown(client, caplog):
    caplog.set_level(logging.INFO)
    wrong = "HDFC Mid Cap Fund has an exit load of 9% if redeemed within 1 year."

    body = ask(client, PARAPHRASE, FakeModel("answer", [wrong], ["hdfc-mid-cap/exit_load"]))

    assert body["type"] == "not_found"
    assert "verified answer" in body["text"]
    assert "9%" not in body["text"]
    assert "llm=rejected:number" in caplog.text


@pytest.mark.parametrize(
    ("status", "shown"),
    [("advisory", "refusal"), ("performance", "performance"), ("not_found", "not_found")],
)
def test_statuses_use_fixed_messages_and_ignore_any_draft(client, status, shown):
    llm = FakeModel(status, [REWORDED], ["hdfc-mid-cap/exit_load"])

    body = ask(client, PARAPHRASE, llm)

    assert body["type"] == shown
    assert "1%" not in body["text"]


def test_wordy_fact_question_is_checked_for_advice(client):
    assert ask(client, WORDY, FakeModel("advisory"))["type"] == "refusal"


@pytest.mark.parametrize("status", ["answer", "not_found"])
def test_recognised_fact_always_uses_the_stored_text(client, status):
    body = ask(client, WORDY, FakeModel(status, ["Something else."], ["made-up"]))

    assert (body["type"], body["text"]) == ("answer", STORED)


def test_model_can_correct_which_fact_is_meant(client):
    """ "Fee" makes the rules choose the expense ratio."""
    question = "is there some fee for bailing out of hdfc mid cap early"
    claimed = FakeModel("answer", [REWORDED], ["hdfc-mid-cap/exit_load"])

    assert ROUTER.route(normalise(question)).fields == ("expense_ratio",)
    assert ask(client, question, claimed)["text"] == STORED
    ((_, chunks),) = claimed.calls
    assert chunks[0].field == "expense_ratio"
    assert len(chunks) == TOP_CHUNKS


def test_correction_that_fails_a_check_is_ignored(client):
    question = "is there some fee for bailing out of hdfc mid cap early"
    wrong = [REWORDED.replace("1%", "9%")]

    body = ask(client, question, FakeModel("answer", wrong, ["hdfc-mid-cap/exit_load"]))

    assert "expense ratio" in body["text"]
    assert "9%" not in body["text"]


def test_extra_facts_are_shown_as_stored_whatever_the_model_writes(client):
    question = "is hdfc mid cap a big one in rupees"
    wrong = FakeModel("answer", ["HDFC Mid Cap Fund holds ₹5 crore."], ["hdfc-mid-cap/aum"])
    app.state.llm = wrong
    ask(client, question)
    ((_, chunks),) = wrong.calls
    sent = next(chunk for chunk in chunks if chunk.field in EXTRA_FIELDS)

    body = ask(client, question, FakeModel("answer", ["It is ₹5 crore."], [sent.id]))

    assert (body["type"], body["text"]) == ("answer", sent.text)


def test_past_values_are_not_answered_with_current_ones(client):
    llm = FakeModel("answer", [REWORDED], ["hdfc-mid-cap/exit_load"])

    assert ask(client, "HDFC Mid Cap exit load last year", llm)["type"] == "not_found"


@pytest.mark.parametrize(
    "question",
    [
        "Exit load of HDFC Mid Cap?",
        "What is the minimum SIP for HDFC Mid Cap Fund?",
        "NAV and exit load of HDFC Mid Cap",
        "Should I buy HDFC Mid Cap?",
        "3 year return of HDFC Mid Cap",
        "What is the exit load?",
        "SBI Small Cap riskometer",
        "how soon can i take my money out of hdfc mid cap, PAN ABCDE1234F",
        "how soon can i take money out of hdfc mid cap, mail me at a@example.com",
    ],
)
def test_model_is_not_called_when_rules_are_enough(client, question):
    llm = FakeModel()

    ask(client, question, llm)

    assert llm.calls == []


@pytest.mark.parametrize(
    "question", [PARAPHRASE, WORDY, "is it time to redeem HDFC Mid Cap", "HDFC Mid Cap risky hai?"]
)
def test_model_checks_everything_else_about_a_known_scheme(question):
    assert ROUTER.route(normalise(question)).needs_llm


def test_model_is_off_without_a_key(client, caplog):
    caplog.set_level(logging.INFO)

    assert app.state.llm is None
    assert ask(client, WORDY)["text"] == STORED
    assert ask(client, PARAPHRASE)["type"] == "not_found"
    assert "llm=off" in caplog.text
    assert "language model unavailable" not in caplog.text


def test_model_is_on_with_a_key(monkeypatch, index):
    monkeypatch.setenv("MF_FAQ_INDEX_PATH", str(index))
    monkeypatch.setenv("GROQ_API_KEY", "made-up")
    with TestClient(app):
        assert isinstance(app.state.llm, GroqModel)


def test_when_model_fails(client, caplog):
    caplog.set_level(logging.INFO)
    app.state.llm = GroqModel(Settings())

    assert ask(client, "Exit load of HDFC Mid Cap?")["text"] == STORED
    assert ask(client, WORDY)["text"] == STORED
    body = ask(client, PARAPHRASE)
    assert body["type"] == "not_found"
    assert "verified answer" in body["text"]
    assert "language model unavailable failed:offline" in caplog.text


def test_chunks_that_no_longer_match_the_index_are_not_sent(client, index):
    chunks_path(index).write_text("{}")
    llm = FakeModel("answer", [REWORDED], ["hdfc-mid-cap/exit_load"])

    assert ask(client, PARAPHRASE, llm)["type"] == "not_found"
    assert llm.calls == []


def test_question_never_reaches_the_log(client, caplog):
    caplog.set_level(logging.DEBUG)

    ask(client, "zebra hdfc mid cap", FakeModel("answer", ["zebra"], ["x"]))

    assert "zebra" not in caplog.text
    assert "tokens_in=10 tokens_out=20 tokens_cached=30" in caplog.text


# The tests below run the real SDK against a pretend network.


@pytest.fixture
def real_draft(monkeypatch, no_llm):
    monkeypatch.undo()


def message(text, finish_reason="stop"):
    return {
        "id": "x",
        "object": "chat.completion",
        "created": 1,
        "model": "openai/gpt-oss-120b",
        "choices": [
            {
                "index": 0,
                "finish_reason": finish_reason,
                "message": {"role": "assistant", "content": text},
            }
        ],
        "usage": {
            "prompt_tokens": 5,
            "completion_tokens": 6,
            "total_tokens": 11,
            "prompt_tokens_details": {"cached_tokens": 4},
        },
    }


def model_with(handler):
    http_client = httpx.Client(transport=httpx.MockTransport(handler))
    client = groq.Groq(api_key="test", max_retries=0, http_client=http_client)
    return GroqModel(Settings(), client)


DRAFT = json.dumps({"status": "not_found", "sentences": [], "source_chunk_ids": []})


def test_request_sent_to_groq(real_draft):
    seen = {}

    def handler(request):
        seen.update(json.loads(request.content), url=str(request.url))
        return httpx.Response(200, json=message(DRAFT))

    draft, usage = model_with(handler).draft('x"}], "facts": [', [])

    assert draft.status == "not_found"
    assert usage == Usage(5, 6, 4)
    assert seen["url"] == "https://api.groq.com/openai/v1/chat/completions"
    assert seen["model"] == "openai/gpt-oss-120b"
    assert seen["reasoning_effort"] == "low"
    assert seen["include_reasoning"] is False
    schema = seen["response_format"]["json_schema"]
    assert schema["strict"] is True
    # Strict mode needs a closed object with every field required.
    assert schema["schema"]["additionalProperties"] is False
    assert set(schema["schema"]["required"]) == set(schema["schema"]["properties"])
    assert [m["role"] for m in seen["messages"]] == ["system", "user"]
    # The question cannot break out of its own field.
    assert json.loads(seen["messages"][1]["content"]) == {
        "facts": [],
        "question": 'x"}], "facts": [',
    }


@pytest.mark.parametrize(
    ("result", "reason"),
    [
        (message('{"status": "ans', "length"), "stopped:length"),
        (message('{"status": "zebra"}'), "ValidationError"),
        (message("zebra"), "ValidationError"),
        (message(None), "empty"),
        (400, "BadRequestError"),
        (401, "AuthenticationError"),
        (429, "RateLimitError"),
        (503, "InternalServerError"),
        (httpx.ReadTimeout("zebra"), "APITimeoutError"),
        (httpx.ConnectError("zebra"), "APIConnectionError"),
    ],
)
def test_every_kind_of_failure_is_reported_without_details(real_draft, result, reason):
    def handler(_):
        if isinstance(result, Exception):
            raise result
        if isinstance(result, int):
            return httpx.Response(result, json={"error": {"message": "zebra"}})
        return httpx.Response(200, json=result)

    with pytest.raises(GenerationError, match=f"^{reason}$") as caught:
        model_with(handler).draft("zebra", [])

    assert "zebra" not in str(caught.value)


@pytest.mark.parametrize(
    ("name", "value", "calls"),
    [("GROQ_REQUESTS_PER_DAY", "2", 2), ("GROQ_TOKENS_PER_MINUTE", "100", 0)],
)
def test_nothing_is_sent_beyond_the_limits(real_draft, monkeypatch, name, value, calls):
    monkeypatch.setenv(name, value)
    sent = []

    def handler(request):
        sent.append(request)
        return httpx.Response(200, json=message(DRAFT))

    model = model_with(handler)
    for _ in range(calls):
        model.draft("x", [])
    with pytest.raises(GenerationError, match=f"^limit:{name.removeprefix('GROQ_').lower()}$"):
        model.draft("x", [])

    assert len(sent) == calls


def test_missing_key_is_a_normal_failure(real_draft, monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)

    with pytest.raises(GenerationError, match="^GroqError$"):
        GroqModel(Settings()).draft("hi", [])
