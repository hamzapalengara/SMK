"""
nse_fetcher.py
──────────────
Downloads the NSE Equity Bhavcopy CSV for the most-recent available
trading day and upserts the records into the Hostinger MySQL table
nse_bhav_data.

Usage
─────
    python3 nse_fetcher.py                 # auto-detects latest trading day
    python3 nse_fetcher.py --date 28022026 # force a specific date (DDMMYYYY)
    python3 nse_fetcher.py --dry-run       # download & parse but don't write to DB

Compatible with Python 3.6+
"""

import argparse
import io
import logging
import os
import sys
from datetime import date, timedelta
from typing import Dict, List, Optional

import mysql.connector
import mysql.connector.errors
import pandas as pd
import requests
from dotenv import load_dotenv

# ─── Logging ──────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler("nse_fetcher.log", encoding="utf-8"),
    ],
)
log = logging.getLogger(__name__)

# ─── NSE archive URL template ─────────────────────────────────────────────────
NSE_URL_TEMPLATE = (
    "https://archives.nseindia.com/products/content/sec_bhavdata_full_{ddmmyyyy}.csv"
)

# Realistic browser headers to avoid NSE's bot block
REQUEST_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/122.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.nseindia.com/",
}

# ─── Column mapping: stripped CSV header → DB column ─────────────────────────
COLUMN_MAP = {
    "SYMBOL":        "symbol",
    "SERIES":        "series",
    "DATE1":         "trade_date",
    "PREV_CLOSE":    "prev_close",
    "OPEN_PRICE":    "open_price",
    "HIGH_PRICE":    "high_price",
    "LOW_PRICE":     "low_price",
    "LAST_PRICE":    "last_price",
    "CLOSE_PRICE":   "close_price",
    "AVG_PRICE":     "avg_price",
    "TTL_TRD_QNTY":  "ttl_trd_qty",
    "TURNOVER_LACS": "turnover_lacs",
    "NO_OF_TRADES":  "no_of_trades",
    "DELIV_QTY":     "deliv_qty",
    "DELIV_PER":     "deliv_per",
}

# ─── MySQL upsert SQL ─────────────────────────────────────────────────────────
# Uses INSERT ... ON DUPLICATE KEY UPDATE (MySQL's equivalent of upsert).
# The UNIQUE KEY on (symbol, series, trade_date) ensures deduplication.
INSERT_SQL = """
INSERT INTO nse_bhav_data (
    symbol, series, trade_date,
    prev_close, open_price, high_price, low_price,
    last_price, close_price, avg_price,
    ttl_trd_qty, turnover_lacs, no_of_trades,
    deliv_qty, deliv_per
) VALUES (
    %(symbol)s, %(series)s, %(trade_date)s,
    %(prev_close)s, %(open_price)s, %(high_price)s, %(low_price)s,
    %(last_price)s, %(close_price)s, %(avg_price)s,
    %(ttl_trd_qty)s, %(turnover_lacs)s, %(no_of_trades)s,
    %(deliv_qty)s, %(deliv_per)s
)
ON DUPLICATE KEY UPDATE
    prev_close    = VALUES(prev_close),
    open_price    = VALUES(open_price),
    high_price    = VALUES(high_price),
    low_price     = VALUES(low_price),
    last_price    = VALUES(last_price),
    close_price   = VALUES(close_price),
    avg_price     = VALUES(avg_price),
    ttl_trd_qty   = VALUES(ttl_trd_qty),
    turnover_lacs = VALUES(turnover_lacs),
    no_of_trades  = VALUES(no_of_trades),
    deliv_qty     = VALUES(deliv_qty),
    deliv_per     = VALUES(deliv_per),
    inserted_at   = CURRENT_TIMESTAMP;
"""

# ──────────────────────────────────────────────────────────────────────────────
# DB connection
# ──────────────────────────────────────────────────────────────────────────────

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


# ──────────────────────────────────────────────────────────────────────────────
# NSE fetch
# ──────────────────────────────────────────────────────────────────────────────

def build_url(for_date: date) -> str:
    return NSE_URL_TEMPLATE.format(ddmmyyyy=for_date.strftime("%d%m%Y"))


def fetch_csv(for_date: date) -> Optional[pd.DataFrame]:
    """Download the NSE bhavcopy CSV. Returns DataFrame or None on 404/error."""
    url = build_url(for_date)
    log.info("Fetching: %s", url)
    try:
        resp = requests.get(url, headers=REQUEST_HEADERS, timeout=30)
        if resp.status_code == 404:
            log.warning("File not found (404) for %s — market likely closed.", for_date)
            return None
        resp.raise_for_status()
    except requests.RequestException as exc:
        log.error("Network error: %s", exc)
        return None

    df = pd.read_csv(io.StringIO(resp.text))
    log.info("Downloaded %d rows for %s.", len(df), for_date)
    return df


# ──────────────────────────────────────────────────────────────────────────────
# Data cleaning
# ──────────────────────────────────────────────────────────────────────────────

