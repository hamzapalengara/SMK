"""
nse_intraday_signals.py
───────────────────────
Computes intraday breakdown AND breakout signals using 15-minute OHLCV data.
Runs every 15 minutes during market hours (via run_intraday_if_market.sh).

UNIVERSE (pre-filter applied before signal evaluation):
  U1. Avg Traded Value (20D) >= 50 Cr
  U2. ATR(14) / close >= 1%  (sufficient intraday range)
  U3. First-bar traded value >= 10 Cr  (early liquidity)

GAP FILTER (per signal type):
  Both     : abs(gap) <= 2.0%  (overnight move must be modest — intraday action drives the signal)
  Both     : hard-exclude abs(gap) > 6%  (extreme gap-and-run, too risky)

BREAKDOWN conditions (ALL must be true):
  C1. BREAKDOWN       : Latest close < Opening-range low  (09:30 bar's low)
  C2. SECTOR WEAK     : Sector avg % < sector avg ORL% (sector below its OR low)
  C3. RELATIVE WEAK   : Stock % from open < Sector % from open - 0.3
  C4. PARTICIPATION   : Sector A/D ratio < 1.2  AND  sector % positive <= 40%
  C5. VOLUME          : Current bar volume > 1.5x 20-bar historical avg
  C6. MOMENTUM        : Stock % from open > -6%  (not already oversold)
  C7. VWAP POSITION   : close < VWAP  (stock trading below VWAP — bearish)

BREAKOUT conditions (ALL must be true):
  C1. BREAKOUT        : Latest close > Opening-range high (09:30 bar's high)
  C2. SECTOR STRONG   : Sector avg % > sector avg ORH% (sector above its OR high)
  C3. RELATIVE STRONG : Stock % from open > Sector % from open + 0.3
  C4. PARTICIPATION   : Sector A/D ratio > 1.2  AND  sector % positive >= 60%
  C5. VOLUME          : Current bar volume > 1.5x 20-bar historical avg
  C6. MOMENTUM        : Stock % from open < 6%  (not already overbought)
  C7. VWAP POSITION   : close > VWAP  AND  (close-VWAP)/VWAP < 1%  (near, not extended)

Output  : intraday_signals table — completely separate from stock_signals.
          No impact on swing signal pipeline.

Usage:
    python3 nse_intraday_signals.py
    python3 nse_intraday_signals.py --dry-run
    python3 nse_intraday_signals.py --replay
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
        logging.FileHandler("nse_intraday_signals.log", encoding="utf-8"),
    ],
)
log = logging.getLogger(__name__)

# ── Thresholds ────────────────────────────────────────────────────────────────
# Universe
AVG_TURNOVER_MIN_LACS   = 5000   # 20D avg daily turnover >= 50 Cr (1 Cr = 100 lakhs)
INTRADAY_VALUE_MIN_CR   = 10     # first-bar traded value >= 10 Cr (= 1e7 rupees)
ATR_MIN_PCT             = 1.0    # ATR(14)/close >= 1% (adequate daily range)

# Gap filter
GAP_MIN_PCT             = 0.5    # abs gap must be >= 0.5%
GAP_MAX_PCT             = 4.0    # abs gap must be <= 4.0%
GAP_EXTREME_PCT         = 4.0    # hard-exclude if abs(gap) > 4% (same as GAP_MAX_PCT — early exit for performance)

# Relative strength buffer
SECTOR_RS_BUFFER        = 0.3    # stock must outperform/underperform sector by >= 0.3%

# VWAP
VWAP_MAX_DIST_PCT       = 1.0    # retained for reference only — 1% cap removed, now just close > VWAP

# Volume
VOLUME_RATIO_MIN        = 5.0    # volume > 5.0x 20-bar avg  (both signals)

# Market breadth
BREAKOUT_ADV_DEC_MIN    = 1.2    # breakout:  sector A/D ratio > 1.2
ADV_DEC_MAX             = 1.2    # breakdown: sector A/D ratio < 1.2
SECTOR_PCT_POSITIVE_MIN = 0.60   # breakout:  >= 60% of sector stocks positive
SECTOR_PCT_POSITIVE_MAX = 0.40   # breakdown: <= 40% of sector stocks positive

# Momentum cap
MOMENTUM_FLOOR          = -6.0   # breakdown: % from open > -6%
BREAKOUT_MOMENTUM_CAP   = 6.0    # breakout:  % from open < 6%


# ── DDL ───────────────────────────────────────────────────────────────────────
CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS intraday_signals (
    symbol               VARCHAR(20)   NOT NULL,
    signal_dt            DATETIME      NOT NULL,
    signal_type          VARCHAR(20)   NOT NULL DEFAULT 'breakdown',
    close_price          DECIMAL(14,4),
    open_price           DECIMAL(14,4),
    gap_pct              DECIMAL(8,4),
    pct_from_open        DECIMAL(8,4),
    opening_range_low    DECIMAL(14,4),
    opening_range_high   DECIMAL(14,4),
    sector               VARCHAR(100),
    sector_pct_from_open DECIMAL(8,4),
    sector_orl_pct       DECIMAL(8,4),
    sector_orh_pct       DECIMAL(8,4),
    adv_dec_ratio        DECIMAL(8,4),
    sector_pct_positive  DECIMAL(8,4),
    volume               BIGINT,
    avg_volume_20        BIGINT,
    avg_turnover_lacs    DECIMAL(12,2),
    volume_ratio         DECIMAL(8,4),
    prev_day_low         DECIMAL(14,4),
    dist_to_support      DECIMAL(8,4),
    prev_day_high        DECIMAL(14,4),
    dist_to_resistance   DECIMAL(8,4),
    vwap                 DECIMAL(14,4),
    atr14                DECIMAL(14,4),
    first_bar_value_cr   DECIMAL(10,2),
    entry_price          DECIMAL(14,4),
    stop_loss            DECIMAL(14,4),
    target_price         DECIMAL(14,4),
    PRIMARY KEY (symbol, signal_dt),
    INDEX idx_signal_dt (signal_dt DESC)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
"""

