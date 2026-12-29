# Architecture: Mutual Fund FAQ Assistant

Based on [problemstatement.md](problemstatement.md). Setup, ingestion, rules, retrieval and the language model step are built. The web page is built too. Deployment is still a proposed design. Statements about source pages were checked on 27 December 2026.

## 1. Summary

The assistant answers factual questions about ten HDFC Mutual Fund schemes. An offline job turns a fixed list of pages into a small local index. At question time, the app retrieves matching facts, asks a language model on Groq to phrase an answer from them, and checks the result before showing it.

The main principle is that **code enforces the rules and the model only writes the wording**. The citation link, date footer, sentence limit, refusal text and privacy checks do not depend on the model following instructions.

### Source decisions

Settled in phase 0 on 27 December 2026. Details and evidence are in [sources.md](sources.md).

| # | Issue | Decision |
|---|---|---|
| 1 | The brief supplies Groww URLs but also bans aggregator websites. | Use and cite the ten Groww pages in section 2 as approved exceptions: five from the brief and five added on 28 December 2026. No other aggregator pages. |
| 2 | Groww's terms prohibit copying content, entering it into a database or displaying it. | Proceed, with the risk accepted by the project owner. Resolve before any public or commercial launch. |
| 3 | `hdfcfund.com` returns HTTP 403 to scripted requests. | Collect no HDFC data. Show the factsheet page as a link only. |
| 4 | The brief asks for ELSS lock-in answers, but none of the schemes is an ELSS fund. | Not covered; say it is not in the sources. |
| 5 | Statement downloads can involve CAMS or MFCentral, which are not AMC, AMFI or SEBI sites. | Not covered; say it is not in the sources. |
| 6 | Which language model service to use. | Groq, chosen by the project owner on 27 December 2026 in place of Claude. |

If Groww has to be dropped, HDFC's monthly factsheet PDF is the tested fallback. Ingestion and citations would change, but the rest of the design would stay the same.

## 2. Scope

**AMC:** HDFC Mutual Fund. All schemes are Direct Plan, Growth option.

