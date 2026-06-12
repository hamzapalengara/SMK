# News And Event Pipeline Design

This document defines how the project should collect, store, validate, and enrich news/events for strategy use.

Current finding on 2026-06-04:

- `news_refresh` is running reliably every 30 minutes.
- `stock_news` contains broad market news, but no stock-level rows in the recent live check.
- This is useful for market mood, but not enough for event-driven strategies.

## Objective

Build a source-aware event layer that can answer:

- What happened?
- Which symbols are affected?
- Is it official, media reported, or inferred?
- How fresh is it?
- Is it material enough to affect price?
- Is price/volume/delivery confirming or rejecting the event?

## Source Tiers

| Tier | Source Type | Examples | Cadence | Use In Signals |
|---|---|---|---|---|
| T0 | Official exchange filings | NSE corporate announcements, BSE corporate announcements | 1-2 min during market and event hours | Primary trigger source |
| T1 | Official company sources | Company IR pages, press releases, investor presentations | 15-30 min where available | Confirm/explain official events |
| T2 | Trusted market/media feeds | ET Markets, Moneycontrol, Reuters/paid APIs if added | 5-15 min | Context, early narrative, cross-check |
| T3 | Aggregators/fallbacks | Google News RSS, yfinance news | 15-30 min | Broad mood only unless corroborated |

Official source pages to track:

- NSE corporate announcements: `https://www.nseindia.com/companies-listing/corporate-filings-announcements`
- BSE corporates/announcements: `https://www.bseindia.com/corporates.html`
- SEBI corporate filings curation: `https://www.sebi.gov.in/curation/corporate_filings.html`

## Storage Decision

Use MySQL as the system of record for structured event metadata, workflow status, symbol links, AI outputs, and signal joins.

Do not store large PDFs/attachments as DB blobs. Store attachments on disk/object storage and keep paths/hashes in MySQL.

Recommended storage split:

| Data | Storage | Reason |
|---|---|---|
| Event metadata | MySQL | Fast filters by symbol/date/source/category, joins with strategy tables |
| Raw headline/body/text | MySQL `LONGTEXT` | Searchable enough at current scale, easy API access |
| Raw JSON payload | MySQL `LONGTEXT` JSON | Reproducibility and parser debugging |
| PDF/HTML attachments | File/object storage | Avoid bloating DB, preserve original filing |
| Extracted PDF text | MySQL `LONGTEXT` | AI enrichment and keyword search |
| Embeddings | Later vector DB or compact MySQL table | Only needed after semantic retrieval becomes important |

For the current Hostinger setup, MySQL plus filesystem storage is sufficient.
If data grows or semantic search becomes central, add a vector/search layer such as Qdrant/OpenSearch/Postgres+pgvector later.

## Proposed Tables

We already created `corporate_announcements_raw`.
Keep it for official exchange announcements and extend usage around it.

### `corporate_announcements_raw`

Official exchange/company announcements.

Important fields already present:

- `symbol`
- `announcement_dt`
- `trade_date`
- `source`
- `category`
- `headline`
- `body`
- `url`
- `attachment_url`
- `raw_payload_json`
- `content_hash`
- `fetched_at`

Recommended usage:

- `source`: `NSE`, `BSE`
- `category`: exchange-provided category where available
- `body`: extracted filing text or announcement body
- `raw_payload_json`: original row/API payload
- `content_hash`: stable dedupe hash from source + url + headline + attachment URL

### `market_news_raw`

Media/news/aggregator items, separate from official filings.

Suggested fields:

```text
id
source
source_tier
publisher
headline
body
url
published_at
fetched_at
raw_payload_json
content_hash
language
country
created_at
```

This keeps media news separate from official filings, so a strategy can treat them differently.

Implemented first source:

- Google News RSS stock-specific search using `stock_master.company_name` aliases.
- Raw rows are stored once in `market_news_raw`.
- Stock links are stored in `event_symbol_links` with `match_method='google_news_exact_alias'`.

### `event_symbol_links`

Maps events/news to symbols.

Suggested fields:

```text
event_source_table
event_id
symbol
company_name
match_method
confidence
is_primary
created_at
```

Examples of `match_method`:

- `exchange_symbol`
- `headline_exact`
- `company_alias`
- `ai_inferred`

### `event_intelligence`

AI and rule-based enrichment.

Suggested fields:

```text
event_source_table
event_id
symbol
event_type
sentiment
materiality_score
confidence_score
time_horizon
risk_flags_json
affected_drivers_json
summary_short
summary_detailed
model_name
model_version
processed_at
```