# Columns added after initial deployment — silently ignored if already present
ALTER_TABLE_SQLS = [
    "ALTER TABLE intraday_signals ADD COLUMN opening_range_high  DECIMAL(14,4) AFTER opening_range_low",
    "ALTER TABLE intraday_signals ADD COLUMN prev_day_high       DECIMAL(14,4) AFTER prev_day_low",
    "ALTER TABLE intraday_signals ADD COLUMN dist_to_resistance  DECIMAL(8,4)  AFTER dist_to_support",
    "ALTER TABLE intraday_signals ADD COLUMN vwap                DECIMAL(14,4) AFTER dist_to_resistance",
    "ALTER TABLE intraday_signals ADD COLUMN sector_orl_pct      DECIMAL(8,4)  AFTER sector_pct_from_open",
    "ALTER TABLE intraday_signals ADD COLUMN sector_orh_pct      DECIMAL(8,4)  AFTER sector_orl_pct",
    "ALTER TABLE intraday_signals ADD COLUMN gap_pct             DECIMAL(8,4)  AFTER open_price",
    "ALTER TABLE intraday_signals ADD COLUMN avg_turnover_lacs   DECIMAL(12,2) AFTER avg_volume_20",
    "ALTER TABLE intraday_signals ADD COLUMN sector_pct_positive DECIMAL(8,4)  AFTER adv_dec_ratio",
    "ALTER TABLE intraday_signals ADD COLUMN first_bar_value_cr  DECIMAL(10,2) AFTER avg_turnover_lacs",
    "ALTER TABLE intraday_signals ADD COLUMN atr14               DECIMAL(14,4) AFTER vwap",
    "ALTER TABLE intraday_signals ADD COLUMN entry_price         DECIMAL(14,4) AFTER first_bar_value_cr",
    "ALTER TABLE intraday_signals ADD COLUMN stop_loss           DECIMAL(14,4) AFTER entry_price",
    "ALTER TABLE intraday_signals ADD COLUMN target_price        DECIMAL(14,4) AFTER stop_loss",
]

UPSERT_SQL = """
INSERT INTO intraday_signals (
    symbol, signal_dt, signal_type,
    close_price, open_price, gap_pct, pct_from_open,
    opening_range_low, opening_range_high,
    sector, sector_pct_from_open, sector_orl_pct, sector_orh_pct,
    adv_dec_ratio, sector_pct_positive,
    volume, avg_volume_20, avg_turnover_lacs, volume_ratio,
    prev_day_low, dist_to_support,
    prev_day_high, dist_to_resistance,
    vwap, atr14, first_bar_value_cr,
    entry_price, stop_loss, target_price
) VALUES (
    %(symbol)s, %(signal_dt)s, %(signal_type)s,
    %(close_price)s, %(open_price)s, %(gap_pct)s, %(pct_from_open)s,
    %(opening_range_low)s, %(opening_range_high)s,
    %(sector)s, %(sector_pct_from_open)s, %(sector_orl_pct)s, %(sector_orh_pct)s,
    %(adv_dec_ratio)s, %(sector_pct_positive)s,
    %(volume)s, %(avg_volume_20)s, %(avg_turnover_lacs)s, %(volume_ratio)s,
    %(prev_day_low)s, %(dist_to_support)s,
    %(prev_day_high)s, %(dist_to_resistance)s,
    %(vwap)s, %(atr14)s, %(first_bar_value_cr)s,
    %(entry_price)s, %(stop_loss)s, %(target_price)s
)
ON DUPLICATE KEY UPDATE
    signal_type          = VALUES(signal_type),
    close_price          = VALUES(close_price),
    gap_pct              = VALUES(gap_pct),
    pct_from_open        = VALUES(pct_from_open),
    sector_pct_from_open = VALUES(sector_pct_from_open),
    sector_orl_pct       = VALUES(sector_orl_pct),
    sector_orh_pct       = VALUES(sector_orh_pct),
    adv_dec_ratio        = VALUES(adv_dec_ratio),
    sector_pct_positive  = VALUES(sector_pct_positive),
    volume               = VALUES(volume),
    volume_ratio         = VALUES(volume_ratio),
    avg_turnover_lacs    = VALUES(avg_turnover_lacs),
    dist_to_support      = VALUES(dist_to_support),
    dist_to_resistance   = VALUES(dist_to_resistance),
    vwap                 = VALUES(vwap),
    atr14                = VALUES(atr14),
    first_bar_value_cr   = VALUES(first_bar_value_cr),
    entry_price          = VALUES(entry_price),
    stop_loss            = VALUES(stop_loss),
    target_price         = VALUES(target_price);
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
    for sql in ALTER_TABLE_SQLS:
        try:
            cursor.execute(sql)
        except mysql.connector.Error:
            pass
    conn.commit()
    cursor.close()


# ── Data loading ──────────────────────────────────────────────────────────────
def load_todays_5m(conn) -> pd.DataFrame:
    """Load all 5m bars for today with sector info."""
    cursor = conn.cursor(dictionary=True)
    cursor.execute("""
        SELECT i.symbol, i.dt, i.open, i.high, i.low, i.close, i.volume,
               COALESCE(m.sector, '') AS sector
        FROM intraday_ohlcv i
        LEFT JOIN (
            SELECT symbol, MAX(sector) AS sector
            FROM nse_index_map
            WHERE sector IS NOT NULL AND sector != ''
            GROUP BY symbol
        ) m ON i.symbol = m.symbol
        WHERE i.tf = '5m'
          AND DATE(i.dt) = CURDATE()
        ORDER BY i.symbol, i.dt
    """)
    rows = cursor.fetchall()
    cursor.close()
    log.info("Loaded %d 5m bars for today (%d symbols).",
             len(rows), len({r["symbol"] for r in rows}))
    return pd.DataFrame(rows)


def load_todays_signaled_symbols(conn) -> set:
    """Return symbols that already have a signal recorded for today."""
    cursor = conn.cursor()
    cursor.execute("""
        SELECT DISTINCT symbol FROM intraday_signals
        WHERE DATE(signal_dt) = CURDATE()
    """)
    rows = cursor.fetchall()
    cursor.close()
    already_signaled = {r[0] for r in rows}
    log.info("Symbols already signaled today: %d", len(already_signaled))
    return already_signaled


def load_prev_day_lows(conn) -> dict:
    """Previous trading day's low price per symbol."""
    cursor = conn.cursor(dictionary=True)
    cursor.execute("""
        SELECT symbol, low_price AS prev_low
        FROM nse_bhav_data
        WHERE series = 'EQ'
          AND trade_date = (
              SELECT MAX(trade_date) FROM nse_bhav_data
              WHERE series = 'EQ' AND trade_date < CURDATE()
          )
          AND low_price IS NOT NULL
    """)
    rows = cursor.fetchall()
    cursor.close()
    log.info("Loaded prev-day lows for %d symbols.", len(rows))
    return {r["symbol"]: float(r["prev_low"]) for r in rows}


