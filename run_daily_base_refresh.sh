#!/bin/bash
# Daily base-layer refresh wrapper for Hostinger cron.

set -u

DRY_RUN=0
if [ "${1:-}" = "--dry-run" ]; then
  DRY_RUN=1
fi

SCRIPT_DIR="/home/u159571437/nse_pipeline"
LOG_FILE="$SCRIPT_DIR/base_refresh.log"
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

if [ "$DRY_RUN" -eq 1 ]; then
  run_step "nse_fetcher dry-run" "$PYTHON" nse_fetcher.py --dry-run || exit $?
  run_step "market_index_fetcher dry-run" "$PYTHON" market_index_fetcher.py --mode daily --dry-run || exit $?
else
  run_step "nse_fetcher" "$PYTHON" nse_fetcher.py || exit $?
  run_step "market_index_fetcher" "$PYTHON" market_index_fetcher.py --mode daily || exit $?
fi
