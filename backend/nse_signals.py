"""
nse_signals.py
──────────────
Computes daily accumulation signals for all tracked stocks using:

    Condition 1: Avg_Delivery_5 / Avg_Delivery_30  >= 2.0
    Condition 2: Avg_Volume_5   / Avg_Volume_30    >= 1.5

Both conditions must be true for signal_active = 1.

This script reads from nse_bhav_data, computes rolling averages per stock,
and upserts results into stock_signals.

Usage
─────
    # Daily mode — computes only for the latest date in the DB
    python3 nse_signals.py

    # Backfill mode — computes for ALL historical dates in the DB
    python3 nse_signals.py --backfill
"""

import argparse
import sys

import mysql.connector
import pandas as pd
from dotenv import load_dotenv

from nse_fetcher import get_conn, log

# ── Signal thresholds ─────────────────────────────────────────────────────────
DEL_RATIO_THRESHOLD = 2.0   # Avg_Delivery_5 / Avg_Delivery_30
VOL_RATIO_THRESHOLD = 1.5   # Avg_Volume_5   / Avg_Volume_30

# Minimum trading days required before ratios are computed
MIN_PERIODS_5  = 3    # need at least 3 days to emit a 5-day average
MIN_PERIODS_30 = 10   # need at least 10 days to emit a 30-day average

# ── Upsert SQL ────────────────────────────────────────────────────────────────
UPSERT_SQL = """
INSERT INTO stock_signals (
    symbol, trade_date,
    avg_del_5, avg_del_30,
    avg_vol_5, avg_vol_30,
    del_ratio, vol_ratio,
    signal_active, days_available
) VALUES (
    %(symbol)s, %(trade_date)s,
    %(avg_del_5)s, %(avg_del_30)s,
    %(avg_vol_5)s, %(avg_vol_30)s,
    %(del_ratio)s, %(vol_ratio)s,
    %(signal_active)s, %(days_available)s
)
ON DUPLICATE KEY UPDATE
    avg_del_5      = VALUES(avg_del_5),
    avg_del_30     = VALUES(avg_del_30),
    avg_vol_5      = VALUES(avg_vol_5),
    avg_vol_30     = VALUES(avg_vol_30),
    del_ratio      = VALUES(del_ratio),
    vol_ratio      = VALUES(vol_ratio),
    signal_active  = VALUES(signal_active),
    days_available = VALUES(days_available);
"""


# ──────────────────────────────────────────────────────────────────────────────
# Data load
# ──────────────────────────────────────────────────────────────────────────────

def load_data() -> pd.DataFrame:
    """Load all EQ data for stocks in stock_master, ordered by symbol + date."""
    conn = get_conn()
    cursor = conn.cursor(dictionary=True)
    try:
        cursor.execute("""
            SELECT b.symbol, b.trade_date, b.deliv_qty, b.ttl_trd_qty
            FROM nse_bhav_data b
            INNER JOIN (
                SELECT symbol
                FROM nse_bhav_data
                WHERE series = 'EQ'
                  AND turnover_lacs IS NOT NULL
                  AND ttl_trd_qty > 0
                  AND symbol NOT LIKE '%ETF%'
                  AND symbol NOT LIKE '%BEES%'
                  AND symbol NOT LIKE 'SETF%'
                GROUP BY symbol
                HAVING AVG(turnover_lacs) >= 500
                   AND COUNT(DISTINCT trade_date) >= 20
            ) quality ON b.symbol = quality.symbol
            WHERE b.series = 'EQ'
              AND b.deliv_qty    IS NOT NULL
              AND b.ttl_trd_qty  IS NOT NULL
              AND b.deliv_qty    > 0
              AND b.ttl_trd_qty  > 0
            ORDER BY b.symbol, b.trade_date
        """)
        rows = cursor.fetchall()
        log.info("Loaded %d rows from nse_bhav_data.", len(rows))
        return pd.DataFrame(rows)
    finally:
        cursor.close()
        conn.close()


# ──────────────────────────────────────────────────────────────────────────────
# Signal computation
# ──────────────────────────────────────────────────────────────────────────────

