"""
nse_intraday_fetcher.py
───────────────────────
Fetches intraday OHLCV data for NSE stocks using yfinance and stores it in
the intraday_ohlcv MySQL table.

DATA SOURCE: yfinance (verified to match NSE bhavcopy exactly for daily data)
  - 5-minute bars: proper aggregated OHLCV, not snapshots
  - Lookback: ~56 days (8 weekly chunks of 7 days each)
  - Requests chunked in 7-day windows to stay within yfinance limits

WHAT IS STORED:
  tf='5m'  — raw 5-minute bars (only timeframe; signals and all queries use 5m)

PRE-OPEN BAR HANDLING:
  The 09:15 bar is the NSE pre-open IEP (Indicative Equilibrium Price) —
  a single price tick with volume=0 and no range. It is excluded.
  Real trading starts at 09:20. The first real 5m bar is 09:20.
  The first real 15m bar (aggregated from 09:20+09:25+09:30) is labelled 09:20.

MODES:
  --mode backfill   Fetch ~56 days of 5m data for all symbols (run once)
  --mode daily      Fetch today's 5m bars (cron during/after market hours)
  --mode both       Run backfill then daily (default)

SCOPE:
  --scope n500      All Nifty 500 stocks from nse_index_map (~500 stocks)
  --scope signals   Signal-active stocks only from stock_signals (~40-100)

Usage:
    python3 nse_intraday_fetcher.py --mode backfill --scope n500
    python3 nse_intraday_fetcher.py --mode daily --scope n500
    python3 nse_intraday_fetcher.py --dry-run

Cron (daily, after market close):
    45 10 * * 1-5  cd /home/u159571437/nse_pipeline && source venv/bin/activate && python3 nse_intraday_fetcher.py --mode daily --scope n500 >> nse_intraday.log 2>&1
"""

import argparse
import logging
import os
import sys
import time
from datetime import datetime, timedelta

import mysql.connector
import pandas as pd
import yfinance as yf
from dotenv import load_dotenv

# Suppress yfinance's misleading "possibly delisted" noise on stderr
import logging as _logging
_logging.getLogger("yfinance").setLevel(_logging.CRITICAL)

# ── Logging ───────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler("nse_intraday.log", encoding="utf-8"),
    ],
)
log = logging.getLogger(__name__)

# ── Config ────────────────────────────────────────────────────────────────────
IST_OPEN       = "09:20"   # Exclude 09:15 pre-open IEP bar — real trading from 09:20
IST_CLOSE      = "15:30"

BACKFILL_WEEKS = 8         # ~56 days — max reliable lookback for yfinance 5m
CHUNK_DAYS     = 6         # fetch in 6-day windows (safe under 7-day yfinance limit)
BATCH_SIZE     = 20        # symbols per yfinance batch download
SLEEP_SECS     = 2         # polite delay between batches
KEEP_DAYS_5M   = 65        # retention for 5m bars

