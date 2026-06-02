"""
nse_index_fetcher.py
────────────────────
Fetches NSE index constituent CSVs and stores a priority-based classification
in the nse_index_map table.

Label hierarchy (first match wins per symbol):
  N50     → Nifty 50
  NXT50   → Nifty Next 50
  MIDCAP  → Nifty Midcap 150
  SMLCAP  → Nifty Smallcap 250
  N500    → Nifty 500 (remaining stocks not in the above four)

Run manually or add to cron (monthly is sufficient — index rebalancing is quarterly):
    python3 nse_index_fetcher.py
"""

import io
import sys
from collections import Counter

import pandas as pd
import requests
from dotenv import load_dotenv

from nse_fetcher import get_conn, log, REQUEST_HEADERS

# ── Index source files (priority order — first entry wins for each symbol) ────
INDEX_FILES = [
    (
        "https://archives.nseindia.com/content/indices/ind_nifty50list.csv",
        "N50",
    ),
    (
        "https://archives.nseindia.com/content/indices/ind_niftynext50list.csv",
        "NXT50",
    ),
    (
        "https://archives.nseindia.com/content/indices/ind_niftymidcap150list.csv",
        "MIDCAP",
    ),
    (
        "https://archives.nseindia.com/content/indices/ind_niftysmallcap250list.csv",
        "SMLCAP",
    ),
    (
        "https://archives.nseindia.com/content/indices/ind_nifty500list.csv",
        "N500",
    ),
]

# ── DDL ───────────────────────────────────────────────────────────────────────
CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS nse_index_map (
    symbol      VARCHAR(20)  NOT NULL,
    index_label VARCHAR(10)  NOT NULL,
    sector      VARCHAR(100) DEFAULT NULL,
    updated_at  TIMESTAMP    DEFAULT CURRENT_TIMESTAMP
                             ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (symbol)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
"""

UPSERT_SQL = """
INSERT INTO nse_index_map (symbol, index_label, sector)
VALUES (%s, %s, %s)
ON DUPLICATE KEY UPDATE
    index_label = VALUES(index_label),
    sector      = VALUES(sector),
    updated_at  = CURRENT_TIMESTAMP;
"""


# ── Fetch one index CSV ───────────────────────────────────────────────────────

def fetch_index_symbols(url: str) -> list:
    """Download an NSE index constituent CSV and return list of (symbol, sector) tuples."""
    log.info("Fetching: %s", url)
    try:
        resp = requests.get(url, headers=REQUEST_HEADERS, timeout=30)
        resp.raise_for_status()
    except requests.RequestException as exc:
        log.error("Failed to fetch %s: %s", url, exc)
        return []

    df = pd.read_csv(io.StringIO(resp.text))
    df.columns = [c.strip() for c in df.columns]

    if "Symbol" not in df.columns:
        log.warning("No 'Symbol' column in %s. Columns found: %s", url, list(df.columns))
        return []

    result = []
    for _, row in df.iterrows():
        sym = str(row.get("Symbol", "")).strip()
        sec = str(row.get("Industry", "")).strip() if "Industry" in df.columns else ""
        if sym:
            result.append((sym, sec))
    return result


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    load_dotenv()

    # Build symbol → (label, sector) map (first match = highest priority label)
    symbol_map = {}
    for url, label in INDEX_FILES:
        pairs = fetch_index_symbols(url)
        log.info("  %s: %d symbols fetched", label, len(pairs))
        for sym, sector in pairs:
            if sym not in symbol_map:
                symbol_map[sym] = (label, sector)

    if not symbol_map:
        log.error("No symbols fetched from any index. Aborting.")
        sys.exit(1)

    counts = Counter(lbl for lbl, _ in symbol_map.values())
    log.info("Total unique symbols: %d", len(symbol_map))
    for label in ["N50", "NXT50", "MIDCAP", "SMLCAP", "N500"]:
        log.info("  %-8s : %d stocks", label, counts.get(label, 0))

    conn = get_conn()
    cursor = conn.cursor()
    try:
        # Ensure table exists
        cursor.execute(CREATE_TABLE_SQL)
        conn.commit()

        # Add sector column if upgrading from older schema
        try:
            cursor.execute("ALTER TABLE nse_index_map ADD COLUMN sector VARCHAR(100) DEFAULT NULL")
            conn.commit()
            log.info("Added 'sector' column to nse_index_map.")
        except Exception:
            pass  # Column already exists

        # Full replace: clear stale entries (handles stocks removed from indices)
        cursor.execute("DELETE FROM nse_index_map")

        rows = [(sym, lbl, sec) for sym, (lbl, sec) in symbol_map.items()]
        cursor.executemany(UPSERT_SQL, rows)
        conn.commit()
        log.info("Stored %d symbols in nse_index_map. ✅", len(rows))

    except Exception as exc:
        conn.rollback()
        log.exception("DB error: %s", exc)
        raise
    finally:
        cursor.close()
        conn.close()


if __name__ == "__main__":
    main()