def load_prev_day_highs(conn) -> dict:
    """Previous trading day's high price per symbol."""
    cursor = conn.cursor(dictionary=True)
    cursor.execute("""
        SELECT symbol, high_price AS prev_high
        FROM nse_bhav_data
        WHERE series = 'EQ'
          AND trade_date = (
              SELECT MAX(trade_date) FROM nse_bhav_data
              WHERE series = 'EQ' AND trade_date < CURDATE()
          )
          AND high_price IS NOT NULL
    """)
    rows = cursor.fetchall()
    cursor.close()
    log.info("Loaded prev-day highs for %d symbols.", len(rows))
    return {r["symbol"]: float(r["prev_high"]) for r in rows}


def load_prev_closes(conn) -> dict:
    """Previous trading day's close price per symbol (for gap calculation)."""
    cursor = conn.cursor(dictionary=True)
    cursor.execute("""
        SELECT symbol, close_price AS prev_close
        FROM nse_bhav_data
        WHERE series = 'EQ'
          AND trade_date = (
              SELECT MAX(trade_date) FROM nse_bhav_data
              WHERE series = 'EQ' AND trade_date < CURDATE()
          )
          AND close_price IS NOT NULL
    """)
    rows = cursor.fetchall()
    cursor.close()
    log.info("Loaded prev-day closes for %d symbols.", len(rows))
    return {r["symbol"]: float(r["prev_close"]) for r in rows}


def load_avg_volume_20(conn) -> dict:
    """20-bar historical 5m avg volume per symbol (excludes today)."""
    cursor = conn.cursor(dictionary=True)
    cursor.execute("""
        SELECT symbol, ROUND(AVG(volume)) AS avg_vol
        FROM (
            SELECT symbol, volume,
                   ROW_NUMBER() OVER (PARTITION BY symbol ORDER BY dt DESC) AS rn
            FROM intraday_ohlcv
            WHERE tf = '5m'
              AND DATE(dt) < CURDATE()
              AND volume IS NOT NULL AND volume > 0
        ) ranked
        WHERE rn <= 20
        GROUP BY symbol
    """)
    rows = cursor.fetchall()
    cursor.close()
    log.info("Loaded avg volume for %d symbols.", len(rows))
    return {r["symbol"]: float(r["avg_vol"]) for r in rows}


def load_avg_turnover(conn) -> dict:
    """20-day avg daily turnover in lakhs per symbol (universe filter: >= 5000 lacs = 50 Cr)."""
    cursor = conn.cursor(dictionary=True)
    cursor.execute("""
        SELECT symbol, AVG(turnover_lacs) AS avg_turnover
        FROM (
            SELECT symbol, turnover_lacs,
                   ROW_NUMBER() OVER (PARTITION BY symbol ORDER BY trade_date DESC) AS rn
            FROM nse_bhav_data
            WHERE series = 'EQ'
              AND trade_date < CURDATE()
              AND turnover_lacs IS NOT NULL AND turnover_lacs > 0
        ) ranked
        WHERE rn <= 20
        GROUP BY symbol
    """)
    rows = cursor.fetchall()
    cursor.close()
    log.info("Loaded avg turnover for %d symbols.", len(rows))
    return {r["symbol"]: float(r["avg_turnover"]) for r in rows}


