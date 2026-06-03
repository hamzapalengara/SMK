# Base Data Refresh Operations

This document defines where each base/support table gets data from, how often it should refresh, and which backend script should own it.

The objective is to keep the base layer reliable and strategy-independent.
Strategies should consume these tables, not fetch raw data themselves.

## Refresh Summary

| Table | Data Source | Owner Script | Cadence | Notes |
|---|---|---|---|---|
| `nse_bhav_data` | NSE daily bhavcopy archive | `backend/base/daily/nse_fetcher.py` | Trading days after market close | Existing. Run after NSE publishes daily file. |
| `intraday_ohlcv` | yfinance 5m `.NS` bars | `backend/base/intraday/nse_intraday_fetcher.py` | Every 15 min during market hours; daily after close | Existing. Keep `tf='5m'`. |
| `stock_master` | yfinance float shares; later official shareholding data | `backend/base/reference/nse_free_float_updater.py` | Weekly/monthly | Existing. Free-float does not need intraday refresh. |
| `nse_index_map` | NSE index constituent CSVs | `backend/base/reference/nse_index_fetcher.py` | Weekly/monthly | Existing. Index changes are infrequent; monthly is enough. |
| `stock_news` | RSS/yfinance news + Gemini summary | `backend/derived/news/nse_news_fetcher.py` now; later move under base/events | Every 30-60 min on trading days | Existing but should become event/news base input. |
| `data_load_runs` | Internal pipeline run metadata | Shared helper/wrapper | Every base script run | New. Track success/failure, rows, and metadata. |
| `trading_calendar` | NSE holiday/trading calendar; inferred from bhavcopy availability | New `backend/base/reference/trading_calendar_updater.py` | Daily + annual refresh | Needed for reliable backfills and missing-data checks. |
| `market_index_ohlcv` | yfinance index tickers; later official NSE index reports if practical | New `backend/base/reference/market_index_fetcher.py` | Daily after close + optional 15m during market | Needed for market context/regime. |
| `symbol_universe_membership` | NSE index CSVs + current `nse_index_map` | New extension to index fetcher | Weekly/monthly | Keeps history instead of only current mapping. |
| `corporate_announcements_raw` | NSE/BSE corporate announcements pages/API if available | New `backend/base/events/corporate_announcements_fetcher.py` | Every 15-30 min on trading days | Needed for AI event intelligence. |
| `corporate_actions` | NSE/BSE corporate actions pages/files; later paid/official datasets if needed | New `backend/base/events/corporate_actions_fetcher.py` | Daily | Needed to avoid distorted price/volume comparisons. |
| `data_quality_checks` | Internal checks over base tables | New `backend/base/quality/run_quality_checks.py` | After each major refresh | Needed for confidence and diagnostics. |

## Data Sources

### NSE Bhavcopy

Used for `nse_bhav_data`.

Current source:

```text
https://archives.nseindia.com/products/content/sec_bhavdata_full_DDMMYYYY.csv
```

Refresh:

```text
Trading days after NSE publishes the file.
Current schedule target: around 19:00 IST.
```

### Intraday 5m Bars

Used for `intraday_ohlcv`.

Current source:

```text
yfinance ticker: SYMBOL.NS
interval: 5m
```

Refresh:

```text
Every 15 minutes during market hours.
Daily catch-up after market close.
```

Caveat:

yfinance can lag and occasionally miss symbols.
`data_quality_checks` should detect missing bars per symbol/time.

### Index and Sector Mapping

Used for `nse_index_map` and `symbol_universe_membership`.

Current NSE CSV sources:

```text
https://archives.nseindia.com/content/indices/ind_nifty50list.csv
https://archives.nseindia.com/content/indices/ind_niftynext50list.csv
https://archives.nseindia.com/content/indices/ind_niftymidcap150list.csv
https://archives.nseindia.com/content/indices/ind_niftysmallcap250list.csv
https://archives.nseindia.com/content/indices/ind_nifty500list.csv
```

Refresh:

```text
Weekly or monthly.
```

Current `nse_index_map` stores only current state.
`symbol_universe_membership` should store historical membership periods.

### Market and Sector Index OHLCV

Used for `market_index_ohlcv`.

Initial practical source:

```text
yfinance tickers:
^NSEI       Nifty 50
^NSEBANK    Bank Nifty
^CNXIT      Nifty IT
^CNXAUTO    Nifty Auto
^CNXPHARMA  Nifty Pharma
^CNXMETAL   Nifty Metal
```

Exact ticker availability should be validated in the fetcher.

Refresh:

```text
Daily after close for market context.
Optional intraday 5m refresh for live market context.
```

Fallback:

