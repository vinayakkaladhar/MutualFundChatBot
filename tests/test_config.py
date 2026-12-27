from pathlib import Path

import pytest
from pydantic import ValidationError

from mf_faq.config import Settings


def test_defaults():
    settings = Settings()

    assert settings.groq_model == "openai/gpt-oss-120b"
    assert settings.groq_effort == "low"
    assert settings.groq_tokens_per_minute == 8000
    assert settings.groq_requests_per_day == 100
    assert settings.index_path == Path("data/index.sqlite")
    assert settings.stale_after_days == 7
    assert settings.rate_limit_per_minute == 30


def test_environment_overrides_default(monkeypatch):
    monkeypatch.setenv("GROQ_MODEL", "another/model")
    monkeypatch.setenv("MF_FAQ_STALE_AFTER_DAYS", "3")

    assert Settings().stale_after_days == 3
    assert Settings().groq_model == "another/model"


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("GROQ_EFFORT", "extreme"),
        ("MF_FAQ_STALE_AFTER_DAYS", "0"),
        ("MF_FAQ_RATE_LIMIT_PER_MINUTE", "many"),
    ],
)
def test_invalid_values_are_rejected(monkeypatch, name, value):
    monkeypatch.setenv(name, value)

    with pytest.raises(ValidationError):
        Settings()


def test_settings_do_not_hold_the_groq_key(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "made-up-secret")

    assert "made-up-secret" not in repr(Settings())
