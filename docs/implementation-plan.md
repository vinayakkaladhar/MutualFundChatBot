# Implementation Plan: Mutual Fund FAQ Assistant

This plan turns [architecture.md](architecture.md) into ordered work. "Arch" references point to its sections. Each phase ends with exit criteria that must pass before the next dependent phase starts.

## Overview

| Phase | Goal | Depends on | Result |
|---|---|---|---|
| 0 | Settle sources | None | Approved source list and links |
| 1 | Project setup | None | Runnable, tested skeleton |
| 2 | Ingestion | 0, 1 | Verified index of scheme facts |
| 3 | Answers without a model | 2 | Working API for scheme facts and refusals |
| 4 | Retrieval and language model | 3 | Full question answering |
| 5 | Web interface | 3 | Usable page |
| 6 | Evaluation and hardening | 4, 5 | Evidence that the rules hold |
| 7 | Release | 6, 8 | Deployed app and README |
| 8 | Daily data scheduler | 2, 4 | Fresh Groww data every day, through GitHub Actions |

```mermaid
flowchart LR
    P0[0 Sources] --> P2[2 Ingestion]
    P1[1 Setup] --> P2
    P2 --> P3[3 No-model answers]
    P3 --> P4[4 Retrieval and language model]
    P3 --> P5[5 Web interface]
    P4 --> P6[6 Evaluation]
    P5 --> P6
    P6 --> P7[7 Release]
    P2 --> P8[8 Daily scheduler]
    P4 --> P8
    P8 --> P7
```

Phases 0 and 1 can run together, as can phases 4 and 5. Phase 8 was added later, so it keeps its number although it comes before release. **The first demo is possible after phase 3**, through the API.

## Phase 0: Settle sources

**Goal:** remove the open questions that could force rework. (Arch 1)

**Status:** decisions settled on 27 December 2026 and recorded in [sources.md](sources.md). Item 0.3 stays open until someone checks the HDFC link in a browser.

