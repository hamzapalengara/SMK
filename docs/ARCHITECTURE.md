# SMK Screener Architecture

This project separates durable market data ingestion from experimental signal logic.

## Layers

### Base Data Layer

Location: `backend/base/`

This layer owns data acquisition and reference metadata. It should stay stable even when strategy ideas change.

- `base/daily/`: NSE daily bhavcopy ingestion and historical backfill.
- `base/intraday/`: 5-minute OHLCV ingestion.
- `base/reference/`: symbol metadata, index buckets, sectors, and free-float updates.

### Derived Strategy Layer

Location: `backend/derived/`

This layer transforms base data into signals, scanners, or research outputs. Strategies can be replaced without disturbing ingestion.

- `derived/swing/`: delivery/volume swing signals and swing-intraday experiments.
- `derived/intraday/`: opening-range intraday breakout/breakdown experiments.
- `derived/news/`: market and stock news summarization.

### Diagnostics Layer

Location: `backend/diagnostics/`

This layer contains scripts used to inspect why strategies are or are not firing. These should be treated as research tooling.

### API Layer

Location: `api/`

PHP endpoints read database tables and expose JSON/CSV to the dashboard and external tools.

### Frontend Layer

Location: `webapp/`

Static Bootstrap/JavaScript dashboard. It should consume API responses and avoid owning strategy logic.

## Compatibility Entry Points

The top-level scripts under `backend/` are wrappers that preserve old command names:

- `backend/nse_fetcher.py`
- `backend/nse_signals.py`
- `backend/nse_intraday_fetcher.py`
- `backend/nse_intraday_signals.py`
- `backend/nse_swing_intraday.py`
- `backend/nse_news_fetcher.py`

These wrappers delegate to the layered files under `backend/base/` and `backend/derived/`.
This keeps existing cron commands and deployment habits working while the source tree becomes cleaner.

## Development Rule

Base data scripts should only fetch, clean, normalize, and store data.
Strategy scripts should only read base tables and write derived tables.
Frontend code should only render API data and user interactions.