If yfinance index ticker is unavailable, calculate synthetic sector/index returns from constituents using `nse_bhav_data` and `intraday_ohlcv`.

### News and Event Data

Current `stock_news` sources:

```text
yfinance .news for stock-specific news
RSS feeds for market news
Gemini for summarization/sentiment
```

Future official event source:

```text
NSE corporate announcements
BSE corporate announcements
```

Refresh:

```text
Every 15-30 minutes on trading days.
```

Recommended separation:

- `corporate_announcements_raw`: official raw events.
- `stock_news`: market/media news.
- `event_intelligence`: AI-enriched interpretation later.

### Corporate Actions

Used for `corporate_actions`.

Potential sources:

```text
NSE corporate actions / corporate filings pages
BSE corporate actions pages
```

Refresh:

```text
Daily after market close.
```

Purpose:

Detect splits, bonuses, dividends, rights, symbol changes, and other actions that distort historical price/volume comparisons.

## Proposed Cron Schedule On Hostinger

Hostinger shell time was verified as UTC on 2026-06-03.
Use UTC times in hPanel Cron Jobs and keep IST here for market readability.

| Cadence | IST Target | UTC / Hostinger Time | hPanel Command | Purpose |
|---|---:|---:|---|---|
| Every 15 min, Mon-Fri | 09:15-15:45 | 03:45-10:15 | `/bin/bash /home/u159571437/nse_pipeline/run_intraday_if_market.sh` | Fetch 5m bars and current intraday derived scripts. |
| Mon-Fri | 18:55 | 13:25 | `/bin/bash /home/u159571437/nse_pipeline/run_daily_base_refresh.sh` | Daily bhavcopy load followed by daily market index OHLCV. |
| Mon-Fri, later | 19:00 | 13:30 | `/home/u159571437/nse_pipeline/venv/bin/python /home/u159571437/nse_pipeline/base/quality/run_quality_checks.py --scope daily` | Daily data completeness checks. |
| Mon-Fri, later | 19:05 | 13:35 | `/home/u159571437/nse_pipeline/venv/bin/python /home/u159571437/nse_pipeline/signals/runner.py --timeframe daily` | Later: run daily feature/strategy pipeline. |
| Every 30-60 min, Mon-Fri, later | Trading hours | Trading hours UTC | `/home/u159571437/nse_pipeline/venv/bin/python /home/u159571437/nse_pipeline/base/events/corporate_announcements_fetcher.py` | Official company announcements. |
| Every 30-60 min, Mon-Fri | Trading hours | Trading hours UTC | `/home/u159571437/nse_pipeline/venv/bin/python /home/u159571437/nse_pipeline/nse_news_fetcher.py` | Market/media news. |
| Mon-Fri, later | 20:00 | 14:30 | `/home/u159571437/nse_pipeline/venv/bin/python /home/u159571437/nse_pipeline/base/events/corporate_actions_fetcher.py` | Corporate action refresh. |
| Weekly Sunday | 08:30 | 03:00 | `/home/u159571437/nse_pipeline/venv/bin/python /home/u159571437/nse_pipeline/nse_index_fetcher.py` | Refresh index/sector universe. |
| Weekly Sunday | 08:45 | 03:15 | `/home/u159571437/nse_pipeline/venv/bin/python /home/u159571437/nse_pipeline/nse_free_float_updater.py` | Refresh free float from available source. |

Manual safe test before enabling the daily hPanel cron:

```text
cd /home/u159571437/nse_pipeline
./run_daily_base_refresh.sh --dry-run
```

## Implementation Order

1. Add shared `data_load_runs` helper.
2. Add `market_index_fetcher.py`.
3. Add basic `trading_calendar_updater.py`.
4. Add `run_quality_checks.py`.
5. Add official `corporate_announcements_fetcher.py`.
6. Add `corporate_actions_fetcher.py`.
7. Extend existing fetchers to write `data_load_runs`.
8. Wire cron only after scripts are tested manually.

## Data Load Run Tracking

Every base script should record:

```text
run_id
pipeline_name
layer_name
source_name
timeframe
target_date
started_at
finished_at
status
rows_fetched
rows_inserted
rows_updated
error_message
metadata_json
```

This makes the app able to show:

```text
Daily data loaded: yes/no
Intraday bars current: yes/no
Announcements current: yes/no
Quality checks passed: yes/no
```

## Minimum Base Layer Before Strategy MVP

Required before first daily strategy MVP:

- `nse_bhav_data`
- `stock_master`
- `nse_index_map`
- `data_load_runs`
- `data_quality_checks`

Strongly recommended:

- `market_index_ohlcv`
- `trading_calendar`

Can follow after first MVP:

- `corporate_announcements_raw`
- `corporate_actions`
- `symbol_universe_membership`
