# Base Layer Inventory

This document separates current base data from missing base support tables.
Base data means raw or reference data that strategies can reuse.
It does not include derived signal outputs.

## Existing Base Data

| Table | Source / Script | Status | Use |
|---|---|---|---|
| `nse_bhav_data` | `backend/base/daily/nse_fetcher.py` | Existing | Daily OHLCV, delivery quantity, delivery %, turnover, trades. Core source for swing strategies. |
| `intraday_ohlcv` | `backend/base/intraday/nse_intraday_fetcher.py` | Existing | 5-minute OHLCV bars. Core source for intraday strategies. |
| `stock_master` | `scripts/setup_db.py`, `backend/base/reference/nse_free_float_updater.py` | Existing | Company name and free float. Required for institutional/float absorption features. |
| `nse_index_map` | `backend/base/reference/nse_index_fetcher.py` | Existing | Current index bucket and sector. Required for sector/relative strength features. |
| `stock_news` | `backend/derived/news/nse_news_fetcher.py` | Existing, but should be treated as event/news base input going forward | News summaries and sentiment. Useful but not enough for official event intelligence. |

## Gaps In Base Data

| Gap | Why It Matters | Added Table |
|---|---|---|
| Ingestion observability | We need to know whether daily/intraday/event loads ran and whether they were complete. | `data_load_runs` |
| Trading-day calendar | Strategies and backfills need reliable trading dates, holiday handling, and data availability status. | `trading_calendar` |
| Market/index OHLCV | Market context needs Nifty/Bank Nifty/sector index trend, volatility, breadth, and regime data. | `market_index_ohlcv` |
| Historical universe membership | `nse_index_map` stores current membership only; research needs historical universe changes. | `symbol_universe_membership` |
| Official raw announcements | AI/event strategies need raw official company events, not only summarized news. | `corporate_announcements_raw` |
| Corporate actions | Splits, bonuses, dividends, and symbol events can distort price/volume comparisons. | `corporate_actions` |
| Data-quality checks | Feature/strategy confidence should know if source data is missing, stale, or abnormal. | `data_quality_checks` |

## Migration

New base support tables are defined in:

```text
scripts/migrations/002_create_base_support_tables.sql
```

This migration does not change existing ingestion logic by itself.
It creates durable tables that future base fetchers and quality checks can populate.

## Enough For MVP?

For the first MVP daily strategies, the existing base data is enough:

- Institutional Activity Composite
- Stealth Accumulation Before Breakout
- Volatility Compression + Institutional Build-Up
- Distribution Warning

For context-aware and AI/event-driven strategies, the new support tables are needed:

- Market Context Engine
- Sector Leader Rotation with index context
- Positive Event Confirmation
- News/Event Underreaction
- Delivery Absorption After Bad News
- Result-Day AI + Quant Quality

## Recommended Build Order

1. Apply `001_create_signal_platform_tables.sql`.
2. Apply `002_create_base_support_tables.sql`.
3. Add lightweight writers for `data_load_runs`.
4. Add or update fetchers for `market_index_ohlcv`.
5. Add official corporate announcement ingestion.
6. Add corporate action ingestion.
7. Add data quality checks.
8. Then build daily feature modules.