# ── DDL ───────────────────────────────────────────────────────────────────────
CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS intraday_ohlcv (
    symbol  VARCHAR(20)    NOT NULL,
    tf      VARCHAR(5)     NOT NULL,
    dt      DATETIME       NOT NULL,
    open    DECIMAL(14,4),
    high    DECIMAL(14,4),
    low     DECIMAL(14,4),
    close   DECIMAL(14,4),
    volume  BIGINT,
    PRIMARY KEY (symbol, tf, dt),
    INDEX idx_dt (dt DESC),
    INDEX idx_symbol_tf (symbol, tf)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
"""

UPSERT_SQL = """
INSERT INTO intraday_ohlcv (symbol, tf, dt, open, high, low, close, volume)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
ON DUPLICATE KEY UPDATE
    open   = VALUES(open),
    high   = VALUES(high),
    low    = VALUES(low),
    close  = VALUES(close),
    volume = VALUES(volume)
"""

# ── DB ────────────────────────────────────────────────────────────────────────
def get_conn():
    return mysql.connector.connect(
        host=os.environ["DB_HOST"],
        port=int(os.environ.get("DB_PORT", 3306)),
        database=os.environ["DB_NAME"],
        user=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
        connection_timeout=30,
        charset="utf8mb4",
        autocommit=False,
    )


def ensure_table(conn):
    cursor = conn.cursor()
    cursor.execute(CREATE_TABLE_SQL)
    conn.commit()
    cursor.close()


# ── Symbol list ───────────────────────────────────────────────────────────────
def get_symbols(conn, scope: str) -> list:
    cursor = conn.cursor()
    try:
        if scope == "signals":
            cursor.execute("""
                SELECT symbol FROM stock_signals
                WHERE trade_date = (SELECT MAX(trade_date) FROM stock_signals)
                  AND signal_active = 1
                  AND symbol NOT LIKE '%ETF%'
                  AND symbol NOT LIKE '%BEES%'
                  AND symbol NOT LIKE 'SETF%'
                ORDER BY symbol
            """)
            rows = cursor.fetchall()
            if rows:
                log.info("Scope signals: %d signal-active symbols.", len(rows))
                return [r[0] for r in rows]
            log.warning("No signal-active symbols found, falling back to n500.")

        # n500 (default + fallback)
        cursor.execute("""
            SELECT symbol FROM nse_index_map
            WHERE symbol NOT LIKE '%ETF%'
              AND symbol NOT LIKE '%BEES%'
              AND symbol NOT LIKE 'SETF%'
            ORDER BY symbol
        """)
        rows = cursor.fetchall()
        log.info("Scope n500: %d symbols from nse_index_map.", len(rows))
        return [r[0] for r in rows]
    finally:
        cursor.close()


# ── Latest stored dt per symbol ───────────────────────────────────────────────
def get_latest_dts(conn, symbols: list, tf: str) -> dict:
    if not symbols:
        return {}
    cursor = conn.cursor()
    fmt = ",".join(["%s"] * len(symbols))
    cursor.execute(
        f"SELECT symbol, MAX(dt) FROM intraday_ohlcv WHERE tf=%s AND symbol IN ({fmt}) GROUP BY symbol",
        [tf] + symbols,
    )
    result = {row[0]: row[1] for row in cursor.fetchall()}
    cursor.close()
    return result


# ── yfinance fetch ────────────────────────────────────────────────────────────
def yf_symbol(nse_sym: str) -> str:
    return f"{nse_sym}.NS"


def fetch_5m_chunk(symbols: list, start: str, end: str) -> pd.DataFrame:
    """
    Download 5m OHLCV for a batch of symbols for a date range.
    start/end: 'YYYY-MM-DD' strings.
    Returns multi-symbol DataFrame (MultiIndex columns) or empty.
    """
    tickers = " ".join(yf_symbol(s) for s in symbols)
    try:
        df = yf.download(
            tickers,
            start=start,
            end=end,
            interval="5m",
            auto_adjust=True,
            progress=False,
            group_by="ticker",
            threads=True,
        )
        return df
    except Exception as exc:
        log.error("yfinance download failed (%s to %s): %s", start, end, exc)
        return pd.DataFrame()


def extract_5m_bars(df: pd.DataFrame, symbol: str) -> pd.DataFrame:
    """
    Extract clean 5m market-hours bars for one symbol from a batch download.
    - Converts to IST
    - Filters 09:20–15:30 (excludes pre-open 09:15 IEP bar)
    - Drops bars with volume=0 AND open=high=low=close (snapshot artifacts)
    Returns DataFrame with columns: dt, open, high, low, close, volume
    """
    yf_sym = yf_symbol(symbol)

    if isinstance(df.columns, pd.MultiIndex):
        if yf_sym not in df.columns.get_level_values(0):
            return pd.DataFrame()
        sub = df[yf_sym].copy()
    else:
        sub = df.copy()

    if sub is None or sub.empty:
        return pd.DataFrame()

    # Rename columns to lowercase
    sub.columns = [c.lower() for c in sub.columns]

    # Convert to IST
    if sub.index.tz is None:
        sub.index = sub.index.tz_localize("UTC").tz_convert("Asia/Kolkata")
    else:
        sub.index = sub.index.tz_convert("Asia/Kolkata")

    # Market hours only — excludes 09:15 pre-open bar
    sub = sub.between_time(IST_OPEN, IST_CLOSE)
    sub = sub.dropna(subset=["close"])

    # Drop flat zero-volume bars (snapshot artifacts from broken data sources)
    is_flat = (sub["open"] == sub["high"]) & (sub["high"] == sub["low"]) & (sub["volume"] == 0)
    dropped = is_flat.sum()
    if dropped > 0:
        log.debug("  %s: dropped %d flat/zero-vol bars", symbol, dropped)
        sub = sub[~is_flat]

    if sub.empty:
        return pd.DataFrame()

    sub = sub.reset_index()
    sub = sub.rename(columns={"Datetime": "dt", "index": "dt",
                               "open": "open", "high": "high",
                               "low": "low", "close": "close", "volume": "volume"})
    # Handle timezone-aware index after reset
    dt_col = sub.columns[0]
    sub = sub.rename(columns={dt_col: "dt"})
    sub["dt"] = pd.to_datetime(sub["dt"]).dt.tz_localize(None)  # strip tz for MySQL

    return sub[["dt", "open", "high", "low", "close", "volume"]]


# ── Upsert ────────────────────────────────────────────────────────────────────
def upsert_bars(conn, symbol: str, tf: str, bars_df: pd.DataFrame, dry_run: bool) -> int:
    if bars_df.empty or dry_run:
        return 0
    rows = []
    for _, row in bars_df.iterrows():
        rows.append((
            symbol,
            tf,
            row["dt"].strftime("%Y-%m-%d %H:%M:%S") if hasattr(row["dt"], "strftime") else str(row["dt"])[:19],
            round(float(row["open"]),  4) if pd.notna(row["open"])   else None,
            round(float(row["high"]),  4) if pd.notna(row["high"])   else None,
            round(float(row["low"]),   4) if pd.notna(row["low"])    else None,
            round(float(row["close"]), 4) if pd.notna(row["close"])  else None,
            int(row["volume"])             if pd.notna(row["volume"]) else None,
        ))
    if rows:
        cursor = conn.cursor()
        try:
            try:
                conn.ping(reconnect=True, attempts=3, delay=2)
            except mysql.connector.Error:
                log.warning("MySQL ping failed before %s upsert; reconnecting.", symbol)
                conn.reconnect(attempts=3, delay=2)

            cursor.executemany(UPSERT_SQL, rows)
            conn.commit()
        except mysql.connector.Error as exc:
            conn.rollback()
            if getattr(exc, "errno", None) in (2006, 2013, 2055):
                log.warning("MySQL connection dropped during %s upsert; retrying once.", symbol)
                cursor.close()
                conn.reconnect(attempts=3, delay=2)
                cursor = conn.cursor()
                cursor.executemany(UPSERT_SQL, rows)
                conn.commit()
            else:
                raise
        finally:
            cursor.close()
    return len(rows)


# ── Cleanup ───────────────────────────────────────────────────────────────────
def cleanup_old_rows(conn, tf: str, keep_days: int, dry_run: bool):
    if dry_run:
        return
    cursor = conn.cursor()
    cursor.execute(
        "DELETE FROM intraday_ohlcv WHERE tf = %s AND dt < DATE_SUB(NOW(), INTERVAL %s DAY)",
        (tf, keep_days),
    )
    deleted = cursor.rowcount
    conn.commit()
    cursor.close()
    if deleted:
        log.info("Cleanup [%s]: removed %d rows older than %d days.", tf, deleted, keep_days)


# ── Core fetch+store pass ──────────────────────────────────────────────────────
def run_fetch(conn, symbols: list, date_chunks: list, dry_run: bool):
    """
    For each (start, end) chunk in date_chunks:
      - Batch-download 5m bars for all symbols
      - Extract, clean, upsert 5m bars
    """
    ensure_table(conn)

    total_5m = 0
    skipped  = 0

    for chunk_start, chunk_end in date_chunks:
        log.info("── Chunk %s to %s ──────────────────────────────", chunk_start, chunk_end)

        for i in range(0, len(symbols), BATCH_SIZE):
            batch = symbols[i: i + BATCH_SIZE]
            log.info("  Batch %d/%d (%d symbols): %s … %s",
                     i // BATCH_SIZE + 1,
                     (len(symbols) + BATCH_SIZE - 1) // BATCH_SIZE,
                     len(batch), batch[0], batch[-1])

            df = fetch_5m_chunk(batch, chunk_start, chunk_end)
            if df is None or df.empty:
                log.warning("  No data returned for this batch.")
                skipped += len(batch)
                continue

            for sym in batch:
                bars_5m = extract_5m_bars(df, sym)
                if bars_5m.empty:
                    log.debug("  %s: no usable 5m bars.", sym)
                    skipped += 1
                    continue

                # Upsert 5m
                n5 = upsert_bars(conn, sym, "5m", bars_5m, dry_run)
                total_5m += n5

                if n5 > 0:
                    log.info("  %s: +%d 5m bars", sym, n5)

            if i + BATCH_SIZE < len(symbols):
                time.sleep(SLEEP_SECS)

    log.info("Done. 5m bars: %d  |  Skipped: %d", total_5m, skipped)


# ── Date chunk builders ───────────────────────────────────────────────────────
def backfill_chunks() -> list:
    """
    Build ~56 days of weekly chunks going backwards from today.
    yfinance 5m limit: requests must be within last 60 days, max 7 days per request.
    We use 6-day chunks to stay safely under the limit.
    """
    chunks = []
    end = datetime.today().date()
    for _ in range(BACKFILL_WEEKS):
        start = end - timedelta(days=CHUNK_DAYS)
        chunks.append((start.strftime("%Y-%m-%d"), end.strftime("%Y-%m-%d")))
        end = start
    chunks.reverse()  # chronological order
    log.info("Backfill: %d chunks covering %s to %s",
             len(chunks), chunks[0][0], chunks[-1][1])
    return chunks


def daily_chunks() -> list:
    """
    Single chunk covering the last 7 calendar days.
    7 days ensures we always capture the most recent trading days even
    across long weekends and market holidays (e.g. Mahavir Jayanti, Diwali).
    """
    end   = (datetime.today() + timedelta(days=1)).date()
    start = datetime.today().date() - timedelta(days=7)
    return [(start.strftime("%Y-%m-%d"), end.strftime("%Y-%m-%d"))]


def intraday_chunks() -> list:
    """
    Single chunk covering only today.
    Used during market hours — historical data is already in DB,
    we only need the latest bars for today's signal computation.
    """
    today = datetime.today().date()
    end   = (today + timedelta(days=1)).strftime("%Y-%m-%d")
    start = today.strftime("%Y-%m-%d")
    return [(start, end)]


# ── Main ──────────────────────────────────────────────────────────────────────
def main():
    load_dotenv()

    parser = argparse.ArgumentParser(description="NSE Intraday Fetcher (yfinance 5m)")
    parser.add_argument("--mode",  choices=["backfill", "daily", "intraday", "both"], default="intraday",
                        help="backfill=~56 days history, daily=last 7 days, intraday=today only (fast), both=backfill+daily")
    parser.add_argument("--scope", choices=["signals", "n500"], default="n500",
                        help="n500=all Nifty 500 (default), signals=signal-active only")
    parser.add_argument("--dry-run", action="store_true",
                        help="Fetch and process but do not write to DB")
    args = parser.parse_args()

    log.info("=" * 60)
    log.info("NSE Intraday Fetcher  mode=%s  scope=%s  dry_run=%s",
             args.mode, args.scope, args.dry_run)
    log.info("Source: yfinance 5m (verified against NSE bhavcopy)")
    log.info("Storing: tf=5m only")
    log.info("Pre-open bar (09:15 IEP) excluded — real bars from 09:20")
    log.info("=" * 60)

    conn = get_conn()
    ensure_table(conn)

    symbols = get_symbols(conn, args.scope)
    if not symbols:
        log.error("No symbols found. Aborting.")
        conn.close()
        sys.exit(1)

    if args.mode in ("backfill", "both"):
        log.info("── BACKFILL MODE: ~%d days of 5m data for %d symbols ──",
                 BACKFILL_WEEKS * CHUNK_DAYS, len(symbols))
        chunks = backfill_chunks()
        run_fetch(conn, symbols, chunks, args.dry_run)
        cleanup_old_rows(conn, "5m", KEEP_DAYS_5M, dry_run=args.dry_run)

    if args.mode == "intraday":
        log.info("── INTRADAY MODE: today only for %d symbols ──", len(symbols))
        chunks = intraday_chunks()
        run_fetch(conn, symbols, chunks, args.dry_run)

    if args.mode in ("daily", "both"):
        log.info("── DAILY MODE: last 7 days for %d symbols ──", len(symbols))
        chunks = daily_chunks()
        run_fetch(conn, symbols, chunks, args.dry_run)
        cleanup_old_rows(conn, "5m", KEEP_DAYS_5M, dry_run=args.dry_run)

    conn.close()
    log.info("All done.")


if __name__ == "__main__":
    main()