def load_atr14(conn) -> dict:
    """14-day simple ATR (avg of daily high-low range) per symbol."""
    cursor = conn.cursor(dictionary=True)
    cursor.execute("""
        SELECT symbol, AVG(high_price - low_price) AS atr14
        FROM (
            SELECT symbol, high_price, low_price,
                   ROW_NUMBER() OVER (PARTITION BY symbol ORDER BY trade_date DESC) AS rn
            FROM nse_bhav_data
            WHERE series = 'EQ'
              AND trade_date < CURDATE()
              AND high_price IS NOT NULL AND low_price IS NOT NULL
        ) ranked
        WHERE rn <= 14
        GROUP BY symbol
    """)
    rows = cursor.fetchall()
    cursor.close()
    log.info("Loaded ATR(14) for %d symbols.", len(rows))
    return {r["symbol"]: float(r["atr14"]) for r in rows}


# ── Signal computation ────────────────────────────────────────────────────────
def compute_per_stock(df: pd.DataFrame) -> pd.DataFrame:
    """
    Reduce each symbol's bars to one summary row using 5m bars.

    5m bar sequence (pre-open 09:15 IEP excluded, real trading from 09:20):
      - 09:20 bar : first real 5m bar
      - 09:25 bar : second 5m bar
      → Opening range = high/low across 09:20 + 09:25 bars (first 10 min of trading)
      - 09:30 bar : SIGNAL bar — first bar after opening range closes

    Fields produced:
      - open_price           : open of 09:20 bar (first real traded price)
      - opening_range_low    : lowest low  of 09:20 + 09:25 bars
      - opening_range_high   : highest high of 09:20 + 09:25 bars
      - orl_pct / orh_pct    : OR levels as % from open (used for sector stats)
      - close_price          : close of 09:30 bar (signal evaluation bar)
      - volume               : volume of 09:30 bar
      - pct_from_open        : % change from 09:20 open to 09:30 close
      - intraday_swing_low   : min low across all today's bars so far
      - vwap                 : cumulative VWAP across all today's bars
      - first_bar_value_cr   : 09:20 + 09:25 combined turnover in Cr (liquidity gate)

    Timing:
      09:29 → 09:25 bar closes, opening range is complete
      09:34 → 09:30 signal bar closes
      09:49 → yfinance has 09:30 bar (~15 min lag)
      09:50 → cron fires, signals visible on dashboard
    """
    records = []
    for symbol, grp in df.groupby("symbol"):
        grp = grp.sort_values("dt").reset_index(drop=True)

        # Need at least 3 bars: 09:20 + 09:25 (OR) + 09:30 (signal)
        if len(grp) < 3:
            continue

        bar_0920 = grp.iloc[0]   # 09:20 — first real bar
        bar_0925 = grp.iloc[1]   # 09:25 — second bar

        # Explicitly find the 09:30 bar — do NOT use iloc[-1] as more bars
        # may already exist in DB when this script runs
        signal_bars = grp[grp["dt"].apply(
            lambda x: (x.strftime("%H:%M") if hasattr(x, "strftime") else str(x)[11:16]) == "09:30"
        )]
        if signal_bars.empty:
            continue
        latest = signal_bars.iloc[0]

        open_px = bar_0920["open"]
        # Opening range = combined high/low of first two 5m bars
        orl     = min(float(bar_0920["low"]),  float(bar_0925["low"]))
        orh     = max(float(bar_0920["high"]), float(bar_0925["high"]))
        close   = latest["close"]
        vol     = latest["volume"]

        if not open_px or float(open_px) == 0:
            continue
        if pd.isna(close) or pd.isna(vol):
            continue

        open_f  = float(open_px)
        pct     = (float(close) - open_f) / open_f * 100
        orl_pct = (orl - open_f) / open_f * 100
        orh_pct = (orh - open_f) / open_f * 100

        intraday_swing_low = float(grp["low"].astype(float).min())

        # VWAP: cumulative up to and including the 09:30 signal bar only.
        # Using all available bars would cause VWAP to drift as the day progresses,
        # making late re-runs produce different C7 results than the 09:50 cron run.
        vwap_grp  = grp[grp["dt"] <= latest["dt"]]
        highs     = vwap_grp["high"].astype(float)
        lows      = vwap_grp["low"].astype(float)
        closes_v  = vwap_grp["close"].astype(float)
        vols      = vwap_grp["volume"].astype(float)
        typical   = (highs + lows + closes_v) / 3
        total_vol = vols.sum()
        vwap = round((typical * vols).sum() / total_vol, 4) if total_vol > 0 else None

        # Opening range bars combined turnover in Cr (liquidity gate)
        or_vol     = float(bar_0920["volume"]) + float(bar_0925["volume"])
        or_typical = (orl + orh + float(bar_0925["close"])) / 3
        first_bar_value_cr = round(or_vol * or_typical / 1e7, 2)

        # bar_direction: 1 if 09:30 bar closed up (close > open), else 0
        # Used for adv_dec_ratio so reversal days (gap-down then recover) are handled correctly
        bar_up = 1 if float(close) > float(latest["open"]) else 0

        records.append({
            "symbol":               symbol,
            "dt":                   latest["dt"],        # 09:30 — when signal fires
            "open_price":           open_f,               # 09:20 bar open
            "opening_range_low":    orl,                  # lowest low of 09:20+09:25
            "opening_range_high":   orh,                  # highest high of 09:20+09:25
            "orl_pct":              round(orl_pct, 4),
            "orh_pct":              round(orh_pct, 4),
            "close_price":          float(close),         # 09:30 bar close
            "volume":               int(vol),              # 09:30 bar volume
            "sector":               latest["sector"],
            "pct_from_open":        round(pct, 4),
            "bar_up":               bar_up,               # 09:30 bar direction
            "intraday_swing_low":   intraday_swing_low,
            "vwap":                 vwap,
            "first_bar_value_cr":   first_bar_value_cr,
        })

    return pd.DataFrame(records)