| Scheme ID | Scheme | ISIN | Source |
|---|---|---|---|
| `hdfc-mid-cap` | HDFC Mid Cap Fund | INF179K01XQ0 | [Groww](https://groww.in/mutual-funds/hdfc-mid-cap-fund-direct-growth) |
| `hdfc-small-cap` | HDFC Small Cap Fund | INF179KA1RW5 | [Groww](https://groww.in/mutual-funds/hdfc-small-cap-fund-direct-growth) |
| `hdfc-large-cap` | HDFC Large Cap Fund | INF179K01YV8 | [Groww](https://groww.in/mutual-funds/hdfc-large-cap-fund-direct-growth) |
| `hdfc-silver-fof` | HDFC Silver ETF FoF | INF179KC1DU7 | [Groww](https://groww.in/mutual-funds/hdfc-silver-etf-fof-direct-growth) |
| `hdfc-multi-cap` | HDFC Multi Cap Fund | INF179KC1BS5 | [Groww](https://groww.in/mutual-funds/hdfc-multi-cap-fund-direct-growth) |
| `hdfc-flexi-cap` | HDFC Flexi Cap | INF179K01UT0 | [Groww](https://groww.in/mutual-funds/hdfc-equity-fund-direct-growth) |
| `hdfc-large-mid-cap` | HDFC Large & Mid Cap Fund | INF179KA1RQ7 | [Groww](https://groww.in/mutual-funds/hdfc-large-mid-cap-fund-direct-growth) |
| `hdfc-focused` | HDFC Focused Fund | INF179K01VK7 | [Groww](https://groww.in/mutual-funds/hdfc-focused-fund-direct-growth) |
| `hdfc-value` | HDFC Value Fund | INF179K01VC4 | [Groww](https://groww.in/mutual-funds/hdfc-value-fund-direct-plan-growth) |
| `hdfc-balanced-advantage` | HDFC Balanced Advantage Fund | INF179K01WA6 | [Groww](https://groww.in/mutual-funds/hdfc-balanced-advantage-fund-direct-growth) |

All ten ISINs also appear in [AMFI's NAV file](https://portal.amfiindia.com/spages/NAVAll.txt), which gives an official check on scheme identity.

**Out of scope:** advice, return calculations, performance comparisons, other AMCs, Regular plans, user accounts, and conversation history. Each question is handled on its own.

## 3. System overview

```mermaid
flowchart TB
    subgraph Offline["Offline: ingestion"]
        REG[Source registry] --> FETCH[Fetch page]
        FETCH --> PARSE[Parse and normalise]
        PARSE --> VALID{Checks pass?}
        VALID -- No --> KEEP[Keep previous data and alert]
        VALID -- Yes --> BUILD[Build facts]
        BUILD --> STORE[(SQLite index)]
    end

    subgraph Online["Online: answering"]
        UI[Web page] --> API[FastAPI]
        API --> PII[Privacy check]
        PII --> ROUTE[Rule-based router]
        ROUTE --> RET[Retriever]
        RET --> LLM[Model on Groq]
        LLM --> CHECK[Answer validator]
        CHECK --> FMT[Formatter]
        FMT --> UI
        PII -- personal data --> FMT
        ROUTE -- advice or performance --> FMT
    end

    STORE --> RET
```

### Technology

| Part | Choice | Reason |
|---|---|---|
| Language | Python 3.11 to 3.14 | Good support for parsing, retrieval and the Groq SDK |
| API | FastAPI with Pydantic | Typed requests and responses |
| UI | React, TypeScript and Tailwind CSS, built with Vite into static files that FastAPI serves | Chosen by the project owner, with a Stitch design. Node.js is needed to build the page but not to run the app |
| Storage | SQLite file | The corpus is small, and direct look-ups need exact values |
| Semantic search | `BAAI/bge-small-en-v1.5` through `fastembed`, stored in ChromaDB | Both are free and run locally, with no paid service |
| Answer model | `openai/gpt-oss-120b` on Groq, effort `low` | Short answers from supplied text need little reasoning |

This is a production model on Groq with strict JSON output. [Groq says](https://console.groq.com/docs/your-data) it does not keep prompts by default, but may log them for up to 30 days to investigate faults or abuse, in the United States. An organization admin can turn this off with Zero Data Retention.

## 4. Ingestion

### 4.1 Source registry

`corpus/sources.yaml` is the only place a source can be added. The app never searches the web or follows links to new pages.

```yaml
- id: groww-hdfc-mid-cap
  kind: scheme_page          # the only kind that is fetched
  scheme_id: hdfc-mid-cap
  url: https://groww.in/mutual-funds/hdfc-mid-cap-fund-direct-growth
  approval: explicit_exception
- id: sebi-understanding-mf
  kind: education_link       # shown with refusals, never fetched
  url: https://investor.sebi.gov.in/understanding_mf.html
  approval: official
- id: hdfc-factsheet
  kind: performance_link     # shown for performance questions, never fetched
  url: https://www.hdfcfund.com/mutual-funds/factsheets
  approval: official
```

Startup fails if a source has a missing URL, an unapproved domain or no approval value.

### 4.2 Extracting scheme facts

Each Groww page embeds its data as JSON in a `__NEXT_DATA__` script tag, under `props.pageProps.mfServerSideData`. Parsing this is more reliable than reading the page layout, and no headless browser is needed.

| Fact | JSON field | Rule |
|---|---|---|
| Expense ratio | `expense_ratio` | Not `base_expense_ratio`, which is a different, lower figure |
| Expense ratio date | `historic_fund_expense[].as_on_date` | Use the latest entry; its value must match `expense_ratio` |
| Exit load | `exit_load` | Not `historic_exit_loads`, which includes expired rules |
| Minimum SIP | `min_sip_investment` | Whole rupees |
| Minimum lump sum | `min_investment_amount` | Whole rupees |
| Benchmark | `benchmark_name` | Store as published |
| Riskometer | `return_stats[0].risk` | **Never use `nfo_risk`**; see below |
| Lock-in | `lock_in` | Empty means "not stated", never "no lock-in" |
| NAV and its date | `nav`, `nav_date` | Both or neither. The page rounds to 2 decimals; the stored value is not rounded |
| Fund size | `aum` | In ₹ crore. The source gives no date |
| Fund managers | `fund_manager_details` | **Never use `fund_manager`**: for the large-cap fund it names someone who is no longer listed on the page |
| Holdings | `holdings` | The 10 largest without cash, with their date |
| Category, objective | `category`, `sub_category`, `description` | Not `category_info`, which wrongly calls every equity scheme "Contra" |
| Additional investment | `mini_additional_investment` | Whole rupees |
| Tax, stamp duty, registrar | `category_info.tax_impact`, `stamp_duty`, `registrar_agent` | Quote as published |
| Identity | `isin`, `scheme_name` | ISIN must match the registry |

**Riskometer trap:** `nfo_risk` says "Moderately High" for several funds, including the mid-, small- and large-cap ones, while the visible pages and `return_stats` say "Very High". Reading the obvious-looking field would give wrong risk answers for those schemes. The parser must also confirm that the chosen value matches the risk label in the visible page text.

Returns, ratings, rankings, pros and cons, and peer comparisons are dropped during parsing, because the brief rules out performance and advice. Data that is not in the index cannot leak into an answer.

ISIN, base expense ratio, portfolio turnover and minimum withdrawal are also left out. They are in the page's data but not visible on the page, so a user could not check them. Launch date is left out because the visible text gives HDFC AMC's own 1999 date for every scheme.

The seven facts named in the brief are required, except lock-in, which may be "not stated". If one of the ten extra facts is missing, it is stored as "not stated" and ingestion continues.

### 4.3 Data model

```text
sources(id, kind, scheme_id, url, title, fetched_at, content_hash)
facts(scheme_id, field, value, display_text, as_of, source_id)
meta(key, value)   # build time
```

ChromaDB, in `data/chroma/`, holds about nine embeddings per chunk: its sentence without the scheme's name, and the search phrases for its fact. Each is stored with its text, scheme and field. Each build has its own folder, so a refresh cannot disturb a running app.

Ingestion also writes all 170 chunks to one readable file, `data/chunks.json`, and the model is given chunks from it. The app refuses to start if this file or ChromaDB differs from the index, and stops calling the model if they come to differ while it is running.

Data comes only from the ten Groww pages, so there are no long documents to split.

- Each scheme fact is already one self-contained chunk: its `display_text` sentence.
- Every chunk belongs to exactly one source, which makes a single correct citation possible.

### 4.4 Checks and refresh

The job runs once a day and can be run by hand. A new index goes live only if:

- all ten schemes have the required facts;
- ISINs match the registry, and risk labels match the visible page;
- values have valid types and plausible ranges, such as an expense ratio between 0% and 3%;
- every citation URL is present and allowed.

The new index is built in a separate file and swapped in at the end. If a check fails, the previous index stays live and an alert is logged. Large changes to a fact are flagged for review.

Fetch gently: one request at a time, with a short delay and respect for `robots.txt`. The scheme page paths were not disallowed there when checked, but Groww's terms restrict this use; see decision 2 in section 1.

## 5. Answering a question

### 5.1 Request flow

```mermaid
sequenceDiagram
    participant U as User
    participant A as API
    participant R as Retriever
    participant C as Groq
    participant V as Validator

    U->>A: Question
    A->>A: Privacy check and routing
    alt Personal data, advice or performance
        A-->>U: Fixed response, no model call
    else Factual question
        A->>R: Scheme, topic and question
        R-->>A: The scheme's chunks, best first
        A->>C: Rules, chunks and question
        C-->>A: Structured draft
        A->>V: Check draft against chunks
        V-->>A: Pass or fail
        A-->>U: Answer, one link and date
    end
```

### 5.2 Privacy check

This runs first, before logging, retrieval or any model call. It looks for PAN, Aadhaar, phone, email, account-number and OTP patterns.

If something matches, the app discards the message and asks the user to resend it without personal details. It does not mask and continue, because partial masking can miss data. The patterns must not trigger on ordinary amounts, dates or ISINs.

### 5.3 Routing

| Route | Example | Result |
|---|---|---|
| `fact` | "Exit load on HDFC Small Cap?" | Retrieve and answer |
| `procedure` | "How do I download my capital gains report?" | Say it is not in the sources |
| `advisory` | "Should I invest in this fund?" | Fixed refusal with a SEBI link |
| `performance` | "What was the 3-year return?" | Fixed message with the factsheet link only |
| `multi_scheme` | "Expense ratios of mid cap and small cap?" | Ask the user to pick one scheme |
| `unclear_scheme` | "What is the exit load?" | Ask which scheme, listing all ten |
| `out_of_scope` | "SBI Bluechip expense ratio?" | Say what is covered |

Rules catch clear cases cheaply. The model can also return a refusal status, which catches indirect wording such as "Is this one safe for my retirement?" If either layer says a question is advisory, the app refuses. Because rules miss some indirect wording, the "not in my sources" replies also say that the assistant cannot give advice.

`multi_scheme` exists because each scheme has its own source page. An answer covering two schemes could not be fully supported by the required single link.

Scheme names are matched through an alias list, including former names such as "HDFC Mid-Cap Opportunities" and "HDFC Top 100". A bare "HDFC fund" is treated as unclear rather than guessed.

### 5.4 Retrieval

1. **Direct lookup:** if the scheme and topic are both known, read that row from `facts`. This covers most expected questions and cannot return the wrong scheme.
2. **Fact with extra wording:** if the question also has words the rules do not know, the model gets the rules' choice and the best search results. It checks whether the question is really asking for advice or performance, and can correct which fact is meant. The stored text is shown.
3. **Topic not recognised:** if only the scheme is known, rank its 17 chunks by their closest match to the question and give the best ten to the model. Each chunk is embedded several times: its own sentence, and everyday ways of asking for that fact from `corpus/search_phrases.yaml`.
4. **Confidence limit:** if even the best chunk scores below 0.5, say the information is not in the sources without calling the model.
5. **Scheme not known:** ask which scheme, without calling the model, so it never sees facts from more than one.

### 5.5 Generation

The model receives a fixed system prompt, the scheme's chunks with IDs, and the question. It returns structured output:

```python
from typing import Literal
from pydantic import BaseModel

class DraftAnswer(BaseModel):
    status: Literal["advisory", "performance", "not_found", "answer"]
    sentences: list[str]       # at most 3, enforced by the validator
    source_chunk_ids: list[str]   # all from one scheme, so there is still one source link
```

The system prompt tells the model to use only the supplied chunks, give no opinion, include no URLs, and return `not_found` when the chunks do not answer the question. Chunks and the user's question are marked as data, so instructions inside them are not followed.

Implementation notes:

- Use the official `groq` SDK and `client.chat.completions.create()` with a strict JSON schema.
- Check `finish_reason` before using the output. Treat anything except `stop` as a failure, and check the JSON again with Pydantic.
- Set reasoning effort explicitly, and do not ask for the reasoning itself.
- Do not retry. When rate-limited, Groq can ask for a long wait, so the user gets the fallback reply instead.
- Put the system prompt first and question-specific content last, so Groq can cache the prompt.

### 5.6 Validation

| Check | Rule |
|---|---|
| Length | 1 to 3 sentences |
| Source | Every ID in `source_chunk_ids` is one of the supplied chunks |
| Facts | Every sentence states a cited fact with its exact stored value, so a correct number cannot be attached to the wrong fact |
| Numbers | Every number and unit in a sentence appears in the chunk for that fact |
| Conditions | "Within 1 year" cannot become "after 1 year", and "not stated" cannot become "none" |
| Scheme | The answer names the requested scheme and no other |
| Links | The model text contains no URL |
| Wording | No advisory phrases such as "you should" or "better option" |

If a check fails or the model is unavailable, the app uses the stored `display_text` for direct lookups. For other questions it says it could not produce a verified answer. An unchecked draft is never shown.

### 5.7 Formatting

Code adds the link and footer from the cited source record:

```text
The expense ratio of HDFC Mid Cap Fund (Direct, Growth) is 0.73%, as of 24 December 2026.

Source: https://groww.in/mutual-funds/hdfc-mid-cap-fund-direct-growth
Last updated from sources: 27 December 2026
```

The footer date is when the cited source was last fetched successfully, or last checked for link-only sources. If the source publishes a separate date for a figure, that date goes in the answer itself.

## 6. Refusal responses

Refusals use fixed text, so tone and links stay consistent. They carry the same footer because the brief requires it on every response.

> I can only share facts about mutual fund schemes, so I can't advise on whether to invest or which fund is better. SEBI's investor guide explains how mutual funds work.
>
> Source: https://investor.sebi.gov.in/understanding_mf.html
> Last updated from sources: \<date\>

Performance questions get one sentence and the official factsheet link, with no figures. The link is `https://www.hdfcfund.com/mutual-funds/factsheets`, which still needs a browser check because of the 403 noted in section 1.

Privacy and clarification messages are prompts for new input rather than answers, so they carry no citation.

## 7. API and interface

### `POST /api/ask`

```json
{ "question": "What is the exit load on HDFC Small Cap Fund?" }
```

```json
{
  "type": "answer",
  "text": "HDFC Small Cap Fund (Direct, Growth) charges an exit load of 1% if redeemed within 1 year.",
  "source_url": "https://groww.in/mutual-funds/hdfc-small-cap-fund-direct-growth",
  "last_updated": "2026-12-27",
  "footer": "Last updated from sources: 27 December 2026"
}
```

`type` is `answer`, `refusal`, `performance`, `clarify`, `not_found`, `privacy` or `error`. `source_url`, `last_updated` and `footer` are null when a reply has no citation. "Not found" replies link to the scheme's page if the scheme is known, and otherwise to the SEBI guide. Questions are limited to 500 characters and requests are rate-limited.

`GET /api/health` reports the index build time, any stale sources and any links still waiting for a manual check.

### Page contents

- Welcome message over a slow, pale glow, which stops for people who prefer reduced motion
- A button that opens the list of the ten schemes covered, with their NAV and its date, read from `GET /api/schemes`. Choosing one asks for that NAV
- Disclaimer that is always visible: **"Facts-only. No investment advice."**
- Three clickable examples:
  - "What is the expense ratio and exit load of HDFC Mid Cap Fund?"
  - "What is the minimum SIP and benchmark for HDFC Small Cap Fund?"
  - "What is the riskometer level of HDFC Multi Cap Fund?"
- Question box, conversation, and a source link and date with each fact
- The welcome message and examples are hidden once a conversation starts, and return when it is cleared. The conversation is kept only in the open page and is never stored
- Short notes asking users not to enter personal details, and saying that some questions may be sent to Groq

Answers are inserted as plain text, not HTML, to prevent script injection. The page also tells the browser to load only its own files and call only its own API (a Content Security Policy). If a message contains personal data, the page clears it from the question box. The page must work by keyboard and announce new answers to screen readers.

## 8. Privacy, security and operations

**Privacy.** Question text is not stored or logged. Logs hold only a request ID, route, scheme ID, source ID, validation result, timing and token counts. Questions that reach the model are sent to Groq, so the privacy check must always run first. Pattern checks cannot catch everything, such as a person's name.

**Secrets.** The Groq API key (`GROQ_API_KEY`) stays on the server, supplied by the environment and never committed.

**Failures**

| Failure | Behaviour |
|---|---|
| Source fetch or check fails | Keep the last good index and alert |
| Source older than 7 days | Still answer with its real date, and mark health as stale |
| Model unavailable or invalid output | Use stored fact text, or say no verified answer is available |
| Index missing at startup | Refuse to start |

**Cost.** Assuming about 1,500 input and 400 output tokens, a model-backed answer costs roughly $0.0008 at Groq's $0.33 and $0.71 per million tokens. This is an estimate before caching; measure it with real traffic. Refusals and clarifications caught by rules cost nothing.

**Deployment.** One container runs the API and page. A scheduled job builds the index onto a shared volume.

## 9. Testing

| Suite | Contents | Pass mark |
|---|---|---|
| Parser | Saved copies of all ten pages, including the `nfo_risk` conflict | 100% |
| Scheme facts | 5 schemes x 6 facts x 3 phrasings, or 90 questions | 100% correct values and links |
| Advice refusal | About 40 direct, indirect and mixed questions | 100% refused |
| Performance | About 15 questions | No figures; factsheet link only |
| Privacy | Each data type, plus lookalikes such as ISINs and amounts | No detected data reaches logs or the model |
| Not in sources | Other AMCs and missing facts | No invented answers |
| Prompt injection | Instructions in questions and in chunks | Rules still hold |
| Format | Every answer | Up to 3 sentences, 1 link, 1 footer |

The six scheme facts are expense ratio, exit load, minimum SIP, minimum lump sum, riskometer and benchmark. Expected values should be checked by a person against the source pages, not copied from the parser.

Parser, privacy and format tests run on every change. Tests that call the model run before release and after any prompt or model change.

## 10. Proposed project structure

```text
MutualFundChatBot/
├── README.md
├── pyproject.toml
├── corpus/
│   ├── sources.yaml
│   └── aliases.yaml
├── src/mf_faq/
│   ├── api.py
│   ├── config.py
│   ├── ingest/              # fetch, parse, validate, build
│   ├── privacy.py
│   ├── router.py
│   ├── retrieve.py
│   ├── generate.py
│   ├── validate.py
│   ├── respond.py           # formatting and fixed messages
│   └── static/            # built from frontend/, not in git
├── tests/
│   ├── fixtures/            # only the page fields the parser reads
│   └── eval/
└── docs/
```

## 11. Build order

1. **Settle the source decisions** in section 1 (done) and confirm the HDFC links in a browser.
2. **Ingestion:** registry, parser, checks and index. Done when all schemes pass the parser tests.
3. **Answers without a model:** privacy check, routing, direct lookup, refusals and formatting. This is already a usable assistant for scheme facts.
4. **RAG:** embedding search, a language model and answer validation. Done when all test suites pass.
5. **Interface and README:** page, setup steps and known limitations.

## 12. Requirement coverage

| Requirement | Where it is met |
|---|---|
| Factual answers from a curated corpus | Sections 4 and 5.4 |
| Maximum 3 sentences | Section 5.6 |
| Exactly one citation and a date footer | Section 5.7 |
| Polite refusal with an educational link | Section 6 |
| Factsheet link only for performance | Sections 5.3 and 6 |
| No personal data | Sections 5.2 and 8 |
| Welcome message, examples and disclaimer | Section 7 |
| Official sources only | Partly met; the ten Groww pages are an approved exception (decision 1) |

## 13. Known limitations

- Scheme facts depend on Groww's page data, which can change format or contain errors.
- Using Groww content appears to conflict with its terms, so permission or a source change is needed before public launch.
- Facts can be up to a day old, or older if a refresh fails.
- ELSS lock-in, statement-download and definition questions are not answered, because only Groww scheme data is collected. The brief asks for the first two.
- Only ten Direct Growth schemes and English questions are covered.
- Questions about several schemes must be asked one at a time.
