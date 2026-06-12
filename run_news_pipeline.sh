#!/bin/bash
# Runs the news and event pipeline. 
# Scheduled every 2 minutes by scheduler_runner.py

set -u

SCRIPT_DIR="/home/u159571437/nse_pipeline"
LOG_FILE="$SCRIPT_DIR/news_runner.log"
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

run_step "corporate_announcements" "$PYTHON" backend/base/events/corporate_announcements_fetcher.py --limit 50 || exit $?
run_step "event_text_extractor" "$PYTHON" backend/base/events/event_text_extractor.py --limit 20 || exit $?
run_step "event_ai_enricher" "$PYTHON" backend/base/events/event_ai_enricher.py --limit 20 || exit $?
run_step "event_signal_features" "$PYTHON" backend/derived/events/event_signal_features.py || exit $?