def add_sector_stats(df: pd.DataFrame) -> pd.DataFrame:
    """
    For each row, attach:
      - sector_pct_from_open  : mean % from open of all stocks in same sector
      - sector_orl_pct        : mean ORL % — sector's collective opening range low
      - sector_orh_pct        : mean ORH % — sector's collective opening range high
      - adv_dec_ratio         : advances / max(declines, 1) within sector
      - sector_pct_positive   : fraction of sector stocks with pct_from_open > 0
    """
    if df.empty:
        return df

    has_sector = df[df["sector"] != ""].copy()
    if has_sector.empty:
        df["sector_pct_from_open"] = None
        df["sector_orl_pct"]       = None
        df["sector_orh_pct"]       = None
        df["adv_dec_ratio"]        = None
        df["sector_pct_positive"]  = None
        return df

    grp        = has_sector.groupby("sector")["pct_from_open"]
    sector_pct = grp.mean()
    # Use 09:30 bar direction (close > open) for adv/dec — avoids gap-open distortion
    bar_grp    = has_sector.groupby("sector")["bar_up"]
    sector_adv = bar_grp.apply(lambda x: (x == 1).sum())
    sector_dec = bar_grp.apply(lambda x: (x == 0).sum())
    sector_adr = (sector_adv / sector_dec.clip(lower=1)).rename("adv_dec_ratio")
    sector_pos = grp.apply(lambda x: (x > 0).mean()).rename("sector_pct_positive")
    sector_orl = has_sector.groupby("sector")["orl_pct"].mean().rename("sector_orl_pct")
    sector_orh = has_sector.groupby("sector")["orh_pct"].mean().rename("sector_orh_pct")

    stats = pd.concat(
        [sector_pct.rename("sector_pct_from_open"), sector_orl, sector_orh,
         sector_adr, sector_pos], axis=1
    ).reset_index()

    df = df.merge(stats, on="sector", how="left")
    return df