Examples of `event_type`:

- `results`
- `order_win`
- `capex`
- `fund_raise`
- `merger_acquisition`
- `management_change`
- `regulatory_action`
- `rating_action`
- `pledge`
- `insider_trade`
- `dividend_bonus_split`
- `litigation`
- `macro_geopolitical`
- `market_mood`

Implemented first enricher:

- `backend/base/events/event_ai_enricher.py`
- Uses Gemini when `GEMINI_API_KEY` is present.
- Falls back to deterministic rules if AI is unavailable.
- Stores `event_type`, `sentiment`, `materiality_score`, `confidence_score`, `time_horizon`, risk flags, drivers, and summaries.
- Scheduler currently runs this in rules mode because the live Gemini free-tier quota was exhausted during validation; switch the scheduler to `--mode auto` or `--mode ai` after quota/billing is arranged.

### `news_source_health`

Optional table, or continue using `data_quality_checks`.

Track:

- last successful fetch per source
- rows fetched
- rows inserted
- parse failures
- latest published timestamp
- source diversity
- stock-level coverage

## Pipeline Flow

1. Fetch raw source items.
2. Deduplicate by stable content hash.
3. Store raw metadata and raw payload.
4. Download attachment if available.
5. Extract text from PDFs/HTML asynchronously.
6. Link item to symbol(s).
7. Run AI enrichment.
8. Run source and coverage quality checks.
9. Expose normalized event feed to strategy layer and frontend.

## Cadence

| Job | Cadence | Notes |
|---|---|---|
| `nse_corporate_announcements_fetcher` | Every 1-2 min, 08:00-20:00 IST | Primary official event trigger |
| `bse_corporate_announcements_fetcher` | Every 1-2 min, 08:00-20:00 IST | Cross-check and BSE-only filings |
| `market_news_fetcher` | Every 5-15 min | Source-diverse market/media context |
| `event_text_extractor` | Every 5 min | PDF/HTML parsing queue |
| `event_ai_enricher` | Every 5 min | Materiality/sentiment/event type |
| `news_quality_checks` | Every 30 min | Coverage, freshness, source diversity |

## Strategy Usage Rules

Do not let broad RSS or yfinance news directly trigger a strategy.

Recommended confidence hierarchy:

1. Official filing + AI materiality + price/volume confirmation.
2. Trusted media + official confirmation pending + price/volume confirmation.
3. Aggregator-only news is context/risk flag, not a standalone signal trigger.

For event strategies:

- Require event freshness.
- Require symbol mapping confidence.
- Require materiality score.
- Require price/volume/delivery confirmation.
- Penalize conflicting sources or low confidence.

## Implementation Status

NSE and BSE official corporate announcements are implemented through `backend/base/events/corporate_announcements_fetcher.py`.
The scheduler polls official announcements every 5 minutes from 08:00-20:00 IST and stores official rows in `corporate_announcements_raw`.

Stock-specific media news is implemented through `backend/base/events/stock_news_fetcher.py`.
It queries Google News RSS by company aliases, stores raw articles in `market_news_raw`, and links them to symbols in `event_symbol_links`.

Derived event confirmation is implemented through `backend/derived/events/event_signal_features.py`.
It writes `event_signal_features`, combining event intelligence with source trust, freshness,
intraday reaction, volume expansion, relative strength where available, and valid delivery confirmation.

Event strategy candidate generation is implemented through `backend/derived/events/event_strategy_candidates.py`.
It writes selective event-driven rows into `signal_candidates` for N500 symbols, replacing stale recent
event candidates each run so the app sees the current event setup list.

Current next implementation step: add attachment text extraction/PDF parsing, then build the first
frontend event view using `?type=event_radar` and `?type=event_signals`.

Minimum first version:

- Poll latest official announcements. Implemented for NSE and BSE.
- Store into `corporate_announcements_raw`. Implemented for NSE and BSE.
- Deduplicate by hash. Implemented for NSE and BSE.
- Link symbol directly from official row. Implemented for NSE; BSE maps from BSE URL slug/scrip code.
- Write `data_load_runs`. Implemented.
- Add `data_quality_checks` for official-event freshness. Implemented.
- Fetch stock-specific media news. Implemented with Google News RSS.
- Store raw media news and symbol links. Implemented.

After that:

- Add attachment download and PDF/text extraction.
- Add AI enrichment into `event_intelligence`. Implemented.
- Add event confirmation features into `event_signal_features`. Implemented.
- Add event strategy candidates into `signal_candidates`. Implemented.
- Split current `stock_news` into display/derived output rather than raw source of truth.
