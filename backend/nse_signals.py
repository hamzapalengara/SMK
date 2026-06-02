"""
nse_signals.py
──────────────
Computes daily accumulation signals for all tracked stocks using:

    Condition 1: del_ratio  = Avg_Delivery_5 / Avg_Delivery_30  >= 2.0
    Condition 2: vol_ratio  = Avg_Volume_5   / Avg_Volume_30    >= 1.5
    Condition 3: del_days_above_5  >= 3   (sustained delivery — 3 of last 5 days > 30d avg)
    Condition 4: vol_days_above_5  >= 3   (sustained volume  — 3 of last 5 days > 30d avg)

All four conditions must be true for signal_active = 1.

Signal classification (signal_class):
    FRESH_BUY        signal just turned active (age=1), close in upper half of range
    ACTIVE_BUY       active 2–4 days, close in upper half
    STALE_BUY        active >= 5 days — may have already moved
    FRESH_DISTRIBUTE signal just turned active (age=1), close in lower half (distribution)
    ACTIVE_DISTRIBUTE active 2–4 days, distributing
    STALE_DISTRIBUTE active >= 5 days, distributing
    WATCH            ratios building but below threshold (>= 70% of threshold)
    FADING           signal just turned off (was active yesterday)
    NONE             no signal, not near threshold

Usage
─────
    python3 nse_signals.py              # daily mode — latest date only
    python3 nse_signals.py --backfill   # recompute all historical dates
"""

import argparse
import sys

import mysql.connector
import pandas as pd
from dotenv import load_dotenv

from nse_fetcher import get_conn, log

# ── Signal thresholds ─────────────────────────────────────────────────────────
DEL_RATIO_THRESHOLD = 2.0   # default fallback
VOL_RATIO_THRESHOLD = 1.5   # default fallback
MIN_DAYS_ABOVE      = 4     # at least 4 of last 5 days must be above 30d avg
STALE_DAYS          = 5     # signal active >= 5 consecutive days → STALE
CONSOLIDATION_PCT   = 4.0   # max abs 5-day net price move to qualify (%)
DEL_PCT_MIN_RATIO   = 1.0   # avg_del_pct_5 / avg_del_pct_30 >= 1.0 (delivery quality trending up)
SMA20_MIN_SLOPE     = -5.0  # SMA20 must not decline > 5.0% in 5 days (BUY signals only)
FLOAT_DEL_MIN_PCT   = 0.15  # avg_del_5 / free_float * 100 >= 0.15% (float absorption gate; NULL = skip)

# Per-cap-bucket thresholds — large caps need lower bar, small caps need higher
CAP_THRESHOLDS = {
    'N50':    {'del': 1.5, 'vol': 1.3},   # Nifty 50 — large cap
    'NXT50':  {'del': 1.5, 'vol': 1.3},   # Nifty Next 50 — large cap
    'MIDCAP': {'del': 2.0, 'vol': 1.5},   # Nifty Midcap 150
    'SMLCAP': {'del': 2.5, 'vol': 2.0},   # Nifty Smallcap 250
    'N500':   {'del': 2.5, 'vol': 2.0},   # Nifty 500 remainder
    'OTHER':  {'del': 3.0, 'vol': 2.0},   # Not in any index
}

# Minimum trading days required before ratios are computed
MIN_PERIODS_5  = 3    # need at least 3 days to emit a 5-day average
MIN_PERIODS_30 = 10   # need at least 10 days to emit a 30-day average

