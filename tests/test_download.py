import json
import shutil
import subprocess
import threading
import time
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from ingest_helpers import CORPUS, REGISTRY, FakeEmbedder, edit_data, fake_fetcher, page

from mf_faq import download
from mf_faq.api import app
from mf_faq.chunks import chunks_path
from mf_faq.ingest.errors import SourceError
from mf_faq.ingest.job import run
from mf_faq.retrieve import load_index
from mf_faq.vectors import vectors_path

REPO = "owner/name"


class FakeGitHub:
    """Stands in for the gh command."""

    def __init__(self, folder):
        self.folder = folder
        self.runs = [self.run(1)]
        self.downloads = []

    @staticmethod
    def run(number, event="schedule", branch="main", hours=1):
        created = datetime.now(UTC) + timedelta(hours=hours)
        return {
            "databaseId": number,
            "event": event,
            "headBranch": branch,
            "createdAt": created.strftime("%Y-%m-%dT%H:%M:%SZ"),
        }

    def __call__(self, *arguments):
        if arguments[1] == "list":
            assert "refresh-data.yml" in arguments
            return json.dumps(self.runs)
        self.downloads.append(int(arguments[2]))
        shutil.copytree(self.folder, arguments[-1], dirs_exist_ok=True)
        return ""


@pytest.fixture
def github(index, tmp_path, monkeypatch):
    """GitHub holds data collected after the local index, with another NAV."""
    folder = tmp_path / "artifact"
    changed = edit_data(page("groww-hdfc-mid-cap"), lambda d: d.update(nav=231.5))
    pages = fake_fetcher({"groww-hdfc-mid-cap": changed})
    run(CORPUS, folder / "index.sqlite", pages, FakeEmbedder())
    fake = FakeGitHub(folder)
    monkeypatch.setattr(download, "_gh", fake)
    return fake


def update(index):
    return download.update(REPO, index, REGISTRY, FakeEmbedder())


def nav(index):
    return load_index(index).values["hdfc-mid-cap", "nav"]


def test_newer_data_replaces_the_old_and_a_running_app_uses_it(client, index, github):
    question = {"question": "NAV of HDFC Mid Cap"}
    assert "₹230.813" in client.post("/api/ask", json=question).json()["text"]

    assert update(index) is True

    assert "₹231.50" in client.post("/api/ask", json=question).json()["text"]
    assert "231.50" in chunks_path(index).read_text("utf-8")
    assert client.get("/api/health").json()["status"] == "ok"
    assert not list(index.parent.glob("download-*"))
    with TestClient(app):  # It also passes every check at startup.
        pass


def test_data_that_is_not_newer_is_not_downloaded(index, github):
    github.runs = [github.run(1, hours=-1)]

    assert update(index) is False
    assert github.downloads == []


def test_only_the_workflow_on_main_is_trusted(index, github):
    github.runs = [
        github.run(3, event="pull_request", hours=3),
        github.run(2, branch="other", hours=2),
        github.run(1),
    ]
    assert update(index) is True
    assert github.downloads == [1]


def test_no_runs_yet(index, github):
    github.runs = []

    assert update(index) is False


def test_first_download_needs_no_existing_data(tmp_path, github):
    path = tmp_path / "new" / "index.sqlite"

    assert update(path) is True
    assert nav(path) == "₹231.50"


@pytest.mark.parametrize("damage", ["no index", "chunks", "vectors", "link"])
def test_bad_downloads_keep_the_current_data(index, good_index, github, damage):
    new = github.folder / "index.sqlite"
    if damage == "no index":
        new.unlink()
    elif damage == "chunks":
        chunks_path(new).write_text("{}")
    elif damage == "vectors":
        shutil.rmtree(vectors_path(new))
    else:
        import sqlite3
        from contextlib import closing

        with closing(sqlite3.connect(new)) as db:
            db.execute("UPDATE sources SET url = 'https://example.com/x' WHERE scheme_id <> ''")
            db.commit()

    with pytest.raises(SourceError):
        update(index)

    assert index.read_bytes() == good_index
    assert not list(index.parent.glob("download-*"))


@pytest.mark.parametrize(
    ("problem", "message"),
    [
        (FileNotFoundError(), "not installed"),
        (subprocess.TimeoutExpired("gh", 1), "too long"),
        (subprocess.CalledProcessError(1, "gh", stderr="not signed in"), "not signed in"),
    ],
)
def test_github_problems_are_explained(index, monkeypatch, problem, message):
    def fail(*_, **__):
        raise problem

    monkeypatch.setattr(subprocess, "run", fail)

    with pytest.raises(SourceError, match=message):
        update(index)


def test_groq_key_is_not_passed_to_github(monkeypatch):
    seen = {}
    monkeypatch.setenv("GROQ_API_KEY", "secret")

    def record(_, env, **__):
        seen.update(env)
        return subprocess.CompletedProcess([], 0, stdout="[]")

    monkeypatch.setattr(subprocess, "run", record)
    download._gh("run", "list")

    assert seen and "GROQ_API_KEY" not in seen


def test_app_updates_itself_when_a_repository_is_set(index, github, monkeypatch):
    monkeypatch.setenv("MF_FAQ_INDEX_PATH", str(index))
    monkeypatch.setenv("MF_FAQ_DATA_REPO", REPO)
    with TestClient(app):
        deadline = time.monotonic() + 10
        while nav(index) != "₹231.50" and time.monotonic() < deadline:
            time.sleep(0.05)
    assert nav(index) == "₹231.50"
    assert "data-updates" not in [thread.name for thread in threading.enumerate()]


def test_app_does_not_contact_github_by_default(client, github):
    assert github.downloads == []
    assert "data-updates" not in [thread.name for thread in threading.enumerate()]


def test_a_failed_check_does_not_stop_later_ones(index, monkeypatch):
    calls = []
    stop = threading.Event()

    def fail(*_):
        calls.append(1)
        if len(calls) == 2:
            stop.set()
        raise SourceError("offline")

    monkeypatch.setattr(download, "update", fail)
    monkeypatch.setattr(download, "CHECK_EVERY_SECONDS", 0)
    download.keep_updated(REPO, index, REGISTRY, FakeEmbedder(), stop)

    assert len(calls) == 2
