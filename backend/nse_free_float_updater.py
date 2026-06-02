"""
nse_free_float_updater.py
──────────────────────────
Refreshes free_float (and company_name) in stock_master using yfinance.

Steps
─────
1. Back up current stock_master → stock_master_bkp  (full replace)
2. Pull all symbols from nse_index_map  (full tracked universe)
3. Fetch floatShares + longName from Yahoo Finance (.NS suffix)
4. Upsert into stock_master

Coverage notes
──────────────
- yfinance returns floatShares for most Nifty 500 stocks  (Yahoo Finance syncs
  from quarterly BSE/NSE shareholding filings with a 1-4 week lag)
- Symbols missing from Yahoo (typically very small caps) are skipped;
  their previous stock_master row is preserved thanks to the backup + restore

Cron (weekly, Sunday 3:00 AM UTC = 8:30 AM IST)
────
    0 3 * * 0  cd /home/u159571437/nse_pipeline && source venv/bin/activate && python3 backend/nse_free_float_updater.py >> nse_free_float.log 2>&1

Usage
─────
    python3 nse_free_float_updater.py           # normal run
    python3 nse_free_float_updater.py --dry-run # fetch only, no DB writes
"""

import argparse
import sys
import time

import yfinance as yf
from dotenv import load_dotenv

from nse_fetcher import get_conn, log

# ── Config ────────────────────────────────────────────────────────────────────
BATCH_SLEEP   = 0.35   # seconds between yfinance calls  (≈ 1400 calls/hour)
LOG_EVERY     = 50     # print progress every N symbols


# ── SQL ───────────────────────────────────────────────────────────────────────
CREATE_BACKUP_SQL = """
CREATE TABLE IF NOT EXISTS stock_master_bkp LIKE stock_master;
"""

BACKUP_SQL = """
INSERT INTO stock_master_bkp
    SELECT * FROM stock_master
ON DUPLICATE KEY UPDATE
    company_name = VALUES(company_name),
    free_float   = VALUES(free_float),
    updated_at   = VALUES(updated_at);
"""

CLEAR_BACKUP_SQL = "DELETE FROM stock_master_bkp;"

GET_SYMBOLS_SQL = "SELECT symbol FROM nse_index_map ORDER BY symbol;"

UPSERT_SQL = """
INSERT INTO stock_master (symbol, company_name, free_float)
VALUES (%s, %s, %s)
ON DUPLICATE KEY UPDATE
    company_name = VALUES(company_name),
    free_float   = VALUES(free_float),
    updated_at   = CURRENT_TIMESTAMP;
"""


# ── Backup ────────────────────────────────────────────────────────────────────

def backup_stock_master(conn):
    """Copy stock_master → stock_master_bkp (full replace)."""
    cursor = conn.cursor()
    try:
        cursor.execute(CREATE_BACKUP_SQL)
        cursor.execute(CLEAR_BACKUP_SQL)
        cursor.execute(BACKUP_SQL)
        conn.commit()
        cursor.execute("SELECT COUNT(*) FROM stock_master_bkp")
        n = cursor.fetchone()[0]
        log.info("Backup complete: %d rows in stock_master_bkp ✅", n)
    except Exception as exc:
        conn.rollback()
        log.warning("Backup failed (non-fatal, continuing): %s", exc)
    finally:
        cursor.close()


# ── Symbol list ───────────────────────────────────────────────────────────────

def get_symbols(conn) -> list:
    cursor = conn.cursor()
    cursor.execute(GET_SYMBOLS_SQL)
    rows = cursor.fetchall()
    cursor.close()
    return [r[0] for r in rows]


# ── yfinance fetch ────────────────────────────────────────────────────────────

def fetch_float(symbol: str):
    """
    Fetch floatShares + company name from Yahoo Finance.

    Returns (float_shares: float, company_name: str) or (None, None) on failure.
    """
    try:
        info = yf.Ticker(symbol + ".NS").info
        float_shares = info.get("floatShares")
        name = (
            info.get("longName")
            or info.get("shortName")
            or symbol
        )
        if float_shares and float_shares > 0:
            return float(float_shares), str(name)
        return None, None
    except Exception as exc:
        log.debug("yfinance error [%s]: %s", symbol, exc)
        return None, None


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    load_dotenv()

    parser = argparse.ArgumentParser(
        description="Refresh stock_master.free_float from yfinance."
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Fetch data but skip all DB writes."
    )
    args = parser.parse_args()

    # 1. Backup + get symbols  (short-lived connection — closes before yfinance fetch)
    conn = get_conn()
    if not args.dry_run:
        backup_stock_master(conn)
    symbols = get_symbols(conn)
    conn.close()
    log.info("Symbol universe: %d stocks from nse_index_map", len(symbols))

    # 2. Fetch from yfinance  (takes ~3 min — no DB connection held open)
    records = []
    skipped = []

    for i, sym in enumerate(symbols, 1):
        float_shares, name = fetch_float(sym)
        if float_shares:
            records.append((sym, name, float_shares))
        else:
            skipped.append(sym)

        if i % LOG_EVERY == 0:
            log.info(
                "  Progress: %d/%d — fetched=%d  skipped=%d",
                i, len(symbols), len(records), len(skipped)
            )

        time.sleep(BATCH_SLEEP)

    log.info(
        "Fetch complete — fetched: %d  |  no data: %d  |  total: %d",
        len(records), len(skipped), len(symbols)
    )
    if skipped:
        log.info("No float data for: %s", ", ".join(skipped))

    if not records:
        log.error("No records fetched — aborting to preserve existing data.")
        sys.exit(1)

    # 3. Upsert  (fresh connection after fetch completes)
    if args.dry_run:
        log.info("DRY RUN — skipping DB write. Sample records:")
        for r in records[:5]:
            log.info("  %s  float=%.0f  name=%s", r[0], r[2], r[1])
        return

    conn = get_conn()
    cursor = conn.cursor()
    try:
        cursor.executemany(UPSERT_SQL, records)
        conn.commit()
        log.info("Upserted %d records into stock_master ✅", len(records))
    except Exception as exc:
        conn.rollback()
        log.exception("DB error during upsert: %s", exc)
        raise
    finally:
        cursor.close()
        conn.close()

    log.info("Free float update complete ✅")


if __name__ == "__main__":
    main()
