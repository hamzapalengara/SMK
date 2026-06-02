#!/bin/bash
# Runs every 15 min during market hours (via cron: */15 * * * *).
# Fetches latest 5m bars via yfinance, then computes intraday signals.
#
# Signal timing:
#   - Opening range = 09:30 bar (first complete 15m bar after pre-open)
#   - Signal fires  = 09:45 bar (first bar after opening range closes)
#   - yfinance has ~15 min lag, so 09:45 bar available from ~10:00 IST onwards
#   - Runs before and after that are harmless — signals script exits if bar not ready

HOUR=$(date -u +%H)
MIN=$(date -u +%M)
DOW=$(date -u +%u)
TIME_MIN=$(( 10#$HOUR * 60 + 10#$MIN ))

# Skip weekends
if [ "$DOW" -gt 5 ]; then exit 0; fi

# Only run during market hours: 03:45–10:10 UTC (09:15–15:40 IST)
if [ "$TIME_MIN" -lt 225 ] || [ "$TIME_MIN" -gt 610 ]; then exit 0; fi

cd /home/u159571437/nse_pipeline
source venv/bin/activate
export OPENBLAS_NUM_THREADS=1
export OMP_NUM_THREADS=1

python nse_intraday_fetcher.py --mode intraday --scope n500 >> nse_intraday.log 2>&1
python nse_intraday_signals.py >> nse_intraday_signals.log 2>&1
python nse_swing_intraday.py >> nse_swing_intraday.log 2>&1
