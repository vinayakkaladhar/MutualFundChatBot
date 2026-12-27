"""Application settings, read from environment variables prefixed with MF_FAQ_ or GROQ_.

The Groq API key is deliberately not a setting. The Groq SDK reads GROQ_API_KEY from the
environment itself, so it cannot leak by printing or logging this object.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="MF_FAQ_", frozen=True)

    # The Groq settings are read from GROQ_ names, next to GROQ_API_KEY.
    groq_model: str = Field("openai/gpt-oss-120b", min_length=1, validation_alias="GROQ_MODEL")
    groq_effort: Literal["low", "medium", "high"] = Field("low", validation_alias="GROQ_EFFORT")
    # The limits of the Groq account, which its free plan sets for this model.
    groq_tokens_per_minute: int = Field(8000, gt=0, validation_alias="GROQ_TOKENS_PER_MINUTE")
    groq_requests_per_day: int = Field(100, gt=0, validation_alias="GROQ_REQUESTS_PER_DAY")
    corpus_dir: Path = Path("corpus")
    index_path: Path = Path("data/index.sqlite")
    model_dir: Path = Path("data/models")
    stale_after_days: int = Field(default=7, gt=0)
    # A GitHub repository whose daily workflow collects the data. If set, the app loads it.
    data_repo: str | None = Field(default=None, pattern=r"^[\w.-]+/[\w.-]+$")
    rate_limit_per_minute: int = Field(default=30, gt=0)


@lru_cache
def get_settings() -> Settings:
    return Settings()
