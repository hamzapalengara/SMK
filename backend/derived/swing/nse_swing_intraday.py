"""
nse_swing_intraday.py
─────────────────────
Swing-Intraday signal: institutional breakout at 09:30 on delivery-active stocks.

UNIVERSE:
  Stocks from latest stock_signals where del_ratio >= DEL_RATIO_MIN (1.5)
  — delivery-active stocks regardless of full swing signal status.

CONDITIONS (ALL must pass):
  C1. EOD VOLUME SURGE  : Previous day's last 10 min (last 2 × 5m bars)
                          volume > 2× avg volume of 20 bars before those.
                          Detects institutional accumulation at previous close.
  C2. PREV DAY BULLISH  : Previous day close > previous day open (green candle).
  C3. BREAKOUT          : Today's 09:30 bar close > previous day high.

TRADE LEVELS:
  Entry  : previous day high
  Stop   : previous day low
  Target : entry + ATR_TARGET_MULT × ATR(14)   — dynamic, varies per stock
  R:R    : (target − entry) / (entry − stop)   — now meaningful

Fires at 09:30 bar only. UPSERT-safe (re-running is harmless).

Usage:
    python3 nse_swing_intraday.py
    python3 nse_swing_intraday.py --dry-run
"""

import argparse
import logging
import os
import sys

import mysql.connector
import pandas as pd
from dotenv import load_dotenv

# ── Logging ───────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler("nse_swing_intraday.log", encoding="utf-8"),
    ],
)
log = logging.getLogger(__name__)

# ── Thresholds ────────────────────────────────────────────────────────────────
DEL_RATIO_MIN       = 1.5   # minimum delivery ratio for universe
EOD_VOL_BARS        = 2     # last N 5m bars of prev day = "last 10 minutes"
BASELINE_BARS       = 20    # bars before those for avg baseline
EOD_VOL_MULTIPLIER  = 6.0   # C1: last-10min vol must be > 6x baseline avg
MIN_BASELINE_BARS   = 15    # need at least this many baseline bars for C1
ATR_PERIOD          = 14    # ATR lookback days
ATR_TARGET_MULT     = 2.0   # target = entry + ATR_TARGET_MULT × ATR(14)
MAX_PCT_FROM_KEY    = 1.5   # max % past key level — beyond this the entry is chased