def clean_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    """Normalise column names, coerce types, drop bad rows."""
    # Strip whitespace from headers (NSE CSV has leading spaces)
    df.columns = [c.strip() for c in df.columns]

    available = [c for c in COLUMN_MAP if c in df.columns]
    missing = [c for c in COLUMN_MAP if c not in df.columns]
    if missing:
        log.warning("Columns missing from CSV (will be NULL): %s", missing)

    df = df[available].copy()
    df.rename(columns={k: COLUMN_MAP[k] for k in available}, inplace=True)

    # Strip string whitespace
    for col in ("symbol", "series"):
        if col in df.columns:
            df[col] = df[col].str.strip()

    # trade_date → Python date object (MySQL DATE column)
    if "trade_date" in df.columns:
        df["trade_date"] = (
            pd.to_datetime(df["trade_date"], dayfirst=True, errors="coerce")
            .dt.date
        )

    # Float columns — NSE sometimes puts "-" for missing values
    for col in ("prev_close", "open_price", "high_price", "low_price",
                "last_price", "close_price", "avg_price",
                "turnover_lacs", "deliv_per"):
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    # Integer columns
    for col in ("ttl_trd_qty", "no_of_trades", "deliv_qty"):
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    # Drop rows that can't be sent to DB
    before = len(df)
    df.dropna(subset=["symbol", "trade_date"], inplace=True)
    dropped = before - len(df)
    if dropped:
        log.warning("Dropped %d rows with null symbol/date.", dropped)

    log.info("Clean DataFrame: %d rows × %d columns.", len(df), len(df.columns))
    return df


def to_dict_list(df: pd.DataFrame) -> List[Dict]:
    """
    Convert DataFrame to list of dicts for executemany().
    Ensures all expected columns exist and NaN → None (MySQL NULL).
    """
    db_cols = [
        "symbol", "series", "trade_date",
        "prev_close", "open_price", "high_price", "low_price",
        "last_price", "close_price", "avg_price",
        "ttl_trd_qty", "turnover_lacs", "no_of_trades",
        "deliv_qty", "deliv_per",
    ]
    for col in db_cols:
        if col not in df.columns:
            df[col] = None

    # Fill missing series with empty string (matches DB DEFAULT '')
    df["series"] = df["series"].fillna("")

    rows = []
    for row in df[db_cols].itertuples(index=False, name=None):
        d = dict(zip(db_cols, row))
        # Convert pandas NA / float NaN → None so MySQL stores NULL
        for k, v in d.items():
            if v is None:
                continue
            try:
                if pd.isna(v):
                    d[k] = None
            except (TypeError, ValueError):
                pass
        rows.append(d)
    return rows


# ──────────────────────────────────────────────────────────────────────────────
# DB write
# ──────────────────────────────────────────────────────────────────────────────

BATCH_SIZE = 500


def upsert_to_db(records: List[Dict]) -> int:
    """Upsert records into nse_bhav_data in batches. Returns total rows sent."""
    conn = get_conn()
    cursor = conn.cursor()
    total = 0
    try:
        for start in range(0, len(records), BATCH_SIZE):
            batch = records[start : start + BATCH_SIZE]
            cursor.executemany(INSERT_SQL, batch)
            conn.commit()
            total += len(batch)
            log.info("  … batch %d–%d committed.", start + 1, start + len(batch))
        log.info("Upserted %d rows into nse_bhav_data. ✅", total)
        return total
    except mysql.connector.Error as exc:
        conn.rollback()
        log.exception("MySQL error during upsert: %s", exc)
        raise
    finally:
        cursor.close()
        conn.close()


# ──────────────────────────────────────────────────────────────────────────────
# Date resolution (handles weekends / public holidays automatically)
# ──────────────────────────────────────────────────────────────────────────────

def resolve_date(date_arg: Optional[str], max_lookback: int) -> Optional[date]:
    if date_arg:
        try:
            dd, mm, yyyy = int(date_arg[:2]), int(date_arg[2:4]), int(date_arg[4:])
            return date(yyyy, mm, dd)
        except (ValueError, IndexError):
            log.error("Invalid --date format. Expected DDMMYYYY e.g. 28022026.")
            sys.exit(1)

    # Walk backwards until we find a file NSE has published
    for delta in range(0, max_lookback + 1):
        candidate = date.today() - timedelta(days=delta)
        url = build_url(candidate)
        log.info("Probing: %s", url)
        try:
            resp = requests.get(url, headers=REQUEST_HEADERS, timeout=15, stream=True)
            if resp.status_code == 200:
                log.info("Latest available trading date: %s", candidate)
                return candidate
        except requests.RequestException:
            pass

    return None


# ──────────────────────────────────────────────────────────────────────────────
# Entry point
# ──────────────────────────────────────────────────────────────────────────────

def parse_args():
    p = argparse.ArgumentParser(
        description="Download NSE Bhavcopy and load into Hostinger MySQL."
    )
    p.add_argument(
        "--date", metavar="DDMMYYYY",
        help="Force a specific date (default: auto-detect latest trading day).",
    )
    p.add_argument(
        "--dry-run", action="store_true",
        help="Download & parse but skip writing to the database.",
    )
    return p.parse_args()


def main():
    load_dotenv()
    args = parse_args()
    max_lookback = int(os.environ.get("MAX_LOOKBACK_DAYS", 7))

    target_date = resolve_date(args.date, max_lookback)
    if target_date is None:
        log.error(
            "No NSE bhavcopy found in the last %d days. "
            "Market may be closed or NSE archive is unavailable.",
            max_lookback,
        )
        sys.exit(1)

    df = fetch_csv(target_date)
    if df is None or df.empty:
        log.error("No data fetched for %s. Exiting.", target_date)
        sys.exit(1)

    df = clean_dataframe(df)
    if df.empty:
        log.error("DataFrame is empty after cleaning. Exiting.")
        sys.exit(1)

    if args.dry_run:
        log.info("DRY RUN — skipping database write.")
        print(df.head(10).to_string())
        log.info("Sample row dict: %s", to_dict_list(df.head(1))[0])
        return

    upsert_to_db(to_dict_list(df))
    log.info("All done ✅")


if __name__ == "__main__":
    main()