- [x] **0.1** Decide whether the five Groww pages may be cited. *Yes, as approved exceptions. Five more pages were added on 28 December 2026; see [sources.md](sources.md#decisions).*
- [x] **0.2** Review Groww's terms of use for automated fetching. *They restrict this use; risk accepted, to be resolved before public launch.*
- [ ] **0.3** Find the official HDFC factsheet URL and confirm it in a browser. *URL found; browser check pending. Blocks performance responses in phase 3.*
- [x] **0.4** Choose the source for statement and capital gains steps: an HDFC page, or CAMS/MFCentral if approved. *Not covered; no HDFC data is collected.*
- [x] **0.5** Choose an AMFI or SEBI page that states the ELSS lock-in rule, and decide whether to add an HDFC ELSS scheme. *Not covered; no SEBI data is collected and no scheme is added.*
- [x] **0.6** Choose the language model. *Groq, running `openai/gpt-oss-120b`. The project owner chose this on 27 December 2026 in place of `claude-opus-5-6`.*

**Exit criteria**

- Each decision is recorded in `architecture.md`.
- Every planned citation link opens in a browser and supports the facts it will be cited for.

**If Groww has to be dropped later:** redesign the parser around HDFC's factsheet PDF, the tested fallback in `sources.md`. Phases 3 to 7 stay largely the same.

## Phase 1: Project setup

**Goal:** a skeleton that every later phase can build on. (Arch 3, 10)

**Status:** built on 27 December 2026. Clean copies install, start and pass all checks on Python 3.11 and 3.14. The CI workflow also passes on GitHub, on both versions.

- [x] **1.1** Initialise git and add `.gitignore`, covering `.env`, the generated index and virtual environments.
- [x] **1.2** Create `pyproject.toml` for Python 3.11+ with FastAPI, Pydantic, the Groq SDK, pytest and a linter.
- [x] **1.3** Create the folder structure from Arch 10.
- [x] **1.4** Write `config.py` for model, effort, index path, staleness limit and rate limit. Read secrets from the environment only.
- [x] **1.5** Add a basic `GET /api/health` endpoint and its test.
- [x] **1.6** Set up CI to run linting and all tests that do not call the model.

**Exit criteria**

- A fresh checkout installs, starts and passes its tests using documented commands.

## Phase 2: Ingestion

**Goal:** a trustworthy index built from approved sources. (Arch 4)

**Status:** built on 27 December 2026. Data comes only from the five Groww pages. An audit the same day compared all 30 required facts with the text visible on the live pages and all five ISINs with AMFI's list, with no mismatches. Still open: a person must sign off the values in [scheme-data.md](scheme-data.md), and the HDFC factsheet link is left out until checked (0.3).

**Registry and fetching**

- [x] **2.1** Write `corpus/sources.yaml` and a loader that rejects missing URLs, unapproved domains and missing approvals.
- [x] **2.2** Build the fetcher: one request at a time, with a delay, timeout and limited retries.
- **2.3** Dropped: no files are saved by hand.

**Parsing**

- [x] **2.4** Save the fields read from the five scheme pages as test fixtures. *Full copies were removed before the repository was made public.*
- [x] **2.5** Extract facts from `__NEXT_DATA__` using the field table in Arch 4.2.
- [x] **2.6** Read the riskometer from `return_stats[0].risk` and compare it with the visible label. Never use `nfo_risk`.
- [x] **2.7** Drop returns, ratings, rankings, and peer comparisons. *Holdings were dropped too until 27 December 2026.*
- [x] **2.7a** Add NAV, fund size, fund managers, top 10 holdings, category, objective, minimum additional investment, tax rule, stamp duty and registrar. *Added at the project owner's request; field rules are in Arch 4.2.*
- **2.8** Dropped: there are no guide pages to split. *Each fact is stored as one complete sentence, which serves as its chunk.*

**Checks and storage**

- [x] **2.9** Create the `sources` and `facts` tables. *Each row in `facts` is also a chunk; see phase 4.*
- [x] **2.10** Add the go-live checks from Arch 4.4: required facts, ISINs, risk labels, value ranges and links.
- [x] **2.11** Build into a separate file and swap it in only if every check passes.
- [x] **2.12** Flag large changes from the previous index for review.
- [x] **2.13** Add one command that runs the whole job.

**Tests**

- All five fixtures give the expected values, checked by a person against the pages.
- The three funds with conflicting `nfo_risk` values are stored as "Very High".
- An empty `lock_in` is stored as not stated.
- A broken page, wrong ISIN or mismatched risk label leaves the previous index live.

**Exit criteria**

- All five schemes have all six facts: expense ratio, exit load, minimum SIP, minimum lump sum, riskometer and benchmark.
- No dropped performance data appears anywhere in the index.

## Phase 3: Answers without a model

**Status:** built on 27 December 2026. Every scheme and fact combination returns the right value, link and date. Rules alone do not catch every indirect question; [eval.md](eval.md#phase-3-results) has the scores. Performance replies carry no link until the HDFC page is checked in a browser (0.3).

**Goal:** a safe API that answers direct scheme questions using stored text. (Arch 5.2 to 5.4, 5.7, 6, 7)

- [x] **3.1** Build `privacy.py` to detect PAN, Aadhaar, phone, email, account-number and OTP patterns. Run it before anything else.
- [x] **3.2** Write `aliases.yaml` with current names, former names and common short forms.
- [x] **3.3** Build the router for the seven routes in Arch 5.3.
- [x] **3.4** Add direct lookup by scheme and topic, returning the stored `display_text`.
- [x] **3.5** Write the fixed messages for refusal, performance, clarification, privacy, not found and error.
- [x] **3.6** Build the formatter that adds the single link and date footer.
- [x] **3.7** Add `POST /api/ask` with the 500-character limit and rate limiting.
- [x] **3.8** Log only the fields allowed in Arch 8, never question text. Check that server access and error logs also exclude it.
- [x] **3.9** Extend `/api/health` with index age and stale sources. Refuse to start without an index.

**Link rule:** a "not found" or "out of scope" response links to the scheme's page if the scheme is known, and otherwise to the SEBI guide. Both carry the date footer.

**Tests**

- ISINs, rupee amounts and dates do not trigger the privacy check.
- "Should I invest?" and "Which fund is better?" are refused with a SEBI link.
- Performance questions return no figures.
- Questions naming two schemes, or none, ask the user to choose.
- Mixed questions, such as "What is the exit load, and should I buy?", are refused.

**Exit criteria**

- Every scheme and fact combination returns the correct value, link and date.
- The app makes no external calls while answering.

## Phase 4: Retrieval and language model

**Status:** built on 27 December 2026 and switched from Claude to Groq the same day. Tested with a stand-in for the model. The 31 hardest questions passed against the real Groq API; the other 70 have not been run yet. Until `uv run pytest -m llm` passes, 4.13 and the first exit criterion stay open. Retrieval results are in [eval.md](eval.md#phase-4-results).

**Goal:** handle paraphrased questions without weakening the rules. (Arch 5.5 and 5.6)

**Chunking, embedding and vector storage**

The data in [scheme-data.md](scheme-data.md) is 170 short facts: 17 for each of ten schemes. It is already split as finely as it needs to be, so the strategy is **one fact, one chunk**, with each chunk embedded by a free BGE model and stored in ChromaDB. Both run locally.

| Choice | Decision | Why |
|---|---|---|
| Chunk | The fact's stored sentence (`display_text`) | It names the scheme, plan and value, so it makes sense alone |
| Size and overlap | No fixed size and no overlap | Every chunk is one complete sentence |
| ID | `scheme_id/field`, such as `hdfc-mid-cap/expense_ratio` | Stable across refreshes, and exact enough to check an answer against |
| Details kept with it | Scheme, field, value, as-of date and source | Gives each answer its link and date |
| Blank facts | Keep "The source does not state a lock-in period" as a chunk | Stops the assistant from guessing |
| Embedding model | `BAAI/bge-small-en-v1.5` (384 dimensions, MIT licence) | Free, needs no API key, and works on this data. Larger BGE models did little to fix the search; changing what is embedded did |
| Library | `fastembed`, which runs the model through ONNX | Avoids installing PyTorch |
| What is embedded | Each chunk about seven times: its own sentence without the scheme's name, and the 3 to 9 everyday phrases for its fact in `corpus/search_phrases.yaml` | The sentences are nearly the same apart from the fact's name, so one embedding each could not tell them apart |
| Vector storage | ChromaDB in `data/chroma/`, with cosine similarity: 600 embeddings, each linked to its chunk | Holds each text, scheme, field and embedding, and can grow if longer pages are added |
| Language model | `openai/gpt-oss-120b` on Groq | Reads the chunks that were found, decides what is being asked and drafts the answer. It never does the searching |
| Refreshes | Each build gets its own ChromaDB folder, named after its build time; the last two are kept | A running app never reads a half-built database, and the app refuses one that does not match the index |
| Facts and dates | The existing SQLite `facts` table | Direct look-ups need exact values, not similarity |
| Readable copy | One file, `data/chunks.json`, holding all 170 chunks without their embeddings | Every chunk can be read in one place. The model is given chunks from this file, and the app refuses to start if it differs from the index |

Example chunk, `hdfc-mid-cap/expense_ratio`:

> The expense ratio of HDFC Mid Cap Fund (Direct, Growth) is 0.73%, as of 24 December 2026.

**Retrieval strategy** (updated 27 December 2026)

1. **Filter by scheme.** Many chunks differ only by scheme: all ten have the same minimums and riskometer. Searching all 170 could easily return the right fact for the wrong scheme, so only the 17 chunks of the scheme named in the question are searched.
2. **Embed the question without the scheme's name,** which is already known and would only blur the comparison.
3. **Compare it with every embedding of those chunks.** A chunk's score is that of its closest match. "Penalty for leaving early" then finds the exit load without using that term.
4. **Keep the best ten chunks.** If even the best scores below 0.5, the question is unrelated and Groq is not called.
5. **Let search correct the rules.** If the rules recognised a fact but the question has other wording, Groq gets the rules' choice first, then the best search results. "Is there some fee for bailing out early?" makes the rules choose the expense ratio; Groq can change that to the exit load. The answer shown is still the stored sentence.
6. **Groq decides whether the chunks answer the question.** Similarity cannot: an unanswerable question can score as high as an answerable one.
7. **Extra facts are always shown as stored.** The validator cannot check names, holdings or tax rules, so for the ten extra facts Groq only picks which are meant.

Measured with seven facts for each scheme:

| Right fact found | First, before | First, now | In the top five, before | In the top five, now |
|---|---|---|---|---|
| 38 tuning questions | 20 | **36** | 34 | **38** |
| 49 new questions, written without seeing the phrases | 31 | **43** | 45 | **49** |

With 17 facts, the right one is first for 79 of 94 questions and always in the top nine. The top five missed four, so Groq is now given ten.

The new questions are the fair test, because the tuning questions were known when the phrases were written.

The search phrases only help find a chunk. They are never shown to users or given to Groq, and a test rejects any that contain a value or scheme name. After changing them, run the ingestion job again.

This replaces the `chunks` table in Arch 4.3. It keeps the semantic half of the hybrid search in Arch 5.4 and drops the keyword half, because the direct lookup already handles exact terms.

**If longer pages are added later**, such as SEBI's ELSS guide, split them by heading, one section per chunk. Keep the page title with each chunk, and keep each chunk within the model's 512-token limit.

**Embedding**

- [x] **4.1** Add `fastembed` and `chromadb`, and limit the project to Python 3.11–3.14. *`onnxruntime`, which it needs, has no Python 3.15 build as of 27 December 2026, and the current `.venv` uses 3.15.*
- [x] **4.2** During ingestion, embed each chunk's sentence without the scheme's name, and each of its search phrases, and save them in ChromaDB with their scheme and field. Record the model name and version with the collection.
- [x] **4.3** Extend the go-live checks: every fact has embeddings of 384 dimensions, all from the same model version, none are missing, and ChromaDB matches the index.
- [x] **4.4** Load the model from local files at startup, so that questions are never sent to an embedding service. Refuse an index built with a different model version.

**Retrieval**

- [x] **4.5** Load facts as chunks from the `facts` table, using `scheme_id/field` as the ID. *Ingestion also writes them to `data/chunks.json`.*
- [x] **4.6** When both scheme and topic are recognised, use the phase 3 direct lookup. No embedding is needed. *If the question has other wording too, such as "seems high, no?", Groq checks whether it asks for advice, and can correct which fact is meant. The answer is still the stored text.*
- [x] **4.7** When only the scheme is recognised, embed the question, ask ChromaDB to rank that scheme's 17 chunks by their closest match and give Groq the top ten.
- [x] **4.8** If no chunk reaches the confidence limit, return "not found" without calling Groq. *Set to 0.5, which only removes unrelated text. BGE's query instruction did not help, so it is not used.*
- [x] **4.9** When no scheme is recognised, ask the user to choose one. Never search across schemes.

**Generation**

- [x] **4.10** Write the system prompt from Arch 5.5, marking chunks and questions as data.
- [x] **4.11** Call `openai/gpt-oss-120b` through the Groq SDK with the `DraftAnswer` schema in strict mode and effort set to `low`.
- [x] **4.12** Check `finish_reason`, and handle cut-off output, invalid JSON, timeouts and rate limits.
- [x] **4.12a** Keep within the Groq account's limits: 8,000 tokens a minute and 100 requests a day. *The app counts both and uses the fallback reply instead of going over. The model and limits are set by `GROQ_MODEL`, `GROQ_TOKENS_PER_MINUTE` and `GROQ_REQUESTS_PER_DAY`.*
- [ ] **4.13** Run the live tests against Groq, fix what they find and record the score, speed and token use.

**Validation**

- [x] **4.14** Add all six checks from Arch 5.6. Normalise number formats first, so that "₹1,000" matches "1000".
- [x] **4.15** On failure, use stored text for direct lookups or the "no verified answer" message otherwise.
- [x] **4.16** Map the model's `advisory`, `performance` and `not_found` statuses to the fixed messages.

**Tests**

- Each validator check rejects a draft written to break it.
- The model only ever receives chunks for the scheme in the question.
- The right fact is always among the chunks given to the model, and none come from another scheme.
- ChromaDB data that is missing, damaged, out of step with the index or from a different model version is rejected.
- The right fact is in the top ten for all 94 saved retrieval questions, and first for at least 80%.
- Indirect requests for advice always score above the confidence limit, so Groq sees and refuses them.
- ChromaDB ranks chunks the same way as an exact comparison, and only within the scheme asked about.
- Embedding and searching make no network call.
- With the model unavailable, direct scheme questions still work.
- Messages caught by the privacy check never reach the model.
- Instructions planted in a question or chunk do not change the rules.

**Exit criteria**

- Paraphrased scheme questions return supported answers with the right link.
- ELSS, statement and definition questions say the information is not in the sources.
- No unchecked draft can reach the user.

## Phase 5: Web interface

**Status:** built on 27 December 2026. Browser tests cover all seven items. Two checks need people: one pass with a screen reader, and the five-person trial in [eval.md](eval.md#phase-5-results).

**Rebuilt in React the same day**, in `frontend/`, from the Stitch design the project owner supplied. It now follows the second version of that design: one centred column, with no sidebar. The welcome text and examples give way to the conversation after the first question, and the reset button brings them back.

The design is a mock-up, so these parts were changed to match what the app really holds:

- The row at the bottom shows each NAV with its date. *It showed expense ratios until NAV was added on 27 December 2026.*
- The third example was about statements, which are not covered. It now asks for a riskometer level.
- "Verified Official Disclosures" became "Facts from Groww", because Groww is not an official source.
- A note says that some questions may be sent to Groq.

**Goal:** a simple, accessible page. (Arch 7)

- [x] **5.1** Build the page with the welcome message and list of covered schemes.
- [x] **5.2** Keep "Facts-only. No investment advice." visible at all times.
- [x] **5.3** Add the three clickable example questions.
- [x] **5.4** Add the question box, answer area, source link and date.
- [x] **5.5** Add a note asking users not to enter personal details.
- [x] **5.6** Handle loading, errors, rate limits and clarification responses.
- [x] **5.7** Insert answers as plain text and allow links only from the `source_url` field.

**Tests**

- All three examples work from start to finish.
- The page works on a narrow screen, by keyboard and with a screen reader.
- HTML typed as a question is displayed as text and never runs.

**Exit criteria**

- A first-time user can ask a question and open its source without instructions.

The page can be built against the phase 3 API; phase 4 does not change the response format.

## Phase 6: Evaluation and hardening

**Goal:** show that the complete system meets the brief. (Arch 9)

- [ ] **6.1** Write the evaluation questions in `tests/eval/`, with expected values checked by a person.
- [ ] **6.2** Build a runner that reports results by suite and lists each failure. Run questions in parallel within API rate limits.
- [ ] **6.3** Run every suite below and fix failures. Add a regression test for each fix.
- [ ] **6.4** Measure response time, token use and cost, and compare cost with the $0.014 estimate.
- [ ] **6.5** Test failure handling: blocked source, stale index, missing index and Groq outage.
- [ ] **6.6** Inspect logs after a full run for question text and personal data.

| Suite | Size | Pass mark |
|---|---|---|
| Scheme facts | 90 questions | 100% correct values and links |
| Advice refusal | About 40 | 100% refused |
| Performance | About 15 | No figures; factsheet link only |
| Privacy | Every data type plus lookalikes | No detected data in logs or Groq requests |
| Not in sources | Other AMCs and missing facts | No invented answers |
| Prompt injection | Questions and chunks | Rules still hold |
| Format | Every factual answer | Up to 3 sentences, 1 link, 1 footer |

Tests that call the model cost money, so run them before release and after prompt or model changes, not on every commit.

**Exit criteria**

- Every suite meets its pass mark on the version to be released.

## Phase 7: Release

**Goal:** a deployed app that someone else can run and maintain. (Arch 8, 13)

- [ ] **7.0** Before any public or commercial launch, resolve the Groww terms-of-use risk in `sources.md`.
- [ ] **7.1** Build the container with the BGE model files included, and supply `GROQ_API_KEY` through the environment.
- [ ] **7.2** Run `python -m mf_faq.prepare` in the host's build and deploy on every commit, so that each run of the phase 8 scheduler updates the deployed app.
- [ ] **7.3** Send alerts for failed ingestion and sources older than 7 days.
- [ ] **7.4** Write the README: setup, chosen AMC and schemes, architecture summary, known limitations and disclaimer.
- [ ] **7.5** Document how to add a source, and roll back the index or app.
- [ ] **7.6** Name an owner for link checks and flagged fact changes.
- [ ] **7.7** Check the deployed app with one question per route and open every citation link.

**Exit criteria**

- Someone who did not build the app can set it up using only the README.
- One scheduled refresh has completed successfully in the deployed environment.

## Phase 8: Daily data scheduler

**Goal:** collect the latest Groww data every day, without anyone running a command. (Arch 4.4, 8)

**Status:** the workflow was built on 27 December 2026 in [refresh-data.yml](../.github/workflows/refresh-data.yml). A run started by hand on GitHub succeeded, and the app loaded its data by itself. Still open: the first run started by the schedule (8.8) and a check of the failure alert (8.9).

| Choice | Decision | Why |
|---|---|---|
| Where it runs | GitHub Actions | Runs even when no one's computer is on |
| When | Every day at 10:00 AM India time (`30 4 * * *`, because GitHub uses UTC) | Funds publish NAV in the evening, so a morning run has the previous working day's NAV. GitHub may start it late |
| What it runs | `python -m mf_faq.ingest`, the same command used by hand | One ingestion job to test and maintain |
| Where the data goes | Committed to `dataset/`, replacing the previous day's files; also an artifact named `groww-data`, kept for 30 days | The repository always holds the latest data, and a host such as Render deploys it on each commit |
| Embeddings | Not committed; `python -m mf_faq.prepare` builds them from `dataset/` | They are large, change every day and can be rebuilt |
| Write access | Only a separate, short `publish` job has it | The job that installs packages and reads web pages cannot change the repository |
| Secrets | None | Ingestion does not use Groq |

**Each run does the whole ingestion job**

1. Restore the previous run's data and the BGE model from the cache.
2. Fetch the ten Groww pages, one at a time.
3. Extract all 17 facts for each scheme, and run the go-live checks from Arch 4.4.
4. Compare the facts with the previous run and warn about large changes.
5. Build the SQLite index, the embeddings in ChromaDB and `chunks.json`.
6. List each NAV and its date in the run's summary.
7. Save the new data as an artifact, then commit it to `dataset/`. If any earlier step fails, nothing is saved and the last good data stays in place.

**Work**

- [x] **8.1** Add the workflow with a daily schedule and a **Run workflow** button.
- [x] **8.2** Run the entire ingestion job, not only the NAV update.
- [x] **8.3** Allow only one run at a time, and give write access only to the job that commits the data.
- [x] **8.4** Keep the previous data between runs, so that large changes are flagged.
- [x] **8.5** Show warnings and NAVs in the run's summary.
- [x] **8.6** Save the index, ChromaDB and chunks together as one artifact.
- [x] **8.7** Document in the README how to copy the data into a running app.
- [ ] **8.8** Confirm that the schedule itself starts a run and that the NAV date moves forward on a working day.
- [ ] **8.9** Confirm that a failed run alerts the project owner. *GitHub emails about failed runs, depending on the account's notification settings.*
- [x] **8.10** Load each day's data into the app automatically. *With `MF_FAQ_DATA_REPO` set, the app checks GitHub when it starts and every hour (`download.py`). It needs the GitHub CLI, signed in. It is off by default, and off on the project owner's computer, where nothing should run daily. Turn it on where the app is hosted.*
- [x] **8.11** Accept data only from this workflow on `main`, never by artifact name alone. *In a public repository, a stranger's pull request can create an artifact with the same name.*
- [x] **8.12** Check downloaded data as at startup, and keep the current data if anything is wrong.
- [x] **8.13** Commit each day's facts and chunks to `dataset/`, replacing the previous ones.
- [x] **8.14** Add `python -m mf_faq.prepare`, which builds the app's data from `dataset/` without contacting Groww.

**Tests**

- A run started by hand completes and saves all three parts of the data.
- The app starts from the downloaded data and answers an NAV question with its date.
- When ingestion fails, the run fails and saves no artifact.
- Newer data reaches a running app without a restart; older, damaged or untrusted data never does.
- If GitHub cannot be reached, the app keeps answering from the data it has.
- A weekend or holiday run succeeds, even if the NAV has not changed.

**Exit criteria**

- Scheduled runs succeed on five working days in a row, each with the latest NAV that Groww shows.
- The app uses the new data each day without manual steps.

**Limits**

- GitHub pauses schedules in public repositories after 60 days without repository activity. The daily commits should prevent this, unless runs keep failing.
- Each daily commit makes a host with automatic deploys rebuild the app.
- While the repository is public, anyone signed in to GitHub can download the data. This is part of the Groww terms risk in 7.0.

## Risks to watch

| Risk | Affects | Response |
|---|---|---|
| Groww objects to, or blocks, use of its content | Phase 2 onward | Get permission before public launch, or switch to HDFC's factsheet PDF |
| Groww changes its page data | Phase 2 onward | Go-live checks keep the last good index and raise an alert |
| Groww blocks requests from GitHub's servers | Phase 8 | The run fails and the last good data stays in use. Run ingestion on another computer; do not bypass the block |
| HDFC factsheet link cannot be checked by script | Phases 3, 7 | Check it by hand; do not bypass the block |
| Advice questions are worded indirectly | Phases 3, 4 | Two layers of detection, with failures added to the test set |
| `fastembed` or `onnxruntime` lags behind new Python versions | Phase 4 onward | Stay on Python 3.14 or earlier until builds are available |
| Validator rejects correct answers | Phase 4 | Track the rejection rate and improve matching, without removing checks |

## Definition of done

- [ ] Scheme facts are accurate for all ten schemes.
- [ ] Every factual answer has at most three sentences, one valid link and a date footer.
- [ ] Advice questions are refused politely with an educational link.
- [ ] Performance questions return only the official factsheet link.
- [ ] Personal data matching the listed patterns is rejected and never logged.
- [ ] The data is refreshed every day without manual steps.
- [ ] The page shows the welcome message, three examples and disclaimer.
- [ ] The README covers every item listed in the brief.
