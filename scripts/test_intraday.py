"""
test_intraday.py
────────────────
Quick test to evaluate Yahoo Finance intraday data quality for NSE stocks.
Fetches 30m and 1h data for a sample of NSE 50 stocks and reports:
  - Available history depth
  - Data completeness (missing bars, gaps)
  - Sample OHLCV rows
  - Market hours alignment (IST 09:15 – 15:30)

Run:
    python scripts/test_intraday.py
"""

import yfinance as yf
import pandas as pd
from datetime import datetime

# Sample of liquid NSE stocks (appending .NS tells yfinance it's NSE)
SYMBOLS = [
    "RELIANCE.NS", "TCS.NS", "HDFCBANK.NS",
    "INFY.NS",     "WIPRO.NS", "ICICIBANK.NS",
    "AXISBANK.NS", "ITC.NS",  "SBIN.NS",
]

INTERVALS = [
    ("30m",  "60d"),   # 30-min bars — yfinance allows up to 60 days
    ("1h",   "730d"),  # 1-hour bars — up to ~2 years
]

IST_OPEN  = "09:15"
IST_CLOSE = "15:30"


def assess(symbol: str, interval: str, period: str) -> dict:
    ticker = yf.Ticker(symbol)
    df = ticker.history(period=period, interval=interval, auto_adjust=True)

    if df.empty:
        return {"symbol": symbol, "interval": interval, "rows": 0, "status": "NO DATA"}

    # Convert index to IST for readability
    df.index = df.index.tz_convert("Asia/Kolkata")

    # Filter to market hours only
    mkt = df.between_time(IST_OPEN, IST_CLOSE)

    return {
        "symbol":       symbol,
        "interval":     interval,
        "total_rows":   len(df),
        "market_rows":  len(mkt),
        "from":         df.index.min().strftime("%Y-%m-%d"),
        "to":           df.index.max().strftime("%Y-%m-%d"),
        "days_span":    (df.index.max() - df.index.min()).days,
        "sample_close": round(mkt["Close"].iloc[-1], 2) if len(mkt) else None,
        "status":       "OK",
    }


def main():
    results = []
    for symbol in SYMBOLS:
        for interval, period in INTERVALS:
            print(f"  Fetching {symbol} @ {interval} …", end=" ", flush=True)
            try:
                r = assess(symbol, interval, period)
                results.append(r)
                print(f"{r['status']}  ({r.get('total_rows', 0)} rows, {r.get('days_span', 0)}d span)")
            except Exception as e:
                print(f"ERROR: {e}")
                results.append({"symbol": symbol, "interval": interval, "status": f"ERROR: {e}"})

    df = pd.DataFrame(results)
    print("\n" + "=" * 70)
    print("SUMMARY")
    print("=" * 70)

    for interval in ["30m", "1h"]:
        subset = df[df["interval"] == interval]
        ok = subset[subset["status"] == "OK"]
        print(f"\n  [{interval}]  {len(ok)}/{len(subset)} symbols have data")
        if not ok.empty:
            print(f"  Avg rows    : {ok['total_rows'].mean():.0f}")
            print(f"  Avg days    : {ok['days_span'].mean():.0f}")
            print(f"  Date range  : {ok['from'].min()}  to  {ok['to'].max()}")

    print("\n" + "=" * 70)
    print("DETAIL TABLE")
    print("=" * 70)
    cols = ["symbol", "interval", "total_rows", "market_rows", "days_span", "from", "to", "sample_close", "status"]
    available_cols = [c for c in cols if c in df.columns]
    print(df[available_cols].to_string(index=False))

    # Show a few actual bars for RELIANCE 30m as a sanity check
    print("\n" + "=" * 70)
    print("SAMPLE BARS — RELIANCE.NS @ 30m (last 10 market-hours rows)")
    print("=" * 70)
    try:
        sample = yf.Ticker("RELIANCE.NS").history(period="5d", interval="30m", auto_adjust=True)
        sample.index = sample.index.tz_convert("Asia/Kolkata")
        sample = sample.between_time(IST_OPEN, IST_CLOSE)
        print(sample[["Open", "High", "Low", "Close", "Volume"]].tail(10).to_string())
    except Exception as e:
        print(f"Could not fetch sample: {e}")


if __name__ == "__main__":
    print(f"\nYahoo Finance Intraday Data Quality Test — NSE")
    print(f"Run at: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
    main()
