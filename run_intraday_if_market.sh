#!/bin/bash
# Runs during NSE market hours. The project scheduler decides when to call it;
# this wrapper keeps the older direct-cron guard as a safety net.

set -u

HOUR=$(date -u +%H)
MIN=$(date -u +%M)
DOW=$(date -u +%u)
TIME_MIN=$(( 10#$HOUR * 60 + 10#$MIN ))

# Skip weekends.
if [ "$DOW" -gt 5 ]; then exit 0; fi

# Only run during market hours: 03:45-10:10 UTC (09:15-15:40 IST).
if [ "$TIME_MIN" -lt 225 ] || [ "$TIME_MIN" -gt 610 ]; then exit 0; fi

SCRIPT_DIR="/home/u159571437/nse_pipeline"
LOG_FILE="$SCRIPT_DIR/intraday_runner.log"
PYTHON="$SCRIPT_DIR/venv/bin/python"

cd "$SCRIPT_DIR" || exit 1
source venv/bin/activate

export OPENBLAS_NUM_THREADS=1
export OMP_NUM_THREADS=1

run_step() {
  local name="$1"
  shift

  echo "[$(date -u '+%Y-%m-%d %H:%M:%S UTC')] START $name" >> "$LOG_FILE"
  "$@" >> "$LOG_FILE" 2>&1
  local status=$?

  if [ "$status" -ne 0 ]; then
    echo "[$(date -u '+%Y-%m-%d %H:%M:%S UTC')] FAIL  $name exit=$status" >> "$LOG_FILE"
    return "$status"
  fi

  echo "[$(date -u '+%Y-%m-%d %H:%M:%S UTC')] OK    $name" >> "$LOG_FILE"
  return 0
}

run_step "nse_intraday_fetcher" "$PYTHON" nse_intraday_fetcher.py --mode intraday --scope n500 || exit $?
run_step "nse_intraday_signals" "$PYTHON" nse_intraday_signals.py || exit $?
run_step "nse_swing_intraday" "$PYTHON" nse_swing_intraday.py || exit $?
