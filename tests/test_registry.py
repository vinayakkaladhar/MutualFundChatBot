import copy

import pytest
import yaml
from ingest_helpers import CORPUS, REGISTRY

from mf_faq.ingest.errors import SourceError
from mf_faq.ingest.registry import load_registry

RAW = yaml.safe_load((CORPUS / "sources.yaml").read_text(encoding="utf-8"))
SEBI = next(i for i, s in enumerate(RAW["sources"]) if s["id"] == "sebi-understanding-mf")


def test_the_only_groww_pages_are_the_approved_ones():
    groww = {s.url.rsplit("/", 1)[1] for s in REGISTRY.sources if "groww" in s.url}

    assert groww == {
        "hdfc-mid-cap-fund-direct-growth",
        "hdfc-small-cap-fund-direct-growth",
        "hdfc-large-cap-fund-direct-growth",
        "hdfc-silver-etf-fof-direct-growth",
        "hdfc-multi-cap-fund-direct-growth",
        "hdfc-equity-fund-direct-growth",
        "hdfc-large-mid-cap-fund-direct-growth",
        "hdfc-focused-fund-direct-growth",
        "hdfc-value-fund-direct-plan-growth",
        "hdfc-balanced-advantage-fund-direct-growth",
    }


@pytest.mark.parametrize(
    ("index", "changes"),
    [
        pytest.param(0, {"url": None}, id="missing url"),
        pytest.param(0, {"url": ""}, id="empty url"),
        pytest.param(0, {"approval": None}, id="missing approval"),
        pytest.param(0, {"approval": "official"}, id="groww marked official"),
        pytest.param(0, {"url": "http://groww.in/mutual-funds/x"}, id="not https"),
        pytest.param(0, {"scheme_id": None}, id="no scheme"),
        pytest.param(0, {"scheme_id": "hdfc-small-cap"}, id="scheme used twice"),
        pytest.param(SEBI, {"kind": "scheme_page"}, id="data from an official site"),
        pytest.param(SEBI, {"url": "https://example.com/mf"}, id="unapproved domain"),
        pytest.param(SEBI, {"url": "https://sebi.gov.in.example.com/"}, id="lookalike domain"),
        pytest.param(SEBI, {"url": "https://notsebi.gov.in/"}, id="similar domain"),
        pytest.param(SEBI, {"approval": "explicit_exception"}, id="exception for other page"),
        pytest.param(SEBI, {"id": "hdfc-factsheet"}, id="duplicate id"),
    ],
)
def test_bad_sources_are_rejected(tmp_path, index, changes):
    raw = copy.deepcopy(RAW)
    raw["sources"][index].update(changes)
    path = tmp_path / "sources.yaml"
    path.write_text(yaml.safe_dump(raw), encoding="utf-8")

    with pytest.raises(SourceError):
        load_registry(path)


def test_missing_file_is_reported(tmp_path):
    with pytest.raises(SourceError):
        load_registry(tmp_path / "none.yaml")
