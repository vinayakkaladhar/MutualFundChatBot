import fcntl
import shutil
import sqlite3
from contextlib import closing

import pytest
import yaml
from ingest_helpers import CORPUS, FakeEmbedder, edit_data, fake_fetcher, page

from mf_faq.ingest import job
from mf_faq.ingest.errors import SourceError
from mf_faq.ingest.job import run
from mf_faq.ingest.scheme_page import FIELDS

MID_CAP = "groww-hdfc-mid-cap"


def query(path, sql):
    with closing(sqlite3.connect(path)) as db:
        return db.execute(sql).fetchall()


def test_index_holds_every_fact_with_its_own_source(index):
    rows = query(index, "SELECT scheme_id, field, source_id FROM facts")

    assert len(rows) == 5 * len(FIELDS)
    assert all(source_id == f"groww-{scheme_id}" for scheme_id, _, source_id in rows)


def test_three_funds_with_misleading_risk_are_very_high(index):
    rows = query(index, "SELECT value FROM facts WHERE field = 'riskometer'")

    assert rows == [("Very High",)] * 5


def test_no_performance_data_from_scheme_pages(index):
    text = " ".join(t for (t,) in query(index, "SELECT display_text FROM facts")).lower()

    for word in ("annualised", "rating", "rank", "3y", "average", "peer"):
        assert word not in text


def test_data_comes_only_from_the_scheme_pages(index):
    rows = query(index, "SELECT id, content_hash FROM sources WHERE id NOT LIKE 'groww-%'")

    assert rows == [("sebi-understanding-mf", None)]  # a link, with nothing fetched


def test_unchecked_links_are_left_out_and_reported(tmp_path):
    path = tmp_path / "index.sqlite"
    warnings = run(CORPUS, path, fake_fetcher(), FakeEmbedder())

    assert [w.split(":")[0] for w in warnings] == ["hdfc-factsheet"]


@pytest.mark.parametrize(
    "overrides",
    [
        pytest.param({MID_CAP: b"<p>Please log in</p>"}, id="block page with HTTP 200"),
        pytest.param({MID_CAP: 503}, id="source down"),
        pytest.param({MID_CAP: 404}, id="page missing"),
        pytest.param({MID_CAP: page("groww-hdfc-small-cap")}, id="another scheme's page"),
        pytest.param(
            {MID_CAP: page(MID_CAP).replace(b"Very High Risk", b"High Risk")},
            id="visible risk differs",
        ),
    ],
)
def test_any_failure_keeps_the_previous_index(index, good_index, overrides):
    with pytest.raises(SourceError):
        run(CORPUS, index, fake_fetcher(overrides), FakeEmbedder())

    assert index.read_bytes() == good_index
    assert not list(index.parent.glob("*.building"))


def test_failure_while_writing_keeps_the_previous_index(index, good_index, monkeypatch):
    def fail(path, *_):
        path.write_bytes(b"half written")
        raise OSError("disk full")

    monkeypatch.setattr(job, "write_index", fail)

    with pytest.raises(OSError, match="disk full"):
        run(CORPUS, index, fake_fetcher(), FakeEmbedder())
    assert index.read_bytes() == good_index
    assert not list(index.parent.glob("*.building"))


def test_all_problems_are_reported_together(index):
    with pytest.raises(SourceError) as error:
        run(
            CORPUS, index, fake_fetcher({MID_CAP: 404, "groww-hdfc-multi-cap": 404}), FakeEmbedder()
        )

    assert MID_CAP in str(error.value)
    assert "groww-hdfc-multi-cap" in str(error.value)


def test_same_pages_give_the_same_facts(index, tmp_path):
    other = tmp_path / "other.sqlite"
    run(CORPUS, other, fake_fetcher(), FakeEmbedder())

    assert query(index, "SELECT * FROM facts") == query(other, "SELECT * FROM facts")


@pytest.mark.parametrize(
    ("change", "flagged"),
    [
        ({"expense_ratio": "0.74"}, False),
        ({"expense_ratio": "1.50"}, True),
        ({"min_sip_investment": 500}, True),
        ({"nav": 233.5, "aum": 1.5}, False),
        ({"nav": 23.08}, True),
    ],
)
def test_large_changes_are_flagged_but_published(index, change, flagged):
    def edit(data):
        data.update(change)
        data["historic_fund_expense"][0]["expense_ratio"] = data["expense_ratio"]

    warnings = run(
        CORPUS, index, fake_fetcher({MID_CAP: edit_data(page(MID_CAP), edit)}), FakeEmbedder()
    )

    assert any("changed from" in w for w in warnings) is flagged


def test_unreadable_previous_index_is_replaced(index):
    index.write_bytes(b"not a database, just some damaged bytes")

    warnings = run(CORPUS, index, fake_fetcher(), FakeEmbedder())

    assert any("could not be read" in w for w in warnings)
    assert len(query(index, "SELECT * FROM facts")) == 5 * len(FIELDS)


def test_only_one_job_runs_at_a_time(index):
    with open(f"{index}.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with pytest.raises(SourceError, match="already running"):
            run(CORPUS, index, fake_fetcher(), FakeEmbedder())


def test_checked_links_are_included_with_their_date(tmp_path):
    raw = yaml.safe_load((CORPUS / "sources.yaml").read_text(encoding="utf-8"))
    raw["sources"][-1]["checked_on"] = "2026-12-28"
    (tmp_path / "sources.yaml").write_text(yaml.safe_dump(raw), encoding="utf-8")
    shutil.copy(CORPUS / "search_phrases.yaml", tmp_path)
    index = tmp_path / "index.sqlite"

    assert run(tmp_path, index, fake_fetcher(), FakeEmbedder()) == []
    rows = query(index, "SELECT fetched_at FROM sources WHERE id = 'hdfc-factsheet'")
    assert rows == [("2026-12-28",)]