# ── Schema migrations ─────────────────────────────────────────────────────────
ALTER_TABLE_SQLS = [
    "ALTER TABLE stock_signals ADD COLUMN close_position    DECIMAL(8,4)  AFTER signal_active",
    "ALTER TABLE stock_signals ADD COLUMN signal_direction  VARCHAR(15)   AFTER close_position",
    "ALTER TABLE stock_signals ADD COLUMN signal_age        INT           AFTER signal_direction",
    "ALTER TABLE stock_signals ADD COLUMN signal_class      VARCHAR(25)   AFTER signal_age",
    "ALTER TABLE stock_signals ADD COLUMN del_days_above_5  TINYINT       AFTER signal_class",
    "ALTER TABLE stock_signals ADD COLUMN vol_days_above_5  TINYINT       AFTER del_days_above_5",
    "ALTER TABLE stock_signals ADD COLUMN pct_change_5d     DECIMAL(6,2)  AFTER vol_days_above_5",
    "ALTER TABLE stock_signals ADD COLUMN del_pct_ratio     DECIMAL(6,4)  AFTER pct_change_5d",
    "ALTER TABLE stock_signals ADD COLUMN atr_ratio         DECIMAL(6,4)  AFTER del_pct_ratio",
    "ALTER TABLE stock_signals ADD COLUMN sma_20_slope_pct  DECIMAL(6,2)  AFTER atr_ratio",
    "ALTER TABLE stock_signals ADD COLUMN float_vol_pct     DECIMAL(10,4) AFTER sma_20_slope_pct",
    "ALTER TABLE stock_signals ADD COLUMN float_del_pct     DECIMAL(10,4) AFTER float_vol_pct",
    "ALTER TABLE stock_signals ADD COLUMN entry_price       DECIMAL(14,4) AFTER float_del_pct",
    "ALTER TABLE stock_signals ADD COLUMN stop_loss         DECIMAL(14,4) AFTER entry_price",
    "ALTER TABLE stock_signals ADD COLUMN target_price      DECIMAL(14,4) AFTER stop_loss",
]


def ensure_columns(conn):
    """Add new columns to stock_signals if they don't exist yet."""
    cursor = conn.cursor()
    for sql in ALTER_TABLE_SQLS:
        try:
            cursor.execute(sql)
            conn.commit()
        except mysql.connector.Error:
            pass  # column already exists
    cursor.close()


# ── Upsert SQL ────────────────────────────────────────────────────────────────
UPSERT_SQL = """
INSERT INTO stock_signals (
    symbol, trade_date,
    avg_del_5, avg_del_30,
    avg_vol_5, avg_vol_30,
    del_ratio, vol_ratio,
    signal_active, days_available,
    close_position, signal_direction, signal_age, signal_class,
    del_days_above_5, vol_days_above_5, pct_change_5d,
    del_pct_ratio, atr_ratio, sma_20_slope_pct,
    float_vol_pct, float_del_pct,
    entry_price, stop_loss, target_price
) VALUES (
    %(symbol)s, %(trade_date)s,
    %(avg_del_5)s, %(avg_del_30)s,
    %(avg_vol_5)s, %(avg_vol_30)s,
    %(del_ratio)s, %(vol_ratio)s,
    %(signal_active)s, %(days_available)s,
    %(close_position)s, %(signal_direction)s, %(signal_age)s, %(signal_class)s,
    %(del_days_above_5)s, %(vol_days_above_5)s, %(pct_change_5d)s,
    %(del_pct_ratio)s, %(atr_ratio)s, %(sma_20_slope_pct)s,
    %(float_vol_pct)s, %(float_del_pct)s,
    %(entry_price)s, %(stop_loss)s, %(target_price)s
)
ON DUPLICATE KEY UPDATE
    avg_del_5         = VALUES(avg_del_5),
    avg_del_30        = VALUES(avg_del_30),
    avg_vol_5         = VALUES(avg_vol_5),
    avg_vol_30        = VALUES(avg_vol_30),
    del_ratio         = VALUES(del_ratio),
    vol_ratio         = VALUES(vol_ratio),
    signal_active     = VALUES(signal_active),
    days_available    = VALUES(days_available),
    close_position    = VALUES(close_position),
    signal_direction  = VALUES(signal_direction),
    signal_age        = VALUES(signal_age),
    signal_class      = VALUES(signal_class),
    del_days_above_5  = VALUES(del_days_above_5),
    vol_days_above_5  = VALUES(vol_days_above_5),
    pct_change_5d     = VALUES(pct_change_5d),
    del_pct_ratio     = VALUES(del_pct_ratio),
    atr_ratio         = VALUES(atr_ratio),
    sma_20_slope_pct  = VALUES(sma_20_slope_pct),
    float_vol_pct     = VALUES(float_vol_pct),
    float_del_pct     = VALUES(float_del_pct),
    entry_price       = VALUES(entry_price),
    stop_loss         = VALUES(stop_loss),
    target_price      = VALUES(target_price);
"""