def evaluate_conditions(
    df: pd.DataFrame,
    prev_lows: dict,
    prev_highs: dict,
    avg_vols: dict,
    prev_closes: dict,
    avg_turnover: dict,
    atr14: dict,
) -> list:
    """
    Evaluate BREAKDOWN and BREAKOUT conditions for every stock.
    Both signal types are checked independently.
    """
    signals = []

    for _, row in df.iterrows():
        sym   = row["symbol"]
        close = row["close_price"]
        orl   = row["opening_range_low"]
        orh   = row["opening_range_high"]
        pct   = row["pct_from_open"]
        vol   = row["volume"]
        vwap  = row.get("vwap")

        sector_pct         = row.get("sector_pct_from_open")
        sector_orl_pct     = row.get("sector_orl_pct")
        sector_orh_pct     = row.get("sector_orh_pct")
        adv_dec            = row.get("adv_dec_ratio")
        sector_pct_pos     = row.get("sector_pct_positive")
        first_bar_value_cr = row.get("first_bar_value_cr", 0)

        prev_low       = prev_lows.get(sym)
        prev_high      = prev_highs.get(sym)
        avg_vol        = avg_vols.get(sym)
        prev_close     = prev_closes.get(sym)
        avg_turn       = avg_turnover.get(sym)
        atr14_val      = atr14.get(sym)
        intraday_swing_low = row.get("intraday_swing_low")

        volume_ratio = vol / avg_vol if avg_vol else None

        # ── Universe gates (same for both signal types) ───────────────────────

        # U1: avg traded value >= 50 Cr
        if avg_turn is None or avg_turn < AVG_TURNOVER_MIN_LACS:
            continue  # skip illiquid symbols

        # U2: ATR(14)/close >= 1% (allow through if no ATR data — new listing)
        atr_ok = (atr14_val is None) or (atr14_val / close * 100 >= ATR_MIN_PCT)
        if not atr_ok:
            continue

        # U3: first-bar traded value stored for reference (gate removed — covered by U1 turnover)

        # ── Gap calculation ───────────────────────────────────────────────────
        gap_pct = None
        if prev_close:
            gap_pct = (row["open_price"] - prev_close) / prev_close * 100
            # Hard-exclude extreme gaps regardless of signal type
            if abs(gap_pct) > GAP_EXTREME_PCT:
                continue

        # ── Proximity metrics ─────────────────────────────────────────────────
        support_candidates = []
        if prev_low and prev_low < close:
            support_candidates.append(prev_low)
        if intraday_swing_low and intraday_swing_low < close:
            support_candidates.append(intraday_swing_low)
        nearest_support    = max(support_candidates) if support_candidates else None
        dist_to_support    = (close - nearest_support) / close if nearest_support else None
        dist_to_resistance = (prev_high - close) / close if prev_high else None

        dt_val = row["dt"]
        dt_str = dt_val.strftime("%Y-%m-%d %H:%M:%S") if hasattr(dt_val, "strftime") else str(dt_val)

        base = {
            "symbol":               sym,
            "signal_dt":            dt_str,
            "close_price":          round(close, 4),
            "open_price":           round(row["open_price"], 4),
            "gap_pct":              round(gap_pct, 4) if gap_pct is not None else None,
            "pct_from_open":        round(pct, 4),
            "opening_range_low":    round(orl, 4),
            "opening_range_high":   round(orh, 4),
            "sector":               row["sector"] or "",
            "sector_pct_from_open": round(float(sector_pct), 4)     if pd.notna(sector_pct)     else None,
            "sector_orl_pct":       round(float(sector_orl_pct), 4) if pd.notna(sector_orl_pct) else None,
            "sector_orh_pct":       round(float(sector_orh_pct), 4) if pd.notna(sector_orh_pct) else None,
            "adv_dec_ratio":        round(float(adv_dec), 4)         if pd.notna(adv_dec)         else None,
            "sector_pct_positive":  round(float(sector_pct_pos), 4) if pd.notna(sector_pct_pos) else None,
            "volume":               vol,
            "avg_volume_20":        int(avg_vol) if avg_vol else None,
            "avg_turnover_lacs":    round(avg_turn, 2) if avg_turn else None,
            "volume_ratio":         round(volume_ratio, 4) if volume_ratio else None,
            "prev_day_low":         round(prev_low,  4) if prev_low  else None,
            "prev_day_high":        round(prev_high, 4) if prev_high else None,
            "vwap":                 round(vwap, 4) if vwap else None,
            "atr14":                round(atr14_val, 4) if atr14_val else None,
            "first_bar_value_cr":   first_bar_value_cr,
        }

        # ── BREAKDOWN ─────────────────────────────────────────────────────────
        # Gap must be modest in either direction (-2% to +2%).
        # Stocks already down >2% overnight have made their move — intraday action should drive signal.
        bd_gap = (gap_pct is None) or (GAP_MIN_PCT <= abs(gap_pct) <= GAP_MAX_PCT)

        bd_c1 = close < orl
        bd_c2 = True  # Disabled: User spec does not require the entire sector index to break opening range bounds
        # bd_c2 = (pd.notna(sector_pct) and pd.notna(sector_orl_pct)
        #          and float(sector_pct) < float(sector_orl_pct))
        bd_c3 = pd.notna(sector_pct) and pct < float(sector_pct) - SECTOR_RS_BUFFER
        bd_c4 = (pd.notna(adv_dec) and float(adv_dec) < ADV_DEC_MAX
                 and (pd.isna(sector_pct_pos) or float(sector_pct_pos) <= SECTOR_PCT_POSITIVE_MAX))
        bd_c5 = volume_ratio is not None and volume_ratio > VOLUME_RATIO_MIN
        bd_c6 = pct > MOMENTUM_FLOOR
        bd_c7 = vwap is not None and close < vwap  # below VWAP — bearish

        if all([bd_gap, bd_c1, bd_c2, bd_c3, bd_c4, bd_c5, bd_c6, bd_c7]):
            bd_entry  = round(orl, 4)
            bd_stop   = round(orh, 4)
            bd_risk   = orh - orl
            bd_target = round(orl - 1.5 * bd_risk, 4)
            signals.append({**base,
                "signal_type":        "breakdown",
                "dist_to_support":    round(dist_to_support * 100, 4) if dist_to_support else None,
                "dist_to_resistance": None,
                "entry_price":        bd_entry,
                "stop_loss":          bd_stop,
                "target_price":       bd_target,
            })

        # ── BREAKOUT ──────────────────────────────────────────────────────────
        # Gap must be modest in either direction (-2% to +2%).
        # Stocks already up >2% overnight have made their move — intraday action should drive signal.
        bo_gap = (gap_pct is None) or (GAP_MIN_PCT <= abs(gap_pct) <= GAP_MAX_PCT)

        bo_c1 = close > orh
        bo_c2 = True  # Disabled: User spec does not require the entire sector index to break opening range bounds
        # bo_c2 = (pd.notna(sector_pct) and pd.notna(sector_orh_pct)
        #          and float(sector_pct) > float(sector_orh_pct))
        bo_c3 = pd.notna(sector_pct) and pct > float(sector_pct) + SECTOR_RS_BUFFER
        bo_c4 = (pd.notna(adv_dec) and float(adv_dec) > BREAKOUT_ADV_DEC_MIN
                 and (pd.isna(sector_pct_pos) or float(sector_pct_pos) >= SECTOR_PCT_POSITIVE_MIN))
        bo_c5 = volume_ratio is not None and volume_ratio > VOLUME_RATIO_MIN
        bo_c6 = pct < BREAKOUT_MOMENTUM_CAP
        bo_c7 = vwap is not None and close > vwap

        if all([bo_gap, bo_c1, bo_c2, bo_c3, bo_c4, bo_c5, bo_c6, bo_c7]):
            bo_entry  = round(orh, 4)
            bo_stop   = round(orl, 4)
            bo_risk   = orh - orl
            bo_target = round(orh + 1.5 * bo_risk, 4)
            signals.append({**base,
                "signal_type":        "breakout",
                "dist_to_support":    None,
                "dist_to_resistance": round(dist_to_resistance * 100, 4) if dist_to_resistance else None,
                "entry_price":        bo_entry,
                "stop_loss":          bo_stop,
                "target_price":       bo_target,
            })

    return signals


