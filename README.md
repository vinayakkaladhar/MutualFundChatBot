# Mutual Fund FAQ Assistant

A facts-only assistant for questions about five HDFC mutual fund schemes.

> **Facts-only. No investment advice.**

**Status:** you can ask questions on a web page or through an API. It uses rules, stored facts and a language model on Groq. The model has passed its 31 hardest test questions; a longer run is still to do. It is not deployed yet. See the [implementation plan](docs/implementation-plan.md).

## Setup

You need [uv](https://docs.astral.sh/uv/getting-started/installation/), which also installs Python if necessary, and [Node.js](https://nodejs.org/) 22.12 or later to build the web page.

```sh
uv sync
(cd frontend && npm ci && npm run build)
uv run python -m mf_faq.ingest
uv run uvicorn mf_faq.api:app --reload
```

The second command builds the web page. The third collects the data; the app will not start without it. Then open http://127.0.0.1:8000 and ask a question. To use the API instead:

```sh
curl -s http://127.0.0.1:8000/api/ask -H 'Content-Type: application/json' \
  -d '{"question": "What is the exit load on HDFC Small Cap Fund?"}'
```

You can also try it in a browser at http://127.0.0.1:8000/docs. http://127.0.0.1:8000/api/health shows whether the data is up to date.

## Collect the data

```sh
uv run python -m mf_faq.ingest
```

Run this again to refresh the data. It fetches the approved pages in `corpus/sources.yaml`, checks them and builds `data/index.sqlite` (the facts), `data/chroma/` (a ChromaDB database of the embeddings used for searching) and `data/chunks.json` (a readable copy of all 85 chunks that the model can be given). The first run also downloads a free embedding model (about 65 MB) to `data/models/`; after that, embedding happens on this computer. Do not edit any of these by hand; the app will not start if they disagree. It takes about 15 seconds because it pauses between requests. If anything fails, the previous index stays in place and the command exits with an error.

To help the search understand more ways of asking, add phrases to `corpus/search_phrases.yaml` and run this again.

NAV changes every working day and is only as recent as the last run. Every NAV answer shows its date.

### Daily refresh on GitHub

`.github/workflows/refresh-data.yml` collects the data every day at 10:00 AM India time, once this repository is on GitHub with the file on its default branch. To run it at any other time, open the Actions tab, choose **Refresh Groww data** and select **Run workflow**. If a page is missing or looks wrong, the run fails and saves nothing.

Each run then replaces the data in `dataset/` with a commit: `index.sqlite` (the facts) and `chunks.json` (a readable copy). Earlier versions stay in the git history. The run also lists the NAVs in its summary and saves everything, embeddings included, for 30 days as an artifact named `groww-data`. While this repository is public, so is this data; see the [Groww terms risk](docs/sources.md#groww-terms-of-use-risk).

**To build the app's data from `dataset/`** without contacting Groww:

```sh
uv run python -m mf_faq.prepare
```

A host that deploys on every commit, such as Render, gets each day's data by running this in its build. This is the build command for one service that has both the backend and the page:

```sh
npm ci --prefix frontend && npm run build --prefix frontend && uv sync --locked --no-dev && uv run --no-dev python -m mf_faq.prepare
```

Start it with `uv run --no-dev uvicorn mf_faq.api:app --host 0.0.0.0 --port $PORT`.

**To load new data into a running app without a deploy,** install the [GitHub CLI](https://cli.github.com), sign in once with `gh auth login`, and add this to `.env`:

```sh
MF_FAQ_DATA_REPO=vinayakkaladhar/MutualFundChatBot
```

The app then checks GitHub when it starts and every hour while it runs. It uses newer data without a restart, after the same checks as at startup. If anything is wrong, it logs a warning and keeps the data it has. It only accepts data from this workflow on the `main` branch, because anyone's pull request to a public repository could create an artifact with the same name.

To load it once by hand, or to set up a new computer without contacting Groww:

```sh
uv run --env-file .env python -m mf_faq.download
```

Data comes only from the five Groww pages. The SEBI and HDFC entries are links shown to users; nothing is collected from them. The HDFC link stays out of the index until someone opens it in a browser and sets its `checked_on` date.

`tests/fixtures/pages/` holds only the fields the parser reads, not copies of Groww's pages. Do not add full copies: Groww's [terms restrict copying](docs/sources.md#groww-terms-of-use-risk).

## Connect Groq

Create a key at https://console.groq.com/keys, then:

```sh
cp .env.example .env   # then paste your key after GROQ_API_KEY=
uv run --env-file .env uvicorn mf_faq.api:app --reload
```

Directly worded questions, such as "What is the exit load on HDFC Small Cap Fund?", never use the model. It is called only when a question names a covered scheme but is worded in a way the rules cannot settle. It sees only that question and that scheme's stored facts, and its answer is checked against them before it is shown.

Without a key, those questions get "I couldn't produce a verified answer" or, if a fact was recognised, the stored fact. The same happens if Groq is down or a limit is reached.

The model and your account's limits are set in `.env`: `GROQ_MODEL` (default `openai/gpt-oss-120b`), `GROQ_TOKENS_PER_MINUTE` (8,000) and `GROQ_REQUESTS_PER_DAY` (100). The app counts what it uses and stops calling Groq before going over. One question uses about 1,300 tokens, so that is about six a minute. The daily count starts again when the app restarts; Groq's own limit still applies.

## Change the web page

The page is a React app in `frontend/`, written in TypeScript and styled with Tailwind CSS. While the app is running, start a second terminal:

```sh
cd frontend
npm run dev
```

Open the address it prints; changes appear as you save. If the app is not on port 8000, use `API_URL=http://127.0.0.1:8001 npm run dev`. Run `npm run build` when you finish: the app serves the built copy in `src/mf_faq/static/`, which git ignores.

## Checks

```sh
uv run ruff check .
uv run ruff format --check .
uv run pytest
```

The page tests use the built page and Chrome. Without it, run `uv run playwright install chromium` first, or they are skipped.

Tests that call Groq are skipped by default because they use up its quota. Run them after changing the prompt or model:

```sh
uv run --env-file .env pytest -m llm
```

## Settings

Every setting has a default, so none are needed to start. To change one, copy `.env.example` to `.env`, edit it, and add `--env-file .env` after `uv run`. Never commit `.env`.

## Documentation

- [Problem statement](docs/problemstatement.md)
- [Architecture](docs/architecture.md)
- [Approved sources](docs/sources.md)
- [Edge cases](docs/edge-case.md)
- [Evaluation plan](docs/eval.md)