# ── DB schema ─────────────────────────────────────────────────────────────────
CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS swing_intraday_signals (
    id                  INT AUTO_INCREMENT PRIMARY KEY,
    symbol              VARCHAR(20)   NOT NULL,
    signal_dt           DATETIME      NOT NULL,
    open_price          DECIMAL(14,4) COMMENT 'Today 09:20 bar open',
    close_price         DECIMAL(14,4) COMMENT 'Today 09:30 bar close',
    prev_date           DATE,
    prev_open           DECIMAL(14,4),
    prev_close          DECIMAL(14,4),
    prev_high           DECIMAL(14,4),
    prev_low            DECIMAL(14,4),
    vol_last10min       BIGINT        COMMENT 'Sum of last 2 x 5m bars of prev day',
    avg_vol_20bars      DECIMAL(16,2) COMMENT 'Avg of 20 bars before those',
    vol_ratio_eod       DECIMAL(8,4)  COMMENT 'vol_last10min / avg_vol_20bars',
    del_ratio           DECIMAL(8,4)  COMMENT 'From latest stock_signals',
    signal_type         VARCHAR(10)   COMMENT 'breakout | breakdown',
    entry_price         DECIMAL(14,4) COMMENT 'breakout=prev_high  breakdown=prev_low',
    stop_loss           DECIMAL(14,4) COMMENT 'breakout=prev_low   breakdown=prev_high',
    atr14               DECIMAL(14,4) COMMENT 'ATR(14) from daily bars',
    target_price        DECIMAL(14,4) COMMENT 'entry ± ATR_TARGET_MULT * atr14',
    risk_reward         DECIMAL(6,2)  COMMENT '(target - entry) / (entry - stop) abs',
    pct_from_key_level  DECIMAL(8,4)  COMMENT 'breakout: % above prev_high; breakdown: % below prev_low',
    sector              VARCHAR(60),
    index_label         VARCHAR(20),
    UNIQUE KEY uq_sym_dt (symbol, signal_dt)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
"""


# ── DB connection ─────────────────────────────────────────────────────────────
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

    # Column migrations for existing deployments
    migrations = [
        ("atr14",
         "ALTER TABLE swing_intraday_signals ADD COLUMN atr14 DECIMAL(14,4) COMMENT 'ATR(14) from daily bars' AFTER del_ratio"),
        ("signal_type",
         "ALTER TABLE swing_intraday_signals ADD COLUMN signal_type VARCHAR(10) COMMENT 'breakout | breakdown' AFTER del_ratio"),
        ("pct_from_key_level",
         "ALTER TABLE swing_intraday_signals ADD COLUMN pct_from_key_level DECIMAL(8,4) COMMENT '% from prev_high or prev_low' AFTER risk_reward"),
    ]
    for col, sql in migrations:
        cursor.execute("""
            SELECT COUNT(*) FROM information_schema.columns
            WHERE table_schema = DATABASE()
              AND table_name   = 'swing_intraday_signals'
              AND column_name  = %s
        """, (col,))
        if cursor.fetchone()[0] == 0:
            cursor.execute(sql)
            log.info("Migrated: added column '%s' to swing_intraday_signals.", col)

    conn.commit()
    cursor.close()


# ── Data loaders ──────────────────────────────────────────────────────────────
def load_universe(conn) -> pd.DataFrame:
    """
    Delivery-active stocks from latest stock_signals where del_ratio >= threshold.
    Returns DataFrame with symbol, del_ratio, index_label, sector.
    """
    cursor = conn.cursor(dictionary=True)
    cursor.execute("""
        SELECT s.symbol,
               ROUND(s.del_ratio, 4)          AS del_ratio,
               COALESCE(m.index_label, '')     AS index_label,
               COALESCE(m.sector, '')          AS sector
        FROM stock_signals s
        LEFT JOIN nse_index_map m ON s.symbol = m.symbol
        WHERE s.trade_date = (SELECT MAX(trade_date) FROM stock_signals)
          AND s.del_ratio >= %s
          AND s.symbol NOT LIKE '%%ETF%%'
          AND s.symbol NOT LIKE '%%BEES%%'
          AND s.symbol NOT LIKE 'SETF%%'
    """, (DEL_RATIO_MIN,))
    rows = cursor.fetchall()
    cursor.close()
    log.info("Universe: %d stocks with del_ratio >= %.1f", len(rows), DEL_RATIO_MIN)
    return pd.DataFrame(rows)


def load_prev_day_ohlcv(conn) -> pd.DataFrame:
    """Previous trading day open/high/low/close from bhavcopy."""
    cursor = conn.cursor(dictionary=True)
    cursor.execute("""
        SELECT symbol,
               trade_date                AS prev_date,
               open_price                AS prev_open,
               high_price                AS prev_high,
               low_price                 AS prev_low,
               close_price               AS prev_close
        FROM nse_bhav_data
        WHERE series = 'EQ'
          AND trade_date = (
              SELECT MAX(trade_date) FROM nse_bhav_data
              WHERE series = 'EQ' AND trade_date < CURDATE()
          )
    """)
    rows = cursor.fetchall()
    cursor.close()
    log.info("Loaded prev-day OHLCV for %d symbols.", len(rows))
    return pd.DataFrame(rows)


def load_atr(conn) -> pd.DataFrame:
    """
    Compute ATR(14) for each symbol using the last ATR_PERIOD+1 daily bars
    from nse_bhav_data (need N+1 rows to get N true ranges).
    Returns DataFrame with symbol, atr14.
    """
    cursor = conn.cursor(dictionary=True)
    cursor.execute("""
        SELECT b.symbol, b.trade_date, b.high_price, b.low_price, b.close_price
        FROM nse_bhav_data b
        INNER JOIN (
            SELECT DISTINCT trade_date
            FROM nse_bhav_data
            WHERE series = 'EQ' AND trade_date < CURDATE()
            ORDER BY trade_date DESC
            LIMIT %s
        ) d ON b.trade_date = d.trade_date
        WHERE b.series = 'EQ'
        ORDER BY b.symbol, b.trade_date ASC
    """, (ATR_PERIOD + 1,))
    rows = cursor.fetchall()
    cursor.close()

    df = pd.DataFrame(rows)
    if df.empty:
        return pd.DataFrame(columns=["symbol", "atr14"])

    for col in ["high_price", "low_price", "close_price"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    results = []
    for sym, grp in df.groupby("symbol"):
        grp = grp.sort_values("trade_date").reset_index(drop=True)
        if len(grp) < 2:
            continue
        # True range for each bar (needs previous close)
        prev_close = grp["close_price"].shift(1)
        tr = pd.concat([
            grp["high_price"] - grp["low_price"],
            (grp["high_price"] - prev_close).abs(),
            (grp["low_price"]  - prev_close).abs(),
        ], axis=1).max(axis=1)
        tr = tr.dropna()
        if len(tr) < ATR_PERIOD:
            atr = float(tr.mean())
        else:
            atr = float(tr.tail(ATR_PERIOD).mean())
        results.append({"symbol": sym, "atr14": round(atr, 4)})

    log.info("ATR(14) computed for %d symbols.", len(results))
    return pd.DataFrame(results)


def load_prev_day_5m(conn) -> pd.DataFrame:
    """All 5m bars for the previous trading day."""
    cursor = conn.cursor(dictionary=True)
    cursor.execute("""
        SELECT symbol, dt, volume
        FROM intraday_ohlcv
        WHERE tf = '5m'
          AND DATE(dt) = (
              SELECT MAX(DATE(dt)) FROM intraday_ohlcv
              WHERE tf = '5m' AND DATE(dt) < CURDATE()
          )
        ORDER BY symbol, dt
    """)
    rows = cursor.fetchall()
    cursor.close()
    log.info("Loaded prev-day 5m bars: %d rows.", len(rows))
    return pd.DataFrame(rows)


def load_todays_0930(conn) -> pd.DataFrame:
    """
    Today's 09:20 (open) and 09:30 (signal) 5m bars.
    Returns one row per symbol with open_0920, close_0930, signal_dt.
    """
    cursor = conn.cursor(dictionary=True)
    cursor.execute("""
        SELECT symbol,
               MAX(CASE WHEN TIME(dt) = '09:20:00' THEN open  END) AS open_0920,
               MAX(CASE WHEN TIME(dt) = '09:30:00' THEN close END) AS close_0930,
               MAX(CASE WHEN TIME(dt) = '09:30:00' THEN dt    END) AS signal_dt
        FROM intraday_ohlcv
        WHERE tf = '5m' AND DATE(dt) = CURDATE()
          AND TIME(dt) IN ('09:20:00', '09:30:00')
        GROUP BY symbol
    """)
    rows = cursor.fetchall()
    cursor.close()
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    # Only keep rows where 09:30 bar exists
    df = df[df["close_0930"].notna() & df["signal_dt"].notna()].copy()
    log.info("Today's 09:30 bar available for %d symbols.", len(df))
    return df


# ── C1: EOD volume surge ──────────────────────────────────────────────────────
def compute_eod_vol(prev_5m: pd.DataFrame) -> pd.DataFrame:
    """
    For each symbol compute:
      vol_last10min  = sum of last EOD_VOL_BARS (2) 5m bars
      avg_vol_20bars = mean of BASELINE_BARS (20) bars before those
      vol_ratio_eod  = vol_last10min / avg_vol_20bars
    Returns DataFrame with symbol, vol_last10min, avg_vol_20bars, vol_ratio_eod.
    """
    if prev_5m.empty:
        return pd.DataFrame(columns=["symbol", "vol_last10min", "avg_vol_20bars", "vol_ratio_eod"])

    results = []
    for sym, grp in prev_5m.groupby("symbol"):
        grp = grp.sort_values("dt").reset_index(drop=True)
        n = len(grp)
        # Need at least EOD_VOL_BARS + MIN_BASELINE_BARS rows
        if n < EOD_VOL_BARS + MIN_BASELINE_BARS:
            continue
        last_bars      = grp.tail(EOD_VOL_BARS)
        baseline_bars  = grp.iloc[-(EOD_VOL_BARS + BASELINE_BARS): -EOD_VOL_BARS]
        if len(baseline_bars) < MIN_BASELINE_BARS:
            continue
        vol_last  = int(last_bars["volume"].sum())
        avg_base  = float(baseline_bars["volume"].mean())
        if avg_base <= 0:
            continue
        ratio = vol_last / avg_base
        results.append({
            "symbol":        sym,
            "vol_last10min": vol_last,
            "avg_vol_20bars": round(avg_base, 2),
            "vol_ratio_eod": round(ratio, 4),
        })

    df = pd.DataFrame(results)
    log.info("EOD vol computed for %d symbols.", len(df))
    return df


# ── Signal evaluation ─────────────────────────────────────────────────────────
def evaluate(universe: pd.DataFrame, prev_ohlcv: pd.DataFrame,
             eod_vol: pd.DataFrame, today_bars: pd.DataFrame,
             atr: pd.DataFrame) -> list:
    """
    Merge all data, evaluate C1/C2/C3, return list of signal dicts.
    Target is ATR-based: entry + ATR_TARGET_MULT × ATR(14).
    """
    # Merge everything on symbol
    df = universe.merge(prev_ohlcv, on="symbol", how="inner")
    df = df.merge(eod_vol,   on="symbol", how="inner")
    df = df.merge(today_bars, on="symbol", how="inner")
    df = df.merge(atr, on="symbol", how="left")   # left: keep signal even if ATR missing

    # Cast to float for comparisons
    for col in ["prev_open", "prev_close", "prev_high", "prev_low",
                "open_0920", "close_0930"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    df = df.dropna(subset=["prev_open", "prev_close", "prev_high", "prev_low",
                            "close_0930"])

    signals = []
    for _, r in df.iterrows():
        # C1: EOD volume surge (same for both directions — high EOD vol = institutional activity)
        c1 = r["vol_ratio_eod"] >= EOD_VOL_MULTIPLIER
        if not c1:
            continue

        atr14_raw = float(r["atr14"]) if pd.notna(r.get("atr14")) else None
        atr14     = atr14_raw if atr14_raw and atr14_raw > 0 else None

        prev_high  = round(float(r["prev_high"]),  4)
        prev_low   = round(float(r["prev_low"]),   4)
        range_risk = prev_high - prev_low

        base = {
            "symbol":         r["symbol"],
            "signal_dt":      r["signal_dt"],
            "open_price":     round(float(r["open_0920"]), 4) if pd.notna(r["open_0920"]) else None,
            "close_price":    round(float(r["close_0930"]), 4),
            "prev_date":      r["prev_date"],
            "prev_open":      round(float(r["prev_open"]),  4),
            "prev_close":     round(float(r["prev_close"]), 4),
            "prev_high":      prev_high,
            "prev_low":       prev_low,
            "vol_last10min":  int(r["vol_last10min"]),
            "avg_vol_20bars": float(r["avg_vol_20bars"]),
            "vol_ratio_eod":  round(float(r["vol_ratio_eod"]), 4),
            "del_ratio":      round(float(r["del_ratio"]), 4),
            "atr14":          round(atr14, 4) if atr14 else None,
            "sector":         r.get("sector", ""),
            "index_label":    r.get("index_label", ""),
        }

        # ── BREAKOUT: C2=prev bullish, C3=close > prev_high ──────────────────
        c2_bo = r["prev_close"] > r["prev_open"]
        c3_bo = r["close_0930"] > prev_high
        pct_bo = (float(r["close_0930"]) - prev_high) / prev_high * 100 if prev_high > 0 else None
        if c2_bo and c3_bo and (pct_bo is None or pct_bo <= MAX_PCT_FROM_KEY):
            entry  = prev_high
            stop   = prev_low
            risk   = entry - stop
            target = round(entry + ATR_TARGET_MULT * atr14, 4) if atr14 else round(entry + 1.5 * risk, 4)
            rr     = round((target - entry) / risk, 2) if risk > 0 else None
            signals.append({**base,
                "signal_type":       "breakout",
                "entry_price":       entry,
                "stop_loss":         stop,
                "target_price":      target,
                "risk_reward":       rr,
                "pct_from_key_level": round(pct_bo, 4) if pct_bo is not None else None,
            })

        # ── BREAKDOWN: C2=prev bearish, C3=close < prev_low ──────────────────
        c2_bd = r["prev_close"] < r["prev_open"]
        c3_bd = r["close_0930"] < prev_low
        pct_bd = (prev_low - float(r["close_0930"])) / prev_low * 100 if prev_low > 0 else None
        if c2_bd and c3_bd and (pct_bd is None or pct_bd <= MAX_PCT_FROM_KEY):
            entry  = prev_low
            stop   = prev_high
            risk   = stop - entry   # positive: distance from entry to stop
            target = round(entry - ATR_TARGET_MULT * atr14, 4) if atr14 else round(entry - 1.5 * risk, 4)
            rr     = round((entry - target) / risk, 2) if risk > 0 else None
            signals.append({**base,
                "signal_type":       "breakdown",
                "entry_price":       entry,
                "stop_loss":         stop,
                "target_price":      target,
                "risk_reward":       rr,
                "pct_from_key_level": round(pct_bd, 4) if pct_bd is not None else None,
            })

    return signals


# ── DB write ──────────────────────────────────────────────────────────────────
UPSERT_SQL = """
INSERT INTO swing_intraday_signals (
    symbol, signal_dt, open_price, close_price,
    prev_date, prev_open, prev_close, prev_high, prev_low,
    vol_last10min, avg_vol_20bars, vol_ratio_eod,
    del_ratio, atr14, signal_type, entry_price, stop_loss, target_price,
    risk_reward, pct_from_key_level, sector, index_label
) VALUES (
    %(symbol)s, %(signal_dt)s, %(open_price)s, %(close_price)s,
    %(prev_date)s, %(prev_open)s, %(prev_close)s, %(prev_high)s, %(prev_low)s,
    %(vol_last10min)s, %(avg_vol_20bars)s, %(vol_ratio_eod)s,
    %(del_ratio)s, %(atr14)s, %(signal_type)s, %(entry_price)s, %(stop_loss)s, %(target_price)s,
    %(risk_reward)s, %(pct_from_key_level)s, %(sector)s, %(index_label)s
) ON DUPLICATE KEY UPDATE
    close_price         = VALUES(close_price),
    signal_type         = VALUES(signal_type),
    atr14               = VALUES(atr14),
    entry_price         = VALUES(entry_price),
    stop_loss           = VALUES(stop_loss),
    target_price        = VALUES(target_price),
    risk_reward         = VALUES(risk_reward),
    vol_ratio_eod       = VALUES(vol_ratio_eod),
    pct_from_key_level  = VALUES(pct_from_key_level)
"""


def upsert_signals(conn, signals: list, dry_run: bool) -> int:
    if not signals:
        return 0
    if dry_run:
        log.info("[DRY RUN] Would write %d signals.", len(signals))
        for s in signals:
            log.info("  %s  eod_vol_ratio=%.2f  close=%.2f  prev_high=%.2f  entry=%.2f  stop=%.2f  target=%.2f",
                     s["symbol"], s["vol_ratio_eod"], s["close_price"],
                     s["prev_high"], s["entry_price"], s["stop_loss"], s["target_price"])
        return 0
    cursor = conn.cursor()
    cursor.executemany(UPSERT_SQL, signals)
    conn.commit()
    n = cursor.rowcount
    cursor.close()
    return n


# ── Main ──────────────────────────────────────────────────────────────────────
def main():
    load_dotenv()

    parser = argparse.ArgumentParser(description="NSE Swing-Intraday Signals")
    parser.add_argument("--dry-run", action="store_true",
                        help="Evaluate conditions but do not write to DB")
    args = parser.parse_args()

    log.info("=" * 60)
    log.info("NSE Swing-Intraday Signals  dry_run=%s", args.dry_run)
    log.info("=" * 60)

    conn = get_conn()
    ensure_table(conn)

    # Load all data
    universe   = load_universe(conn)
    if universe.empty:
        log.warning("Universe is empty — no stocks with del_ratio >= %.1f. Exiting.", DEL_RATIO_MIN)
        conn.close()
        return

    prev_ohlcv = load_prev_day_ohlcv(conn)
    atr        = load_atr(conn)
    prev_5m    = load_prev_day_5m(conn)
    today_bars = load_todays_0930(conn)
    conn.close()

    if today_bars.empty:
        log.warning("Today's 09:30 bar not available yet — try again after 09:35 IST.")
        return

    # Compute C1 data
    eod_vol = compute_eod_vol(prev_5m)
    if eod_vol.empty:
        log.warning("No EOD vol data available for previous day.")
        return

    # Evaluate conditions
    signals = evaluate(universe, prev_ohlcv, eod_vol, today_bars, atr)

    log.info("Signals fired: %d", len(signals))
    bo = [s for s in signals if s["signal_type"] == "breakout"]
    bd = [s for s in signals if s["signal_type"] == "breakdown"]
    log.info("  Breakouts: %d  Breakdowns: %d", len(bo), len(bd))
    for s in signals:
        log.info("  ✓ [%s] %s  C1=%.2fx  entry=%.2f  stop=%.2f  target=%.2f  RR=%.2f",
                 s["signal_type"].upper()[:2], s["symbol"], s["vol_ratio_eod"],
                 s["entry_price"], s["stop_loss"], s["target_price"], s["risk_reward"] or 0)

    if not signals:
        log.info("No swing-intraday signals today.")

    # Write
    conn = get_conn()
    n = upsert_signals(conn, signals, args.dry_run)
    conn.close()
    log.info("Done. Signals written: %d", n)


if __name__ == "__main__":
    main()