# ── Diagnostics ───────────────────────────────────────────────────────────────
def generate_diagnostics(df: pd.DataFrame, prev_lows: dict, prev_highs: dict,
                         avg_vols: dict, prev_closes: dict, avg_turnover: dict,
                         atr14: dict):
    # Same logic as diag.py
    counts = {"total": 0,
              "bo_gap":0, "bo_c1":0, "bo_c2":0, "bo_c3":0, "bo_c4":0, "bo_c5":0, "bo_c6":0, "bo_c7":0,
              "bd_gap":0, "bd_c1":0, "bd_c2":0, "bd_c3":0, "bd_c4":0, "bd_c5":0, "bd_c6":0, "bd_c7":0}
    
    for _, row in df.iterrows():
        sym = row["symbol"]
        close = row["close_price"]
        orl = row["opening_range_low"]
        orh = row["opening_range_high"]
        pct = row["pct_from_open"]
        vol = row["volume"]
        vwap = row.get("vwap")
        sector_pct = row.get("sector_pct_from_open")
        sector_orl_pct = row.get("sector_orl_pct")
        sector_orh_pct = row.get("sector_orh_pct")
        adv_dec = row.get("adv_dec_ratio")
        sector_pct_pos = row.get("sector_pct_positive")
        prev_close = prev_closes.get(sym)
        avg_vol = avg_vols.get(sym)
        avg_turn = avg_turnover.get(sym)
        atr14_val = atr14.get(sym)

        if avg_turn is None or avg_turn < AVG_TURNOVER_MIN_LACS:
            continue
        if atr14_val is not None and atr14_val/close*100 < ATR_MIN_PCT:
            continue

        gap_pct = None
        if prev_close:
            gap_pct = (row["open_price"] - prev_close)/prev_close*100
            if abs(gap_pct) > GAP_EXTREME_PCT: continue

        counts["total"] += 1
        volume_ratio = vol / avg_vol if avg_vol else None

        bo_gap = (gap_pct is None) or (abs(gap_pct) <= GAP_MAX_PCT)
        bo_c1 = close > orh
        bo_c2 = True
        bo_c3 = pd.notna(sector_pct) and pct > float(sector_pct) + SECTOR_RS_BUFFER
        bo_c4 = (pd.notna(adv_dec) and float(adv_dec) > BREAKOUT_ADV_DEC_MIN and (pd.isna(sector_pct_pos) or float(sector_pct_pos) >= SECTOR_PCT_POSITIVE_MIN))
        bo_c5 = volume_ratio is not None and volume_ratio > VOLUME_RATIO_MIN
        bo_c6 = pct < BREAKOUT_MOMENTUM_CAP
        bo_c7 = vwap is not None and close > vwap

        if not bo_gap: counts["bo_gap"]+=1
        if not bo_c1: counts["bo_c1"]+=1
        if not bo_c2: counts["bo_c2"]+=1
        if not bo_c3: counts["bo_c3"]+=1
        if not bo_c4: counts["bo_c4"]+=1
        if not bo_c5: counts["bo_c5"]+=1
        if not bo_c6: counts["bo_c6"]+=1
        if not bo_c7: counts["bo_c7"]+=1

        bd_gap = (gap_pct is None) or (abs(gap_pct) <= GAP_MAX_PCT)
        bd_c1 = close < orl
        bd_c2 = True
        bd_c3 = pd.notna(sector_pct) and pct < float(sector_pct) - SECTOR_RS_BUFFER
        bd_c4 = (pd.notna(adv_dec) and float(adv_dec) < ADV_DEC_MAX and (pd.isna(sector_pct_pos) or float(sector_pct_pos) <= SECTOR_PCT_POSITIVE_MAX))
        bd_c5 = volume_ratio is not None and volume_ratio > VOLUME_RATIO_MIN
        bd_c6 = pct > MOMENTUM_FLOOR
        bd_c7 = vwap is not None and close < vwap

        if not bd_gap: counts["bd_gap"]+=1
        if not bd_c1: counts["bd_c1"]+=1
        if not bd_c2: counts["bd_c2"]+=1
        if not bd_c3: counts["bd_c3"]+=1
        if not bd_c4: counts["bd_c4"]+=1
        if not bd_c5: counts["bd_c5"]+=1
        if not bd_c6: counts["bd_c6"]+=1
        if not bd_c7: counts["bd_c7"]+=1

    # Dump JSON to local dir
    out_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "intraday_diagnostics.json")
    import json
    with open(out_path, "w") as f:
        json.dump(counts, f)
    log.info("Wrote intraday diagnostics to %s (Eligible: %d)", out_path, counts["total"])

