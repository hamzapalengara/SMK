"""
Fetch market/index OHLCV data into market_index_ohlcv.

Initial source is yfinance. This provides a practical market-context base layer
until an official NSE index OHLCV ingestion path is added.
"""

from pathlib import Path
import argparse
import sys
from datetime import datetime
from typing import Dict, Iterable, List


for parent in Path(__file__).resolve().parents:
    if (parent / "core").exists():
        sys.path.insert(0, str(parent))
        break

import pandas as pd
import yfinance as yf

from core.db import execute_many
from core.logging import get_logger
from core.run_tracking import track_data_load


log = get_logger(__name__)


DEFAULT_INDEX_TICKERS: Dict[str, str] = {
    "NIFTY_50": "^NSEI",
    "NIFTY_BANK": "^NSEBANK",
    "NIFTY_IT": "^CNXIT",
    "NIFTY_AUTO": "^CNXAUTO",
    "NIFTY_PHARMA": "^CNXPHARMA",
    "NIFTY_METAL": "^CNXMETAL",
    "NIFTY_FMCG": "^CNXFMCG",
    "NIFTY_REALTY": "^CNXREALTY",
    "NIFTY_ENERGY": "^CNXENERGY",
}


UPSERT_SQL = """
INSERT INTO market_index_ohlcv (
    index_symbol, timeframe, dt, trade_date,
    open_price, high_price, low_price, close_price,
    volume, turnover, source
) VALUES (
    %(index_symbol)s, %(timeframe)s, %(dt)s, %(trade_date)s,
    %(open_price)s, %(high_price)s, %(low_price)s, %(close_price)s,
    %(volume)s, %(turnover)s, %(source)s
)
ON DUPLICATE KEY UPDATE
    open_price = VALUES(open_price),
    high_price = VALUES(high_price),
    low_price = VALUES(low_price),
    close_price = VALUES(close_price),
    volume = VALUES(volume),
    turnover = VALUES(turnover),
    source = VALUES(source),
    inserted_at = CURRENT_TIMESTAMP;
"""


def _timeframe_for_interval(interval: str) -> str:
    if interval == "1d":
        return "1d"
    if interval == "5m":
        return "5m"
    return interval[:10]


def _period_for_mode(mode: str, interval: str) -> str:
    if mode == "backfill":
        return "5y" if interval == "1d" else "60d"
    if mode == "intraday":
        return "5d"
    return "30d" if interval == "1d" else "5d"


def _clean_number(value):
    if pd.isna(value):
        return None
    return float(value)


def _clean_volume(value):
    if pd.isna(value):
        return None
    return int(value)


def _normalize_timestamp(ts, interval: str) -> datetime:
    dt = pd.Timestamp(ts)
    if interval != "1d":
        if dt.tzinfo is None:
            dt = dt.tz_localize("UTC").tz_convert("Asia/Kolkata")
        else:
            dt = dt.tz_convert("Asia/Kolkata")
    return dt.to_pydatetime().replace(tzinfo=None)


def fetch_index_records(
    index_symbol: str,
    ticker: str,
    interval: str,
    period: str,
) -> List[dict]:
    log.info("Fetching %s (%s), interval=%s period=%s", index_symbol, ticker, interval, period)
    df = yf.download(
        ticker,
        period=period,
        interval=interval,
        auto_adjust=False,
        progress=False,
        threads=False,
    )

    if df is None or df.empty:
        log.warning("No data returned for %s (%s).", index_symbol, ticker)
        return []

    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)

    records = []
    timeframe = _timeframe_for_interval(interval)
    for ts, row in df.iterrows():
        close = row.get("Close")
        if pd.isna(close):
            continue
        dt = _normalize_timestamp(ts, interval)
        records.append(
            {
                "index_symbol": index_symbol,
                "timeframe": timeframe,
                "dt": dt.strftime("%Y-%m-%d %H:%M:%S"),
                "trade_date": dt.date(),
                "open_price": _clean_number(row.get("Open")),
                "high_price": _clean_number(row.get("High")),
                "low_price": _clean_number(row.get("Low")),
                "close_price": _clean_number(close),
                "volume": _clean_volume(row.get("Volume")),
                "turnover": None,
                "source": "yfinance",
            }
        )
    log.info("%s: %d bars prepared.", index_symbol, len(records))
    return records


def run_fetch(index_map: Dict[str, str], interval: str, period: str, dry_run: bool) -> tuple[int, int]:
    all_records: List[dict] = []
    for index_symbol, ticker in index_map.items():
        try:
            all_records.extend(fetch_index_records(index_symbol, ticker, interval, period))
        except Exception as exc:
            log.warning("Failed %s (%s): %s", index_symbol, ticker, exc)

    if dry_run:
        log.info("DRY RUN: %d records prepared, no DB write.", len(all_records))
        return len(all_records), 0

    written = execute_many(UPSERT_SQL, all_records)
    log.info("Upserted %d market index rows.", written)
    return len(all_records), written


def parse_indexes(values: Iterable[str]) -> Dict[str, str]:
    if not values:
        return dict(DEFAULT_INDEX_TICKERS)

    selected: Dict[str, str] = {}
    for value in values:
        key = value.strip().upper()
        if key not in DEFAULT_INDEX_TICKERS:
            raise SystemExit(f"Unknown index '{value}'. Valid: {', '.join(DEFAULT_INDEX_TICKERS)}")
        selected[key] = DEFAULT_INDEX_TICKERS[key]
    return selected


def main() -> None:
    parser = argparse.ArgumentParser(description="Fetch market/index OHLCV into market_index_ohlcv.")
    parser.add_argument("--mode", choices=["daily", "intraday", "backfill"], default="daily")
    parser.add_argument("--interval", choices=["1d", "5m"], default=None)
    parser.add_argument("--period", default=None, help="Override yfinance period, e.g. 30d, 1y, 60d.")
    parser.add_argument("--index", action="append", default=[], help="Index key to fetch. Repeatable.")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    interval = args.interval or ("5m" if args.mode == "intraday" else "1d")
    period = args.period or _period_for_mode(args.mode, interval)
    index_map = parse_indexes(args.index)

    with track_data_load(
        pipeline_name="market_index_fetcher",
        source_name="yfinance",
        timeframe=_timeframe_for_interval(interval),
        metadata={"mode": args.mode, "period": period, "indexes": list(index_map.keys())},
    ) as run:
        fetched, written = run_fetch(index_map=index_map, interval=interval, period=period, dry_run=args.dry_run)
        # yfinance rows are upserted, so inserted vs updated is not known cheaply.
        run.set_counts(rows_fetched=fetched, rows_inserted=written)


if __name__ == "__main__":
    main()
