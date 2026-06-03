#!/bin/bash
# Single Hostinger cron entry point for all NSE pipeline schedules.

set -u

SCRIPT_DIR="/home/u159571437/nse_pipeline"
LOG_FILE="$SCRIPT_DIR/scheduler.log"
PYTHON="$SCRIPT_DIR/venv/bin/python"

cd "$SCRIPT_DIR" || exit 1
source venv/bin/activate

export OPENBLAS_NUM_THREADS=1
export OMP_NUM_THREADS=1

if [ "${1:-}" = "--dry-run" ] || [ "${1:-}" = "--list" ]; then
  exec "$PYTHON" scheduler_runner.py "$@"
fi

echo "[$(date -u '+%Y-%m-%d %H:%M:%S UTC')] scheduler tick" >> "$LOG_FILE"
exec "$PYTHON" scheduler_runner.py "$@" >> "$LOG_FILE" 2>&1