# ── DB write ──────────────────────────────────────────────────────────────────
def upsert_signals(conn, signals: list, dry_run: bool) -> int:
    if not signals:
        log.info("No signals triggered this run.")
        return 0

    if dry_run:
        log.info("DRY RUN — %d signals would be written:", len(signals))
        for s in signals:
            log.info("  %-15s  [%-9s]  pct=%.2f%%  gap=%s%%  vol_ratio=%s  A/D=%s  vwap_dist=%s",
                     s["symbol"], s["signal_type"], s["pct_from_open"],
                     f"{s['gap_pct']:.2f}" if s["gap_pct"] is not None else "n/a",
                     f"{s['volume_ratio']:.2f}" if s["volume_ratio"] else "n/a",
                     f"{s['adv_dec_ratio']:.2f}" if s["adv_dec_ratio"] else "n/a",
                     f"{((s['close_price'] - s['vwap']) / s['vwap'] * 100):.2f}" if s["vwap"] else "n/a")
        return 0

    cursor = conn.cursor()
    cursor.executemany(UPSERT_SQL, signals)
    conn.commit()
    n = len(signals)
    cursor.close()
    return n


# ── Replay ────────────────────────────────────────────────────────────────────
def replay_today(df_raw: pd.DataFrame, prev_lows: dict, prev_highs: dict,
                 avg_vols: dict, prev_closes: dict, avg_turnover: dict,
                 atr14: dict) -> list:
    """
    Walk through each 15m timestamp of today in chronological order and
    evaluate conditions as if the cron had run at that moment.
    """
    unique_dts = sorted(df_raw["dt"].unique())
    log.info("Replaying %d timestamps from %s to %s",
             len(unique_dts), unique_dts[0], unique_dts[-1])

    all_signals = []
    fired = set()
    for current_dt in unique_dts:
        df_slice = df_raw[df_raw["dt"] <= current_dt].copy()
        df = compute_per_stock(df_slice)
        if df.empty:
            continue
        if fired:
            df = df[~df["symbol"].isin(fired)]
        if df.empty:
            continue
        df = add_sector_stats(df)
        signals = evaluate_conditions(df, prev_lows, prev_highs, avg_vols,
                                      prev_closes, avg_turnover, atr14)
        if signals:
            log.info("  %s → %d signal(s): %s", current_dt, len(signals),
                     ", ".join(f"{s['symbol']}({s['signal_type']})" for s in signals))
            fired.update(s["symbol"] for s in signals)
        all_signals.extend(signals)

    return all_signals


# ── Main ──────────────────────────────────────────────────────────────────────
def main():
    load_dotenv()

    parser = argparse.ArgumentParser(description="NSE Intraday Breakdown & Breakout Signals")
    parser.add_argument("--dry-run", action="store_true",
                        help="Compute signals but do not write to DB")
    parser.add_argument("--replay", action="store_true",
                        help="Replay all of today's bars to recover missed signals")
    args = parser.parse_args()

    log.info("=" * 60)
    log.info("NSE Intraday Signals  dry_run=%s  replay=%s",
             args.dry_run, args.replay)
    log.info("=" * 60)

    conn = get_conn()
    ensure_table(conn)

    df_raw = load_todays_5m(conn)
    if df_raw.empty:
        log.warning("No 5m bars for today yet — nothing to compute.")
        conn.close()
        return

    prev_lows        = load_prev_day_lows(conn)
    prev_highs       = load_prev_day_highs(conn)
    prev_closes      = load_prev_closes(conn)
    avg_vols         = load_avg_volume_20(conn)
    avg_turn         = load_avg_turnover(conn)
    atr14_vals       = load_atr14(conn)
    already_signaled = load_todays_signaled_symbols(conn)
    conn.close()

    log.info("Universe gate: avg_turnover >= %d lacs (50 Cr) covers %d symbols",
             AVG_TURNOVER_MIN_LACS,
             sum(1 for v in avg_turn.values() if v >= AVG_TURNOVER_MIN_LACS))

    if args.replay:
        signals = replay_today(df_raw, prev_lows, prev_highs, avg_vols,
                               prev_closes, avg_turn, atr14_vals)
    else:
        df = compute_per_stock(df_raw)
        if df.empty:
            log.warning("No stocks with sufficient bars (need >= 3 bars: 09:20 + 09:25 OR + 09:30 signal).")
            return
        df = add_sector_stats(df)
        
        # BEFORE filtering already signaled stocks, calculate global diagnostics for the whole market
        try:
            generate_diagnostics(df, prev_lows, prev_highs, avg_vols, prev_closes, avg_turn, atr14_vals)
        except Exception as e:
            log.error("Failed to generate diagnostics: %s", e)

        if already_signaled:
            df = df[~df["symbol"].isin(already_signaled)]
            log.info("Skipping %d already-signaled symbols — %d remaining.",
                     len(already_signaled), len(df))
        if df.empty:
            log.info("All stocks already signaled today — nothing to evaluate.")
            return
        signals = evaluate_conditions(df, prev_lows, prev_highs, avg_vols,
                                      prev_closes, avg_turn, atr14_vals)

    conn = get_conn()
    n    = upsert_signals(conn, signals, args.dry_run)
    conn.close()

    breakdowns = [s for s in signals if s["signal_type"] == "breakdown"]
    breakouts  = [s for s in signals if s["signal_type"] == "breakout"]
    log.info("Done. Breakdowns: %d  |  Breakouts: %d  |  Written: %d",
             len(breakdowns), len(breakouts), n)
    if breakdowns:
        log.info("Breakdown stocks: %s", ", ".join(s["symbol"] for s in breakdowns))
    if breakouts:
        log.info("Breakout  stocks: %s", ", ".join(s["symbol"] for s in breakouts))


if __name__ == "__main__":
    main()
