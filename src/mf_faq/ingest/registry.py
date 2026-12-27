"""Loads corpus/sources.yaml and rejects anything that is not an approved source."""

from datetime import date
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from mf_faq.ingest.errors import SourceError

# AMFI is left out on purpose: its terms only authorise links to its home page.
OFFICIAL_DOMAINS = ("hdfcfund.com", "sebi.gov.in")
EXCEPTION_HOST = "groww.in"


class Scheme(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    isin: str = Field(pattern=r"^INF[A-Z0-9]{9}$")


class Source(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(min_length=1)
    kind: Literal["scheme_page", "education_link", "performance_link"]
    title: str = Field(min_length=1)
    url: str
    approval: Literal["official", "explicit_exception"]
    scheme_id: str | None = None
    checked_on: date | None = None

    @model_validator(mode="after")
    def check(self) -> "Source":
        parts = urlsplit(self.url)
        host = parts.hostname or ""
        if parts.scheme != "https" or not host:
            raise ValueError("url must be a full https address")
        if self.approval == "official":
            if not any(host == d or host.endswith(f".{d}") for d in OFFICIAL_DOMAINS):
                raise ValueError(f"{host} is not an approved official domain")
        elif host != EXCEPTION_HOST or self.kind != "scheme_page":
            raise ValueError("only Groww scheme pages are approved exceptions")

        if (self.kind == "scheme_page") != (self.scheme_id is not None):
            raise ValueError("scheme_id is required for scheme pages and only for them")
        return self


class Registry(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schemes: list[Scheme] = Field(min_length=1)
    sources: list[Source] = Field(min_length=1)

    @model_validator(mode="after")
    def check(self) -> "Registry":
        for label, values in (
            ("scheme id", [s.id for s in self.schemes]),
            ("ISIN", [s.isin for s in self.schemes]),
            ("source id", [s.id for s in self.sources]),
            ("url", [s.url for s in self.sources]),
        ):
            if len(values) != len(set(values)):
                raise ValueError(f"duplicate {label}")
        pages = sorted(s.scheme_id for s in self.sources if s.scheme_id)
        if pages != sorted(s.id for s in self.schemes):
            raise ValueError("every scheme needs exactly one scheme page")
        return self

    def scheme(self, scheme_id: str) -> Scheme:
        return next(s for s in self.schemes if s.id == scheme_id)


def load_registry(path: Path) -> Registry:
    try:
        return Registry.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    except (OSError, yaml.YAMLError, ValidationError) as error:
        raise SourceError(f"{path}: {error}") from error


def check_sources(sources, registry: Registry) -> None:
    """Raise SourceError if data collected elsewhere has a source that is not in the registry."""
    approved = {(source.id, source.url) for source in registry.sources}
    if not {(source.id, source.url) for source in sources} <= approved:
        raise SourceError("the data has a source that is not approved")