def compute_signals(df: pd.DataFrame) -> pd.DataFrame:
    """
    For each stock compute rolling 5-day and 30-day averages of delivery
    and total volume, then derive ratios and signal flag.
    """
    all_groups = []

    for symbol, group in df.groupby("symbol"):
        g = group.sort_values("trade_date").reset_index(drop=True)

        # Rolling averages
        g["avg_del_5"]  = g["deliv_qty"].rolling(5,  min_periods=MIN_PERIODS_5).mean()
        g["avg_del_30"] = g["deliv_qty"].rolling(30, min_periods=MIN_PERIODS_30).mean()
        g["avg_vol_5"]  = g["ttl_trd_qty"].rolling(5,  min_periods=MIN_PERIODS_5).mean()
        g["avg_vol_30"] = g["ttl_trd_qty"].rolling(30, min_periods=MIN_PERIODS_30).mean()

        # Ratios — only where 30-day average is available and non-zero
        g["del_ratio"] = g.apply(
            lambda r: round(r["avg_del_5"] / r["avg_del_30"], 4)
            if pd.notna(r["avg_del_30"]) and r["avg_del_30"] > 0
            else None,
            axis=1,
        )
        g["vol_ratio"] = g.apply(
            lambda r: round(r["avg_vol_5"] / r["avg_vol_30"], 4)
            if pd.notna(r["avg_vol_30"]) and r["avg_vol_30"] > 0
            else None,
            axis=1,
        )

        # Signal: both conditions must be met AND both ratios must exist
        g["signal_active"] = g.apply(
            lambda r: 1
            if (
                pd.notna(r["del_ratio"])
                and pd.notna(r["vol_ratio"])
                and r["del_ratio"] >= DEL_RATIO_THRESHOLD
                and r["vol_ratio"] >= VOL_RATIO_THRESHOLD
            )
            else 0,
            axis=1,
        )

        # Running count of how many trading days of data exist up to that row
        g["days_available"] = range(1, len(g) + 1)

        # Drop rows where the 5-day average couldn't be computed yet
        g = g.dropna(subset=["avg_del_5", "avg_vol_5"])

        all_groups.append(
            g[[
                "symbol", "trade_date",
                "avg_del_5", "avg_del_30",
                "avg_vol_5", "avg_vol_30",
                "del_ratio", "vol_ratio",
                "signal_active", "days_available",
            ]]
        )

    if not all_groups:
        return pd.DataFrame()

    return pd.concat(all_groups, ignore_index=True)


# ──────────────────────────────────────────────────────────────────────────────
# DB write
# ──────────────────────────────────────────────────────────────────────────────

BATCH_SIZE = 500


def upsert_signals(df: pd.DataFrame) -> int:
    """Upsert signal rows into stock_signals in batches."""
    if df.empty:
        return 0

    records = df.to_dict(orient="records")

    # Convert numpy types and NaN → native Python / None
    import math
    for r in records:
        for k, v in r.items():
            if hasattr(v, "item"):
                v = v.item()
                r[k] = v
            if v is None:
                continue
            try:
                if math.isnan(v):
                    r[k] = None
            except (TypeError, ValueError):
                pass

    conn = get_conn()
    cursor = conn.cursor()
    total = 0
    try:
        for i in range(0, len(records), BATCH_SIZE):
            batch = records[i : i + BATCH_SIZE]
            cursor.executemany(UPSERT_SQL, batch)
            conn.commit()
            total += len(batch)
            log.info("  … signals batch %d–%d committed.", i + 1, i + len(batch))
        return total
    except mysql.connector.Error as exc:
        conn.rollback()
        log.exception("MySQL error upserting signals: %s", exc)
        raise
    finally:
        cursor.close()
        conn.close()


# ──────────────────────────────────────────────────────────────────────────────
# Entry point
# ──────────────────────────────────────────────────────────────────────────────

def main():
    load_dotenv()

    parser = argparse.ArgumentParser(
        description="Compute and store stock accumulation signals."
    )
    parser.add_argument(
        "--backfill", action="store_true",
        help="Recompute signals for ALL historical dates in the DB.",
    )
    args = parser.parse_args()

    log.info("Loading market data...")
    df = load_data()
    if df.empty:
        log.error("No data in nse_bhav_data. Run nse_fetcher.py first.")
        sys.exit(1)

    log.info("Computing signals for %d stocks...", df["symbol"].nunique())
    signals = compute_signals(df)

    if signals.empty:
        log.error("No signals computed — insufficient data.")
        sys.exit(1)

    if not args.backfill:
        # Daily mode: only upsert for the latest trade date
        latest = signals["trade_date"].max()
        signals = signals[signals["trade_date"] == latest]
        log.info("Daily mode — processing %s only.", latest)
    else:
        log.info(
            "Backfill mode — processing %d dates across %d stocks.",
            signals["trade_date"].nunique(),
            signals["symbol"].nunique(),
        )

    total  = upsert_signals(signals)
    active = int(signals["signal_active"].sum())

    log.info("Done. %d rows upserted.", total)
    log.info("%d stocks with active signal on latest date.", active)

    active_stocks = list(
        signals[signals["signal_active"] == 1]["symbol"].unique()
    )
    if active_stocks:
        log.info("Active: %s", active_stocks)
    else:
        log.info("No stocks meet the signal criteria today.")


if __name__ == "__main__":
    main()