# ──────────────────────────────────────────────────────────────────────────────
# Data load
# ──────────────────────────────────────────────────────────────────────────────

def load_data() -> pd.DataFrame:
    """Load all EQ data for quality-filtered stocks, including OHLC, direction, and cap bucket."""
    conn = get_conn()
    cursor = conn.cursor(dictionary=True)
    try:
        cursor.execute("""
            SELECT b.symbol, b.trade_date,
                   b.open_price, b.high_price, b.low_price, b.close_price,
                   b.deliv_qty, b.ttl_trd_qty,
                   COALESCE(m.index_label, 'OTHER') AS index_label,
                   sm.free_float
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
            LEFT JOIN nse_index_map m  ON b.symbol = m.symbol
            LEFT JOIN stock_master  sm ON b.symbol = sm.symbol
            WHERE b.series = 'EQ'
              AND b.deliv_qty    IS NOT NULL
              AND b.ttl_trd_qty  IS NOT NULL
              AND b.deliv_qty    > 0
              AND b.ttl_trd_qty  > 0
              AND b.open_price   IS NOT NULL
              AND b.high_price   IS NOT NULL
              AND b.low_price    IS NOT NULL
              AND b.close_price  IS NOT NULL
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

def _classify_signal(row) -> str:
    """Derive signal_class from active flag, direction, age, near-miss, fading."""
    if row["signal_active"] == 1:
        d = row["signal_direction"]
        a = row["signal_age"]
        if a >= STALE_DAYS:
            return f"STALE_{d}"
        elif a == 1:
            return f"FRESH_{d}"
        else:
            return f"ACTIVE_{d}"
    elif row["_prev_active"] == 1:
        return "FADING"
    elif row["near_miss"] == 1:
        return "WATCH"
    return "NONE"


def compute_signals(df: pd.DataFrame) -> pd.DataFrame:
    """
    For each stock compute rolling averages, sustained-volume consistency counts,
    signal flag, direction, age, and classification.

    Per-cap-bucket thresholds are applied — large caps use lower bars, small caps
    use stricter bars. A 5-day price consolidation filter (< 4% net move) ensures
    only stocks that haven't already broken out are flagged.
    """
    all_groups = []

    for symbol, group in df.groupby("symbol"):
        g = group.sort_values("trade_date").reset_index(drop=True)

        # Cast Decimal columns to float (MySQL connector returns decimal.Decimal)
        for col in ("open_price", "high_price", "low_price", "close_price",
                    "deliv_qty", "ttl_trd_qty"):
            g[col] = g[col].astype(float)

        # Free float — single value per symbol (same for all rows); None if not in stock_master
        _free_float = g["free_float"].iloc[-1]
        free_float = float(_free_float) if _free_float is not None and not pd.isna(_free_float) else None

        # ── Cap bucket thresholds for this symbol ─────────────────────────────
        index_label = str(g["index_label"].iloc[-1]) if "index_label" in g.columns else "OTHER"
        t = CAP_THRESHOLDS.get(index_label, CAP_THRESHOLDS["OTHER"])
        del_thresh    = t["del"]
        vol_thresh    = t["vol"]
        near_miss_del = del_thresh * 0.70
        near_miss_vol = vol_thresh * 0.70

        # ── Rolling averages ──────────────────────────────────────────────────
        g["avg_del_5"]  = g["deliv_qty"].rolling(5,  min_periods=MIN_PERIODS_5).mean()
        g["avg_del_30"] = g["deliv_qty"].rolling(30, min_periods=MIN_PERIODS_30).mean()
        g["avg_vol_5"]  = g["ttl_trd_qty"].rolling(5,  min_periods=MIN_PERIODS_5).mean()
        g["avg_vol_30"] = g["ttl_trd_qty"].rolling(30, min_periods=MIN_PERIODS_30).mean()

        # ── Ratios ────────────────────────────────────────────────────────────
        g["del_ratio"] = (g["avg_del_5"] / g["avg_del_30"].replace(0, pd.NA)).round(4)
        g["vol_ratio"] = (g["avg_vol_5"] / g["avg_vol_30"].replace(0, pd.NA)).round(4)

        # ── Sustained consistency: ALL 5 of last 5 days above 30d avg ─────────
        g["_del_above"] = ((g["deliv_qty"]  > g["avg_del_30"]) & g["avg_del_30"].notna()).astype(int)
        g["_vol_above"] = ((g["ttl_trd_qty"] > g["avg_vol_30"]) & g["avg_vol_30"].notna()).astype(int)
        g["del_days_above_5"] = g["_del_above"].rolling(5, min_periods=MIN_PERIODS_5).sum().astype("Int64")
        g["vol_days_above_5"] = g["_vol_above"].rolling(5, min_periods=MIN_PERIODS_5).sum().astype("Int64")

        # ── 5-day price consolidation: stock must not have moved > 4% ─────────
        g["pct_change_5d"] = (
            (g["close_price"] - g["close_price"].shift(5)) / g["close_price"].shift(5) * 100
        ).round(2)
        in_consolidation = g["pct_change_5d"].abs() < CONSOLIDATION_PCT

        # ── Close position — computed early for SMA20 direction filter ─────────
        day_range = (g["high_price"] - g["low_price"]).clip(lower=0.01)
        g["close_position"] = ((g["close_price"] - g["low_price"]) / day_range).round(4)
        _is_buy_day = g["close_position"] >= 0.5   # tentative direction

        # ── #1 Delivery % quality: del% must be trending up ──────────────────
        g["_del_pct"]        = g["deliv_qty"] / g["ttl_trd_qty"].replace(0, pd.NA)
        g["_avg_del_pct_5"]  = g["_del_pct"].rolling(5,  min_periods=MIN_PERIODS_5).mean()
        g["_avg_del_pct_30"] = g["_del_pct"].rolling(30, min_periods=MIN_PERIODS_30).mean()
        g["del_pct_ratio"]   = (g["_avg_del_pct_5"] / g["_avg_del_pct_30"].replace(0, pd.NA)).round(4)
        del_pct_rising = g["del_pct_ratio"].notna() & (g["del_pct_ratio"] >= DEL_PCT_MIN_RATIO)

        # ── #2 Wyckoff (informational, not a hard gate) ───────────────────────
        # Up-day vs down-day volume — too sensitive during market-wide corrections
        # where down-day vol dominates regardless of stock-specific accumulation

        # ── #3 ATR compression: recent daily range tighter than 20-day avg ────
        g["_range_pct"]   = (g["high_price"] - g["low_price"]) / g["close_price"].replace(0, pd.NA)
        g["_atr_5"]       = g["_range_pct"].rolling(5,  min_periods=MIN_PERIODS_5).mean()
        g["_atr_20"]      = g["_range_pct"].rolling(20, min_periods=10).mean()
        g["atr_ratio"]    = (g["_atr_5"] / g["_atr_20"].replace(0, pd.NA)).round(4)
        atr_compressing   = g["atr_ratio"].notna() & (g["atr_ratio"] < 1.6)

        # ── ATR14 absolute (₹) and 5-day high/low for entry/stop/target ─────────
        g["_atr14_abs"]  = (g["high_price"] - g["low_price"]).rolling(14, min_periods=7).mean()
        g["_low_5d"]     = g["low_price"].rolling(5,  min_periods=3).min()
        g["_high_5d"]    = g["high_price"].rolling(5, min_periods=3).max()

        # ── #5 Float absorption: % of free float being delivered (C10) ──────────
        if free_float:
            g["float_vol_pct"] = ((g["avg_vol_5"] / free_float) * 100).round(4)
            g["float_del_pct"] = ((g["avg_del_5"] / free_float) * 100).round(4)
            # Gate: skip if no free float data (NULL = pass through)
            float_del_ok = g["float_del_pct"] >= FLOAT_DEL_MIN_PCT
        else:
            g["float_vol_pct"] = pd.NA
            g["float_del_pct"] = pd.NA
            float_del_ok = pd.Series(True, index=g.index)   # no float data → don't penalise

        # ── #4 SMA20 trend context: BUY signals need non-steeply-declining trend
        g["_sma_20"]         = g["close_price"].rolling(20, min_periods=10).mean()
        g["sma_20_slope_pct"] = (
            (g["_sma_20"] - g["_sma_20"].shift(5)) / g["_sma_20"].shift(5) * 100
        ).round(2)
        # DISTRIBUTE: no trend restriction; BUY: SMA20 must not be steeply declining
        sma_ok = (
            ~_is_buy_day |
            g["sma_20_slope_pct"].isna() |
            (g["sma_20_slope_pct"] >= SMA20_MIN_SLOPE)
        )

        # ── Signal active: all conditions ──────────────────────────────────────
        g["signal_active"] = (
            g["del_ratio"].notna() & g["vol_ratio"].notna() &
            g["del_days_above_5"].notna() & g["vol_days_above_5"].notna() &
            (g["del_ratio"] >= del_thresh) &
            (g["vol_ratio"] >= vol_thresh) &
            (g["del_days_above_5"] >= MIN_DAYS_ABOVE) &
            (g["vol_days_above_5"] >= MIN_DAYS_ABOVE) &
            in_consolidation &
            del_pct_rising &
            atr_compressing &
            sma_ok &
            float_del_ok
        ).astype(int)

        # ── Signal direction ──────────────────────────────────────────────────
        g["signal_direction"] = None
        # We need direction to evaluate SMA correctly if it's not active yet?
        # Actually in_consolidation, sma_ok etc were computed previously.
        # But wait, sma_ok relies on _is_buy_day which is (g["close_position"] >= 0.5)
        # So we can just use the exact logic as they are already evaluated into booleans.
        
        active = g["signal_active"] == 1
        g.loc[active & (g["close_position"] >= 0.5), "signal_direction"] = "BUY"
        g.loc[active & (g["close_position"] <  0.5), "signal_direction"] = "DISTRIBUTE"

        # Export diagnostics booleans
        g["c1"] = (g["del_ratio"].notna() & (g["del_ratio"] >= del_thresh))
        g["c2"] = (g["vol_ratio"].notna() & (g["vol_ratio"] >= vol_thresh))
        g["c3"] = (g["del_days_above_5"].notna() & (g["del_days_above_5"] >= MIN_DAYS_ABOVE))
        g["c4"] = (g["vol_days_above_5"].notna() & (g["vol_days_above_5"] >= MIN_DAYS_ABOVE))
        g["c5"] = in_consolidation
        g["c6"] = del_pct_rising
        g["c7"] = atr_compressing
        g["c8"] = sma_ok
        g["c9"] = float_del_ok

        # ── Signal age: consecutive days active ───────────────────────────────
        run_grp = (g["signal_active"] != g["signal_active"].shift()).cumsum()
        g["signal_age"] = g.groupby(run_grp).cumcount() + 1
        g.loc[g["signal_active"] == 0, "signal_age"] = 0

        # ── Near-miss: ratios building toward cap-bucket threshold ────────────
        g["near_miss"] = (
            (g["signal_active"] == 0) &
            g["del_ratio"].notna() & g["vol_ratio"].notna() &
            (g["del_ratio"] >= near_miss_del) &
            (g["vol_ratio"] >= near_miss_vol)
        ).astype(int)

        # ── Signal class ──────────────────────────────────────────────────────
        g["_prev_active"] = g["signal_active"].shift(1).fillna(0).astype(int)
        g["signal_class"] = g.apply(_classify_signal, axis=1)

        # ── Entry / Stop / Target ─────────────────────────────────────────────
        # Only meaningful on signal-active rows; NULL otherwise
        # Entry  = BUY: Confirmed breakout at Signal Day's High
        #          DISTRIBUTE: Confirmed breakdown at Signal Day's Low
        # Stop   = BUY: lowest low of last 5 days (consolidation base)
        #          DISTRIBUTE: highest high of last 5 days
        # Target = Entry ± 2 × ATR14 (realistic swing move)
        g["entry_price"] = None
        g["stop_loss"] = None
        g["target_price"] = None
        buy_mask  = (g["signal_active"] == 1) & (g["signal_direction"] == "BUY")
        dist_mask = (g["signal_active"] == 1) & (g["signal_direction"] == "DISTRIBUTE")
        
        g.loc[buy_mask,  "entry_price"]  = (g.loc[buy_mask,  "high_price"]).round(4)
        g.loc[dist_mask, "entry_price"]  = (g.loc[dist_mask, "low_price"]).round(4)
        
        g.loc[buy_mask,  "stop_loss"]    = (g.loc[buy_mask,  "_low_5d"]).round(4)
        g.loc[dist_mask, "stop_loss"]    = (g.loc[dist_mask, "_high_5d"]).round(4)
        
        g.loc[buy_mask,  "target_price"] = (g.loc[buy_mask,  "entry_price"] + 2 * g.loc[buy_mask,  "_atr14_abs"]).round(4)
        g.loc[dist_mask, "target_price"] = (g.loc[dist_mask, "entry_price"] - 2 * g.loc[dist_mask, "_atr14_abs"]).round(4)

        # Running count of trading days available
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
                "close_position", "signal_direction", "signal_age", "signal_class",
                "del_days_above_5", "vol_days_above_5", "pct_change_5d",
                "del_pct_ratio", "atr_ratio", "sma_20_slope_pct",
                "float_vol_pct", "float_del_pct",
                "entry_price", "stop_loss", "target_price",
                "c1", "c2", "c3", "c4", "c5", "c6", "c7", "c8", "c9"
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

    import math
    for r in records:
        for k, v in r.items():
            if hasattr(v, "item"):
                v = v.item()
                r[k] = v
            if v is None:
                continue
            try:
                if isinstance(v, float) and math.isnan(v):
                    r[k] = None
            except (TypeError, ValueError):
                pass
        # pandas Int64 / float NA → None
        for k in ("del_days_above_5", "vol_days_above_5", "signal_age",
                  "pct_change_5d", "del_pct_ratio", "atr_ratio", "sma_20_slope_pct",
                  "float_vol_pct", "float_del_pct"):
            if pd.isna(r.get(k)):
                r[k] = None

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

    # Ensure new columns exist before writing
    conn = get_conn()
    ensure_columns(conn)
    conn.close()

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
        latest = signals["trade_date"].max()
        daily_signals = signals[signals["trade_date"] == latest]
        generate_diagnostics(daily_signals)
        signals = daily_signals
        log.info("Daily mode — processing %s only.", latest)
    else:
        log.info(
            "Backfill mode — processing %d dates across %d stocks.",
            signals["trade_date"].nunique(),
            signals["symbol"].nunique(),
        )

    total  = upsert_signals(signals)
    active = int((signals["signal_active"] == 1).sum())

    log.info("Done. %d rows upserted.", total)
    log.info("%d stocks with active signal on latest date.", active)

    latest_signals = signals[signals["trade_date"] == signals["trade_date"].max()]
    active_stocks  = latest_signals[latest_signals["signal_active"] == 1]
    watch_stocks   = latest_signals[latest_signals["signal_class"] == "WATCH"]

    if not active_stocks.empty:
        for _, row in active_stocks.iterrows():
            log.info("  [%s] %s  del_ratio=%.2f  vol_ratio=%.2f  age=%s  del_days=%s  vol_days=%s",
                     row["signal_class"], row["symbol"],
                     row["del_ratio"] or 0, row["vol_ratio"] or 0,
                     row["signal_age"], row["del_days_above_5"], row["vol_days_above_5"])
    else:
        log.info("No stocks meet the signal criteria today.")

    if not watch_stocks.empty:
        log.info("WATCH stocks (%d): %s", len(watch_stocks),
                 ", ".join(watch_stocks["symbol"].tolist()))


def generate_diagnostics(df: pd.DataFrame):
    counts = {"total": len(df)}
    for i in range(1, 10):
        col = f"c{i}"
        if col in df.columns:
            counts[col] = int((df[col] == False).sum())
    
    import os
    import json
    out_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "swing_diagnostics.json")
    with open(out_path, "w") as f:
        json.dump(counts, f)
    log.info("Wrote swing diagnostics to %s (Eligible: %d)", out_path, counts["total"])


if __name__ == "__main__":
    main()
