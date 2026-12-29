# Approved Sources

Phase 0 record for [implementation-plan.md](implementation-plan.md). Checked on 27 December 2026; five more Groww pages were checked and added on 28 December 2026. The live list is `corpus/sources.yaml`. A source not listed here must not be used.

**Status:** decisions are settled. Data is collected only from the ten Groww pages. One HDFC link still needs a browser check (see [Remaining checks](#remaining-checks)).

## Decisions

| Item | Decision | Decided by |
|---|---|---|
| 0.1 Groww as a source | Use and cite the five Groww pages in the brief, as an exception to its aggregator ban | Project owner |
| 0.2 Groww's terms | Reviewed; the project owner chose to proceed knowing the risk below | Project owner |
| 0.3 Factsheet link | HDFC's factsheet page, not a monthly PDF, so the link does not go out of date | Selected from research; browser check pending |
| 0.4 Statement steps | Not covered. Data from HDFC, CAMS and MFCentral is not used | Project owner |
| 0.5 ELSS | Not covered. SEBI data is not used and no ELSS scheme is added | Project owner |
| 0.6 Model | `openai/gpt-oss-120b` on Groq, in place of `claude-opus-5-6` | Project owner |
| 0.7 More schemes | Five more HDFC schemes, from their Groww pages, on 28 December 2026. This extends decision 0.1 beyond the brief | Project owner asked for five more sources; the schemes were selected from research |

## Groww terms-of-use risk

[Groww's terms](https://groww.in/pages/terms-and-conditions-groww), section IV, say users shall not "copy, reproduce, sell, redistribute, publish, reverse engineer, enter into a database, display" or otherwise exploit content from the platform. The stated exception covers downloading the platform for "personal, internal, non-commercial use".

This project stores Groww facts in a database and displays them, so it appears to conflict with that wording. `robots.txt` does not disallow the scheme pages, but that is not permission. No written permission from Groww is on record.

**Before any public or commercial launch**, get Groww's permission or legal advice, or switch to the fallback below.

## Sources

| ID | URL | Used for | Access | Checked |
|---|---|---|---|---|
| `groww-hdfc-mid-cap` | https://groww.in/mutual-funds/hdfc-mid-cap-fund-direct-growth | Six scheme facts | Automatic | Supports all six |
| `groww-hdfc-small-cap` | https://groww.in/mutual-funds/hdfc-small-cap-fund-direct-growth | Six scheme facts | Automatic | Supports all six |
| `groww-hdfc-large-cap` | https://groww.in/mutual-funds/hdfc-large-cap-fund-direct-growth | Six scheme facts | Automatic | Supports all six |
| `groww-hdfc-silver-fof` | https://groww.in/mutual-funds/hdfc-silver-etf-fof-direct-growth | Six scheme facts | Automatic | Supports all six |
| `groww-hdfc-multi-cap` | https://groww.in/mutual-funds/hdfc-multi-cap-fund-direct-growth | Six scheme facts | Automatic | Supports all six |
| `groww-hdfc-flexi-cap` | https://groww.in/mutual-funds/hdfc-equity-fund-direct-growth | Six scheme facts | Automatic | Supports all six |
| `groww-hdfc-large-mid-cap` | https://groww.in/mutual-funds/hdfc-large-mid-cap-fund-direct-growth | Six scheme facts | Automatic | Supports all six |
| `groww-hdfc-focused` | https://groww.in/mutual-funds/hdfc-focused-fund-direct-growth | Six scheme facts | Automatic | Supports all six |
| `groww-hdfc-value` | https://groww.in/mutual-funds/hdfc-value-fund-direct-plan-growth | Six scheme facts | Automatic | Supports all six |
| `groww-hdfc-balanced-advantage` | https://groww.in/mutual-funds/hdfc-balanced-advantage-fund-direct-growth | Six scheme facts | Automatic | Supports all six |
| `sebi-understanding-mf` | https://investor.sebi.gov.in/understanding_mf.html | Educational link in refusals | Link only | Page loads; content suitable |
| `hdfc-factsheet` | https://www.hdfcfund.com/mutual-funds/factsheets | Performance questions, link only | Link only | **Browser check pending** |

The six facts are expense ratio, exit load, minimum SIP, minimum lump sum, riskometer and benchmark.

**Restrictions**

- HDFC Gold ETF Fund of Fund was considered on 28 December 2026 and left out: its Groww page gives no minimum SIP or lump sum, which are required facts.
- Do not cite AMFI pages. [AMFI's terms](https://www.amfiindia.com/terms-of-use) limit authorised links to its home page. Its NAV file was used only to check ISINs; review those terms before automating that check.
- The HDFC factsheet page was found through search and returns HTTP 403 to scripts. Its contents have not been read directly.

**Effect on the brief:** the assistant cannot answer the ELSS lock-in or statement-download questions the brief lists. It will say that they are not in its sources.

## Fallback: HDFC factsheet PDF

If Groww cannot be used, HDFC's monthly PDF on `files.hdfcfund.com` is a tested alternative. The [October 2026 edition](https://files.hdfcfund.com/s3fs-public/2026-11/HDFC%20MF%20Factsheet%20-%2031st%20Oct%202026.pdf) downloaded normally and had text for all six facts. HDFC's own terms were not reviewed.

| Scheme | Factsheet, Direct (31 Oct 2026) | Groww total (24 Dec 2026) |
|---|---|---|
| Mid Cap | 0.70% | 0.73% |
| Small Cap | 0.77% | 0.78% |
| Large Cap | 0.99% | 1.00% |
| Multi Cap | 0.83% | 0.94% |
| Silver ETF FoF | 0.21% | 0.22% |

**These are not the same measure.** The factsheet figure is the base expense ratio plus levies on it, and excludes brokerage and transaction costs. The dates also differ. Never mix the two sources for one fact. Exit load, benchmark and riskometer agreed for all five schemes. The five schemes added on 28 December 2026 have not been compared.

## Remaining checks

Open the link in a normal browser, then replace "Browser check pending" above with your name and the date.

- [ ] `hdfc-factsheet` opens and lists monthly factsheets.
- [ ] Set `checked_on` for it in `corpus/sources.yaml`.
